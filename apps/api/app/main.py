from __future__ import annotations

import asyncio
import json
import mimetypes
import secrets
import shutil
import hashlib
import threading
import time
import uuid
from collections import deque
from dataclasses import replace
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
import httpx

from .behavior import BehaviorDecision, BehaviorPlanner
from .conversation import ConversationProvider, ConversationResponse, OllamaConversation, OpenAIRealtimeConversation, SafeDemoConversation
from .models import AvatarOut, CreateSessionIn, HealthOut, SessionOut, TurnIn, TurnOut, TurnTelemetryIn, ExpressionFeedbackIn
from .quality import ImageValidationError, inspect_image
from .perception import PerceptionClient, wav_test_affect
from .renderers import AvatarRenderer, PreviewRenderer, RemoteRenderer
from .settings import Settings
from .store import Store


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()
    test_wav = config.data_dir / "test-audio" / "reference.wav"
    store = Store(config.database_path)
    renderer: AvatarRenderer = RemoteRenderer(config.avatar_renderer_url, config.worker_shared_token) if config.avatar_engine == "remote" and config.avatar_renderer_url else PreviewRenderer()
    fast_renderer: AvatarRenderer | None = RemoteRenderer(
        config.fast_avatar_renderer_url, config.worker_shared_token, stream_prefix="/avatar-stream-fast/"
    ) if config.fast_avatar_renderer_url else None
    realtime_renderer: AvatarRenderer | None = RemoteRenderer(
        config.realtime_avatar_renderer_url, config.worker_shared_token, stream_prefix="/avatar-stream-realtime/"
    ) if config.realtime_avatar_renderer_url else None
    trt10_renderer: AvatarRenderer | None = RemoteRenderer(
        config.trt10_avatar_renderer_url, config.worker_shared_token, stream_prefix="/avatar-stream-trt10/"
    ) if config.trt10_avatar_renderer_url else None
    if config.conversation_backend == "openai_realtime":
        assert config.openai_api_key is not None
        conversation: ConversationProvider = OpenAIRealtimeConversation(config.openai_api_key, config.openai_realtime_model, config.data_dir)
    elif config.conversation_backend == "ollama":
        if not config.ollama_url:
            raise ValueError("OLLAMA_URL is required when CONVERSATION_BACKEND=ollama")
        conversation = OllamaConversation(config.ollama_url, config.ollama_model)
    else:
        conversation = SafeDemoConversation()
    behavior_planner = BehaviorPlanner()
    perception = PerceptionClient(config.data_dir)

    upload_dir = config.data_dir / "uploads"
    telemetry_path = config.data_dir / "telemetry" / "turn-events.jsonl"
    telemetry_lock = threading.Lock()
    empathic_debug_path = config.data_dir / "telemetry" / "empathic-decisions.jsonl"
    empathic_debug_lock = threading.Lock()
    logged_caption_turns: set[str] = set()
    live_diagnostics: deque[dict] = deque(maxlen=512)
    diagnostic_sequence = 0

    def record_empathic_debug(event: str, payload: dict[str, object]) -> None:
        """Persist local expression diagnostics only when explicitly enabled.

        Unlike timing telemetry, this may include raw user/assistant text. It
        is intentionally private to the Docker data volume and disabled by
        default outside the local developer compose configuration.
        """

        if not config.empathic_debug_log:
            return
        nonlocal diagnostic_sequence
        record = {
            "at": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **payload,
        }
        with empathic_debug_lock:
            diagnostic_sequence += 1
            record['sequence'] = diagnostic_sequence
            live_diagnostics.append(record)
            empathic_debug_path.parent.mkdir(parents=True, exist_ok=True)
            with empathic_debug_path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")

    if isinstance(conversation, OpenAIRealtimeConversation):
        conversation.diagnostic = record_empathic_debug

    def behavior_debug_payload(
        *,
        transport: str,
        session_id: str,
        turn_id: str,
        avatar: AvatarOut,
        renderer_method: str,
        user_text: str,
        assistant_text: str,
        decision: BehaviorDecision,
        conversation_elapsed_ms: int,
    ) -> dict[str, object]:
        return {
            "transport": transport,
            "session_id": session_id,
            "turn_id": turn_id,
            "avatar_id": avatar.id,
            "renderer_method": renderer_method,
            "conversation_elapsed_ms": conversation_elapsed_ms,
            "user_text": user_text,
            "assistant_text": assistant_text,
            "behavior": decision.as_log_dict(),
        }

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        upload_dir.mkdir(parents=True, exist_ok=True)
        telemetry_path.parent.mkdir(parents=True, exist_ok=True)
        store.initialize()
        bundled_wav = Path(__file__).parent / "assets" / "test-reference.wav"
        if bundled_wav.is_file() and not test_wav.is_file():
            test_wav.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(bundled_wav, test_wav)
        yield

    app = FastAPI(title="Empathic Avatar Control API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def prototype_access_gate(request: Request, call_next):
        """Optional single-tenant gate for private deployments.

        This is intentionally not a replacement for OIDC/session-based tenant
        authorization; it prevents accidental exposure while an auth gateway is
        being integrated.
        """
        if config.api_access_token and request.url.path != "/api/health":
            supplied = request.headers.get("X-Avatar-Token", "")
            if not secrets.compare_digest(supplied, config.api_access_token):
                return Response(status_code=401, content='{"detail":"Unauthorized"}', media_type="application/json")
        return await call_next(request)

    @app.get("/api/health", response_model=HealthOut)
    async def health() -> HealthOut:
        return HealthOut(status="ok", engine=renderer.mode, llm=conversation.name, empathic_debug_log=config.empathic_debug_log)

    @app.post("/api/telemetry/turn", status_code=204)
    async def record_turn_telemetry(body: TurnTelemetryIn) -> Response:
        # Privacy boundary: this endpoint accepts timing/status fields only.
        # It never receives prompt text, TTS PCM, or JPEG/video payloads.
        record = {"at": datetime.now(timezone.utc).isoformat(), **body.model_dump(exclude_none=True)}
        with telemetry_lock:
            with telemetry_path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        return Response(status_code=204)

    @app.get("/api/debug/empathic-decisions")
    async def read_empathic_debug_log(limit: int = 100) -> dict[str, object]:
        """Read recent local expression diagnostics for development feedback."""

        bounded_limit = max(1, min(limit, 500))
        if not config.empathic_debug_log:
            return {"enabled": False, "records": []}
        if not empathic_debug_path.is_file():
            return {"enabled": True, "records": []}
        lines = empathic_debug_path.read_text(encoding="utf-8").splitlines()[-bounded_limit:]
        return {"enabled": True, "records": [json.loads(line) for line in lines]}

    @app.post("/api/debug/expression-feedback", status_code=201)
    async def expression_feedback(body: ExpressionFeedbackIn):
        if not config.empathic_debug_log:
            raise HTTPException(403, "개발 진단 로그가 비활성화되어 있습니다.")
        _session_or_404(store, body.session_id)
        record = {"at": datetime.now(timezone.utc).isoformat(), **body.model_dump(mode="json")}
        with telemetry_lock:
            with (telemetry_path.parent / "expression-feedback.jsonl").open("a", encoding="utf-8") as output:
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
        return {"saved": True, "turn_id": body.turn_id}

    @app.get("/api/debug/expression-turn/{turn_id}")
    async def expression_turn_report(turn_id: str):
        if not config.empathic_debug_log:
            raise HTTPException(403, "개발 진단 로그가 비활성화되어 있습니다.")
        if len(turn_id) > 128:
            raise HTTPException(422, "Invalid turn id")
        report = {"turn_id": turn_id, "media_included": False, "scan_limit_per_file": 10000}
        for name in ("empathic-decisions", "ditto-affect-applied", "turn-events", "expression-feedback"):
            path = telemetry_path.parent / (name + ".jsonl")
            matches = []
            if path.is_file():
                with path.open(encoding="utf-8") as source:
                    for line in deque(source, maxlen=10000):
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if record.get("turn_id") == turn_id:
                            matches.append(record)
            report[name] = matches
        return report

    @app.get('/api/live/sessions/{session_id}/diagnostics/{turn_id}')
    async def live_turn_diagnostics(session_id: str, turn_id: str, after: int = 0):
        _session_or_404(store, session_id)
        if not config.empathic_debug_log:
            raise HTTPException(403, '개발 진단 로그가 비활성화되어 있습니다.')
        if len(turn_id) > 128:
            raise HTTPException(422, 'Invalid turn id')
        # A bounded in-memory feed: never reread large JSONL files while polling.
        with empathic_debug_lock:
            events = [r for r in live_diagnostics if r.get('session_id') == session_id and r.get('turn_id') == turn_id and r['sequence'] > after]
        return {'events': events, 'media_included': False}

    @app.get("/api/avatars", response_model=list[AvatarOut])
    async def list_avatars() -> list[AvatarOut]:
        return store.list_avatars()

    @app.get("/api/avatars/{avatar_id}", response_model=AvatarOut)
    async def get_avatar(avatar_id: str) -> AvatarOut:
        return _avatar_or_404(store, avatar_id)

    @app.post("/api/avatars", response_model=AvatarOut, status_code=201)
    async def create_avatar(
        background_tasks: BackgroundTasks,
        image: Annotated[UploadFile, File(...)],
        name: Annotated[str, Form(min_length=1, max_length=60)],
        persona: Annotated[str, Form(min_length=1, max_length=240)],
        voice: Annotated[str, Form(min_length=1, max_length=80)],
        consent_likeness: Annotated[bool, Form(...)],
        consent_adult: Annotated[bool, Form(...)],
        consent_ai_label: Annotated[bool, Form(...)],
    ) -> AvatarOut:
        if not (consent_likeness and consent_adult and consent_ai_label):
            raise HTTPException(status_code=422, detail="권리·성인·AI 표시 동의를 모두 확인해야 합니다.")
        raw = await _read_limited_upload(image)
        try:
            quality = inspect_image(raw, image.content_type)
        except ImageValidationError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[image.content_type or ""]
        avatar_id = str(uuid.uuid4())
        source_path = upload_dir / f"{avatar_id}{suffix}"
        source_path.write_bytes(raw)
        status = "preparing" if renderer.mode == "remote" else "ready"
        avatar = store.create_avatar(
            avatar_id=avatar_id,
            name=name.strip(),
            persona=persona.strip(),
            voice=voice.strip(),
            source_path=str(source_path),
            status=status,
            engine=renderer.mode,
            quality=quality,
            likeness=consent_likeness,
            adult=consent_adult,
            ai_label=consent_ai_label,
        )
        if renderer.mode == "remote":
            background_tasks.add_task(_prepare_remote_avatar, store, renderer, avatar.id, source_path)
        else:
            prepared = await renderer.prepare(avatar, source_path)
            store.set_avatar_status(avatar.id, "ready", engine=renderer.mode, cache_ref=prepared.cache_ref)
            avatar = store.get_avatar(avatar.id)
        return avatar

    @app.get("/api/assets/{avatar_id}")
    async def source_asset(avatar_id: str) -> FileResponse:
        try:
            path = store.get_source_path(avatar_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="아바타를 찾을 수 없습니다.") from error
        if not path or not path.is_file():
            raise HTTPException(status_code=404, detail="원본 이미지가 없습니다.")
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, max-age=300"})

    def idle_renderer() -> RemoteRenderer | None:
        # Keep idle rendering isolated on the TRT10 worker when it is present;
        # a prepared loop is then served by the same worker for every method.
        for candidate in (trt10_renderer, realtime_renderer, renderer):
            if isinstance(candidate, RemoteRenderer):
                return candidate
        return None

    async def rig_request(endpoint: str, payload: dict | None = None) -> Response:
        if not isinstance(trt10_renderer, RemoteRenderer):
            raise HTTPException(409, "Ditto TRT10 renderer is not configured")
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                result = await client.request("GET" if payload is None else "POST",
                                              f"{trt10_renderer.base_url}/v1/{endpoint}",
                                              headers=trt10_renderer.headers, json=payload)
        except httpx.HTTPError as error:
            raise HTTPException(503, "Ditto renderer unavailable") from error
        if result.status_code == 409:
            raise HTTPException(409, "Ditto GPU busy")
        if result.status_code == 422:
            raise HTTPException(422, "Invalid rig target")
        if result.status_code != 200:
            raise HTTPException(502, "Ditto rig render failed")
        return Response(result.content, media_type="application/json" if payload is None else "image/jpeg",
                        headers={"Cache-Control": "no-store", **(
                            {"X-Sera-Calibration":result.headers["X-Sera-Calibration"]}
                            if "X-Sera-Calibration" in result.headers else {})})

    @app.get("/api/ditto/poses")
    async def get_rig_poses() -> Response:
        return await rig_request("rig/poses")

    @app.post("/api/avatars/{avatar_id}/rig")
    async def render_rig_pose(avatar_id: str, target: dict) -> Response:
        avatar = _avatar_or_404(store, avatar_id)
        source_path = store.get_source_path(avatar.id)
        if source_path is None or not source_path.is_file():
            raise HTTPException(404, "Missing portrait")
        # The client can choose a stored avatar ID but never the worker's file path.
        return await rig_request("avatars/rig", {"avatar_id": avatar.id, "source_path": str(source_path),
                                                 "target": target})

    @app.post("/api/avatars/{avatar_id}/idle", status_code=202)
    async def prepare_idle_avatar(avatar_id: str, cog: bool = False) -> dict:
        avatar = _avatar_or_404(store, avatar_id)
        source_path = store.get_source_path(avatar.id)
        selected = idle_renderer()
        if selected is None or source_path is None or not source_path.is_file():
            raise HTTPException(status_code=409, detail="Ditto idle renderer is not available")
        policy = await selected.prepare_idle(avatar, source_path, cog=cog)
        return {"status": "ready", "motion_policy": policy}

    @app.get("/api/avatars/{avatar_id}/idle/{variant}")
    async def idle_avatar_asset(avatar_id: str, variant: int) -> Response:
        _avatar_or_404(store, avatar_id)
        selected = idle_renderer()
        if selected is None:
            raise HTTPException(status_code=404, detail="idle loop not found")
        try:
            body, media_type = await selected.read_idle_asset(avatar_id, variant)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="idle loop not prepared") from error
        return Response(content=body, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/avatars/{avatar_id}/idle/{variant}/mjpeg")
    async def idle_avatar_mjpeg(avatar_id: str, variant: int, cog: bool = False) -> StreamingResponse:
        _avatar_or_404(store, avatar_id)
        selected = idle_renderer()
        if selected is None or variant < 0 or variant > 5:
            raise HTTPException(status_code=404, detail="idle loop not found")

        async def proxy_stream():
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, read=None)) as client:
                url = f"{selected.base_url}/v1/assets/idle/{avatar_id}/{variant}/mjpeg" + ("?cog=true" if cog else "")
                async with client.stream("GET", url, headers=selected.headers) as upstream:
                    if upstream.status_code == 404:
                        return
                    upstream.raise_for_status()
                    async for chunk in upstream.aiter_raw():
                        yield chunk

        return StreamingResponse(
            proxy_stream(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/rendered/{filename}")
    async def rendered_asset(filename: str) -> Response:
        if not isinstance(renderer, RemoteRenderer):
            raise HTTPException(status_code=404, detail="렌더 결과를 찾을 수 없습니다.")
        try:
            body, media_type = await renderer.read_render(filename)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="렌더 결과를 찾을 수 없습니다.") from error
        return Response(content=body, media_type=media_type, headers={"Cache-Control": "private, max-age=60"})

    @app.get("/api/live-media/{turn_id}")
    async def live_media_asset(turn_id: str) -> StreamingResponse:
        if not isinstance(renderer, RemoteRenderer):
            raise HTTPException(status_code=404, detail="라이브 스트림을 찾을 수 없습니다.")

        async def proxy_stream():
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, read=180)) as client:
                async with client.stream("GET", f"{renderer.base_url}/v1/assets/live/{turn_id}", headers=renderer.headers) as upstream:
                    if upstream.status_code == 404:
                        return
                    upstream.raise_for_status()
                    async for chunk in upstream.aiter_raw():
                        yield chunk

        return StreamingResponse(proxy_stream(), media_type="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/api/live-audio/{filename}")
    async def live_audio_asset(filename: str) -> Response:
        if not isinstance(renderer, RemoteRenderer):
            raise HTTPException(status_code=404, detail="라이브 오디오를 찾을 수 없습니다.")
        try:
            body, media_type = await renderer.read_live_asset(filename, "audio")
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="라이브 오디오를 찾을 수 없습니다.") from error
        return Response(content=body, media_type=media_type, headers={"Cache-Control": "private, max-age=60"})

    @app.delete("/api/avatars/{avatar_id}", status_code=204)
    async def delete_avatar(avatar_id: str) -> Response:
        _avatar_or_404(store, avatar_id)
        try:
            renderers = [renderer, *([realtime_renderer] if realtime_renderer else []), *([trt10_renderer] if trt10_renderer else []), *([fast_renderer] if fast_renderer else [])]
            await asyncio.gather(*(item.delete(avatar_id) for item in renderers))
        except Exception as error:
            raise HTTPException(status_code=502, detail="GPU 캐시를 지우지 못했습니다. 잠시 후 다시 시도해 주세요.") from error
        try:
            source_path = store.delete_avatar(avatar_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="아바타를 찾을 수 없습니다.") from error
        if source_path and source_path.is_file():
            source_path.unlink()
        return Response(status_code=204)

    @app.get("/api/test-audio")
    async def test_audio_asset() -> FileResponse:
        if not test_wav.is_file():
            raise HTTPException(status_code=404, detail="테스트 WAV 파일을 찾을 수 없습니다.")
        return FileResponse(test_wav, media_type="audio/wav", headers={"Cache-Control":"no-store"})

    @app.post("/api/live/sessions", response_model=SessionOut, status_code=201)
    async def create_session(body: CreateSessionIn) -> SessionOut:
        if body.mode == "wav_test" and not test_wav.is_file():
            raise HTTPException(status_code=503, detail="테스트 WAV 파일을 찾을 수 없습니다.")
        avatar = _avatar_or_404(store, body.avatar_id)
        if avatar.status != "ready":
            raise HTTPException(status_code=409, detail="아바타 준비가 끝난 뒤 대화를 시작할 수 있습니다.")
        # A restarted GPU worker has no in-memory source registration. Warm it
        # while the room says "connecting", so the first utterance does not
        # pay the photo-registration cost.
        selected_renderer = _renderer_for_method(body.renderer_method, renderer, realtime_renderer, trt10_renderer, fast_renderer)
        if isinstance(selected_renderer, RemoteRenderer):
            source_path = store.get_source_path(avatar.id)
            if source_path and source_path.is_file():
                try:
                    await selected_renderer.prepare(avatar, source_path)
                except Exception as error:
                    label = "Ditto Realtime TensorRT 10" if body.renderer_method == "ditto_realtime_trt10" else "Ditto Realtime Fast Lane" if body.renderer_method == "ditto_realtime_fast" else "Ditto Realtime" if body.renderer_method == "ditto_realtime" else "Fast Live" if body.renderer_method == "fast" else "Ditto Default"
                    raise HTTPException(status_code=502, detail=f"{label} GPU 아바타 준비에 실패했습니다.") from error
        instruction = body.session_instruction.strip() if body.session_instruction else None
        session = store.create_session(str(uuid.uuid4()), avatar.id, body.renderer_method, instruction, mode=body.mode)
        try:
            if session.mode == "realtime":
                await conversation.start_session(session.id, persona=avatar.persona, session_instruction=instruction, voice=avatar.voice)
        except Exception as error:
            store.end_session(session.id)
            raise HTTPException(status_code=502, detail="OpenAI Realtime 세션 연결에 실패했습니다.") from error
        return session

    @app.post("/api/live/sessions/{session_id}/perception/{action}")
    async def perception_control(session_id: str, action: str):
        session = _session_or_404(store, session_id)
        if session.state != 'active':
            raise HTTPException(409, 'Session ended')
        if action not in ('start', 'stop', 'status', 'preview'):
            raise HTTPException(404)
        try:
            response = await perception.command(action, session_id)
            if action == 'preview':
                return Response(response.content,media_type='image/jpeg',headers={'Cache-Control':'no-store'})
            return response.json()
        except httpx.HTTPStatusError as error:
            raise HTTPException(error.response.status_code, '카메라 세션이 만료되었거나 다른 세션에서 사용 중입니다. 다시 켜주세요.') from error
        except Exception as error:
            raise HTTPException(503, '로컬 얼굴 분석 서비스에 연결할 수 없습니다. workers/perception/start.ps1 실행 상태를 확인하세요.') from error

    @app.post("/api/live/sessions/{session_id}/turns", response_model=TurnOut)
    async def create_turn(session_id: str, body: TurnIn) -> TurnOut:
        session = _session_or_404(store, session_id)
        if session.state != "active":
            raise HTTPException(status_code=409, detail="종료된 세션입니다.")
        avatar = _avatar_or_404(store, session.avatar_id)
        selected_renderer = _renderer_for_method(session.renderer_method, renderer, realtime_renderer, trt10_renderer, fast_renderer)
        turn_id = body.client_turn_id or str(uuid.uuid4())
        store.set_active_turn(session_id, turn_id)
        conversation_started_at = time.perf_counter()
        record_empathic_debug('turn.requested', {'session_id':session_id,'turn_id':turn_id,'mode':session.mode,'user_text':body.text,'affect_override':body.affect_override.model_dump() if body.affect_override else None,'expression_render_mode':body.expression_render_mode})
        observation, observation_detail = await perception.snapshot(session_id,body.use_observation,body.observation_window_ms,body.observation_speaking,body.observation_end_age_ms)
        record_empathic_debug('observation.snapshot', {'session_id':session_id,'turn_id':turn_id,'observation':observation.model_dump(), 'diagnostics':observation_detail, 'model_context':observation.context() if session.mode != 'wav_test' else '', 'realtime_api_called':session.mode != 'wav_test'})
        if session.mode == "wav_test":
            try:
                wav_affect = body.affect_override or wav_test_affect(observation)
            except ValueError as error:
                store.set_active_turn(session_id, None)
                record_empathic_debug('turn.failed', {'session_id':session_id,'turn_id':turn_id,'error':str(error)})
                raise HTTPException(status_code=422, detail=str(error)) from error
            if not test_wav.is_file():
                raise HTTPException(status_code=503, detail="테스트 WAV 파일을 찾을 수 없습니다.")
            conversation_response = ConversationResponse(text="고정 WAV 표정 테스트", audio_path=str(test_wav), audio_streaming=False, affect=wav_affect)
            record_empathic_debug('tool.skipped', {'session_id':session_id,'turn_id':turn_id,'reason':'WAV: no LLM or tool call','affect':wav_affect.model_dump()})
        else:
            await conversation.start_session(session_id, persona=avatar.persona, session_instruction=session.session_instruction, voice=avatar.voice)
            conversation_response = await conversation.respond(persona=avatar.persona, user_text=body.text.strip(), session_instruction=session.session_instruction, session_id=session_id, turn_id=turn_id, affect_override=body.affect_override, user_observation=observation)
        conversation_elapsed_ms = round((time.perf_counter() - conversation_started_at) * 1_000)
        if not store.is_active_turn(session_id, turn_id):
            raise HTTPException(status_code=409, detail="응답이 새 발화로 인해 취소되었습니다.")
        decision = behavior_planner.from_affect(body.affect_override, source="manual_affect_override", expression_test=True) if body.affect_override else behavior_planner.resolve(
            affect=conversation_response.affect,
            requested=body.motion_plan,
            motion_override=body.motion_override,
            listening_nod_age_ms=body.listening_nod_age_ms,
            conversation_elapsed_ms=conversation_elapsed_ms,
        )
        if session.mode == 'wav_test' and body.affect_override is None:
            decision = behavior_planner.from_affect(wav_affect, source='wav_face_diagnostic', expression_test=True)
        decision = replace(decision, motion_plan=decision.motion_plan.model_copy(update={"expression_render_mode": body.expression_render_mode, "cog": body.cog}))
        if body.gaze_override is not None:
            decision = replace(decision, motion_plan=decision.motion_plan.model_copy(update={"gaze": body.gaze_override}))
        debug_payload = behavior_debug_payload(
            transport="rest",
            session_id=session_id,
            turn_id=turn_id,
            avatar=avatar,
            renderer_method=session.renderer_method,
            user_text=body.text,
            assistant_text=conversation_response.text,
            decision=decision,
            conversation_elapsed_ms=conversation_elapsed_ms,
        )
        record_empathic_debug("behavior.decision", debug_payload)
        if session.mode == "wav_test":
            record_empathic_debug("wav_test.input", {"session_id":session_id, "turn_id":turn_id, "sha256":hashlib.sha256(test_wav.read_bytes()).hexdigest(), "audio_path":str(test_wav), "realtime_api_called":False})
        render_started_at = time.perf_counter()
        try:
            visemes, renderer_out = await selected_renderer.render(
                avatar,
                session_id=session_id,
                turn_id=turn_id,
                text=conversation_response.text,
                audio_path=conversation_response.audio_path,
                audio_streaming=conversation_response.audio_streaming,
                motion_plan=decision.motion_plan,
            )
        except Exception as error:
            record_empathic_debug(
                "renderer.failed",
                {**debug_payload, "renderer_elapsed_ms": round((time.perf_counter() - render_started_at) * 1_000), "error_type": type(error).__name__, "error": str(error)[:1_000]},
            )
            raise
        record_empathic_debug(
            "renderer.completed",
            {**debug_payload, "renderer_elapsed_ms": round((time.perf_counter() - render_started_at) * 1_000), "renderer": renderer_out.model_dump(mode="json")},
        )
        if not store.is_active_turn(session_id, turn_id):
            raise HTTPException(status_code=409, detail="응답이 새 발화로 인해 취소되었습니다.")
        store.set_active_turn(session_id, None)
        return TurnOut(turn_id=turn_id, assistant_text=conversation_response.text, visemes=visemes, renderer=renderer_out, user_observation=observation)

    @app.get("/api/live/sessions/{session_id}/turns/{turn_id}/caption")
    async def get_turn_caption(session_id: str, turn_id: str) -> dict[str, str | bool | None]:
        session = _session_or_404(store, session_id)
        if session.mode == "wav_test":
            return {"text": "고정 WAV 표정 테스트", "done": True}
        caption = conversation.caption_status(session_id, turn_id)
        if caption is None:
            return {"text": None, "done": False}
        text, done = caption
        if done and text and turn_id not in logged_caption_turns:
            if len(logged_caption_turns) >= 1000:
                logged_caption_turns.clear()
            logged_caption_turns.add(turn_id)
            record_empathic_debug("caption.final", {"session_id": session_id, "turn_id": turn_id, "assistant_text": text})
        return {"text": text, "done": done}

    @app.post("/api/live/sessions/{session_id}/interrupt")
    async def interrupt_session(session_id: str) -> dict[str, str]:
        _session_or_404(store, session_id)
        store.set_active_turn(session_id, None)
        try:
            await _renderer_for_method(_session_or_404(store, session_id).renderer_method, renderer, realtime_renderer, trt10_renderer, fast_renderer).cancel(session_id)
        except Exception:
            # The control plane must still release the UI immediately; GPU retry is observable elsewhere.
            pass
        return {"state": "ready"}

    @app.delete("/api/live/sessions/{session_id}", status_code=204)
    async def end_session(session_id: str) -> Response:
        try:
            store.end_session(session_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="세션을 찾을 수 없습니다.") from error
        await conversation.close_session(session_id)
        try:
            await perception.command('stop',session_id)
        except Exception:
            pass  # Host lease also closes capture if the browser/API disappears.
        return Response(status_code=204)

    @app.websocket("/ws/live/{session_id}")
    async def live_websocket(websocket: WebSocket, session_id: str) -> None:
        """Lightweight live-control channel; media tracks move to LiveKit in GPU mode."""
        supplied_token = websocket.headers.get("X-Avatar-Token") or websocket.query_params.get("access_token") or ""
        if config.api_access_token and not secrets.compare_digest(supplied_token, config.api_access_token):
            await websocket.close(code=4401)
            return
        try:
            session = _session_or_404(store, session_id)
        except HTTPException:
            await websocket.close(code=4404)
            return
        if session.mode == "wav_test":
            await websocket.close(code=4403)
            return
        await websocket.accept()
        await websocket.send_json({"type": "room.state", "state": "ready", "session_id": session.id})
        try:
            while True:
                payload = await websocket.receive_json()
                if payload.get("type") == "interrupt":
                    store.set_active_turn(session_id, None)
                    await _renderer_for_method(session.renderer_method, renderer, realtime_renderer, trt10_renderer, fast_renderer).cancel(session_id)
                    await websocket.send_json({"type": "turn.cancelled"})
                    continue
                if payload.get("type") != "turn" or not isinstance(payload.get("text"), str):
                    await websocket.send_json({"type": "error", "detail": "Expected {type: 'turn', text: string}"})
                    continue
                text = payload["text"].strip()
                if not text:
                    continue
                try:
                    turn_body = TurnIn.model_validate({
                        "text": text,
                        "motion_plan": payload.get("motion_plan"),
                        "motion_override": payload.get("motion_override", False),
                        "listening_nod_age_ms": payload.get("listening_nod_age_ms"),
                        "affect_override": payload.get("affect_override"),
                        "gaze_override": payload.get("gaze_override"),
                        "cog": payload.get("cog", False),
                        "expression_render_mode": payload.get("expression_render_mode", "speech_safe"),
                        "use_observation": payload.get("use_observation",False),
                        "observation_window_ms": payload.get("observation_window_ms",3000),
                        "observation_speaking": payload.get("observation_speaking",False),
                        "observation_end_age_ms": payload.get("observation_end_age_ms",0),
                    })
                except Exception as error:
                    await websocket.send_json({"type": "error", "detail": f"Invalid motion_plan: {error}"})
                    continue
                avatar = _avatar_or_404(store, session.avatar_id)
                selected_renderer = _renderer_for_method(session.renderer_method, renderer, realtime_renderer, trt10_renderer, fast_renderer)
                turn_id = str(uuid.uuid4())
                store.set_active_turn(session_id, turn_id)
                await websocket.send_json({"type": "turn.started", "turn_id": turn_id})
                conversation_started_at = time.perf_counter()
                await conversation.start_session(session_id, persona=avatar.persona, session_instruction=session.session_instruction, voice=avatar.voice)
                observation, observation_detail = await perception.snapshot(session_id,turn_body.use_observation,turn_body.observation_window_ms,turn_body.observation_speaking,turn_body.observation_end_age_ms)
                record_empathic_debug('observation.snapshot', {'session_id':session_id,'turn_id':turn_id,'observation':observation.model_dump(),'diagnostics':observation_detail,'model_context':observation.context()})
                answer = await conversation.respond(persona=avatar.persona, user_text=text, session_instruction=session.session_instruction, session_id=session_id, turn_id=turn_id, affect_override=turn_body.affect_override, user_observation=observation)
                conversation_elapsed_ms = round((time.perf_counter() - conversation_started_at) * 1_000)
                if not store.is_active_turn(session_id, turn_id):
                    await websocket.send_json({"type": "turn.cancelled", "turn_id": turn_id})
                    continue
                decision = behavior_planner.from_affect(turn_body.affect_override, source="manual_affect_override", expression_test=True) if turn_body.affect_override else behavior_planner.resolve(
                    affect=answer.affect,
                    requested=turn_body.motion_plan,
                    motion_override=turn_body.motion_override,
                    listening_nod_age_ms=turn_body.listening_nod_age_ms,
                    conversation_elapsed_ms=conversation_elapsed_ms,
                )
                decision = replace(decision, motion_plan=decision.motion_plan.model_copy(update={"expression_render_mode": turn_body.expression_render_mode, "cog": turn_body.cog}))
                if turn_body.gaze_override is not None:
                    decision = replace(decision, motion_plan=decision.motion_plan.model_copy(update={"gaze": turn_body.gaze_override}))
                debug_payload = behavior_debug_payload(
                    transport="websocket",
                    session_id=session_id,
                    turn_id=turn_id,
                    avatar=avatar,
                    renderer_method=session.renderer_method,
                    user_text=text,
                    assistant_text=answer.text,
                    decision=decision,
                    conversation_elapsed_ms=conversation_elapsed_ms,
                )
                record_empathic_debug("behavior.decision", debug_payload)
                render_started_at = time.perf_counter()
                try:
                    visemes, render_out = await selected_renderer.render(
                        avatar,
                        session_id=session_id,
                        turn_id=turn_id,
                        text=answer.text,
                        audio_path=answer.audio_path,
                        audio_streaming=answer.audio_streaming,
                        motion_plan=decision.motion_plan,
                    )
                except Exception as error:
                    record_empathic_debug(
                        "renderer.failed",
                        {**debug_payload, "renderer_elapsed_ms": round((time.perf_counter() - render_started_at) * 1_000), "error_type": type(error).__name__, "error": str(error)[:1_000]},
                    )
                    raise
                record_empathic_debug(
                    "renderer.completed",
                    {**debug_payload, "renderer_elapsed_ms": round((time.perf_counter() - render_started_at) * 1_000), "renderer": render_out.model_dump(mode="json")},
                )
                store.set_active_turn(session_id, None)
                await websocket.send_json({"type": "caption.final", "turn_id": turn_id, "text": answer.text})
                await websocket.send_json({"type": "renderer", "turn_id": turn_id, "visemes": [item.model_dump() for item in visemes], "renderer": render_out.model_dump()})
        except WebSocketDisconnect:
            return

    app.state.store = store
    app.state.settings = config
    return app


async def _prepare_remote_avatar(store: Store, renderer: AvatarRenderer, avatar_id: str, source_path: Path) -> None:
    try:
        avatar = store.get_avatar(avatar_id)
        preparation = await renderer.prepare(avatar, source_path)
        store.set_avatar_status(avatar_id, "ready", engine=renderer.mode, cache_ref=preparation.cache_ref)
    except Exception:
        store.set_avatar_status(avatar_id, "failed", engine=renderer.mode)


def _avatar_or_404(store: Store, avatar_id: str) -> AvatarOut:
    try:
        return store.get_avatar(avatar_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="아바타를 찾을 수 없습니다.") from error


def _renderer_for_method(method: str, ditto_renderer: AvatarRenderer, realtime_renderer: AvatarRenderer | None, trt10_renderer: AvatarRenderer | None, fast_renderer: AvatarRenderer | None) -> AvatarRenderer:
    if method == "ditto_realtime_trt10":
        if trt10_renderer is None:
            raise HTTPException(status_code=409, detail="Ditto Realtime TensorRT 10 renderer가 아직 준비되지 않았습니다.")
        return trt10_renderer
    if method in {"ditto_realtime", "ditto_realtime_fast"}:
        if realtime_renderer is None:
            raise HTTPException(status_code=409, detail="Ditto Realtime renderer가 아직 배포되지 않았습니다.")
        if method == "ditto_realtime_fast" and isinstance(realtime_renderer, RemoteRenderer):
            return RemoteRenderer(realtime_renderer.base_url, realtime_renderer.shared_token, realtime_renderer.stream_prefix, render_profile="fast")
        return realtime_renderer
    if method == "fast":
        if fast_renderer is None:
            raise HTTPException(status_code=409, detail="Fast Live renderer가 아직 배포되지 않았습니다.")
        return fast_renderer
    return ditto_renderer


def _session_or_404(store: Store, session_id: str) -> SessionOut:
    try:
        return store.get_session(session_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="세션을 찾을 수 없습니다.") from error


async def _read_limited_upload(upload: UploadFile, limit: int = 12 * 1024 * 1024) -> bytes:
    """Bound memory use before image decoding; UploadFile may not expose size."""
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail="이미지는 12MB 이하로 업로드해 주세요.")
        chunks.append(chunk)
    return b"".join(chunks)


app = create_app()
