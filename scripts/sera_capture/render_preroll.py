"""Offline TRT worker benchmark. Run in /worker with a fresh scratch directory. See docs/sera-neutral-body.md."""

import asyncio
import random
import dataclasses
import wave
from pathlib import Path
import numpy as np
from app.main import (
    WorkerConfig,
    DittoRealtimeRuntime,
    LiveTurn,
    RenderIn,
    MotionPlan,
    RealtimePcmTimeline,
    RealtimeTurnMetrics,
)
import sys

root = Path(sys.argv[1]).resolve()


async def run():
    cfg = WorkerConfig.from_env()
    worker = DittoRealtimeRuntime(
        dataclasses.replace(cfg, data_root=root, profile_first_turn=False)
    )
    who = "demo-seoyeon"
    worker._register_avatar(who, root / "default-sera-counselor.png")
    sdk = worker._load_sdk()
    assert list(root.glob("*.wav")), "No 16 kHz fixtures"
    for pre in [int(v) for v in sys.argv[2:]] or [13, 11]:
        worker._preroll_frames_for = lambda _: pre
        for audio in sorted(root.glob("*.wav")):
            out = root / str(pre) / audio.stem
            out.mkdir(parents=True, exist_ok=True)
            if any(out.iterdir()):
                raise FileExistsError(
                    f"Use a fresh directory for each experiment: {out}"
                )
            with wave.open(str(audio)) as w:
                assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (
                    1,
                    2,
                    16000,
                ), audio
                pcm = w.readframes(w.getnframes())
            turn = LiveTurn(
                asyncio.Queue(1),
                audio,
                asyncio.current_task(),
                packets=asyncio.Queue(),
                playback_started=asyncio.Event(),
                websocket_connected=asyncio.Event(),
            )
            turn.websocket_connected.set()
            body = RenderIn(
                avatar_id=who,
                turn_id="local-" + audio.stem,
                audio_path=str(audio),
                motion_plan=MotionPlan(
                    temporal_policy="sera",
                    stance="plain",
                    expression="neutral",
                    intensity=0,
                ),
            )
            random.seed(421)
            np.random.seed(421)
            sdk.audio2motion.lmdm.sampling_timesteps = None
            sdk.motion_stitch.rest_mouth_gain = 0
            await worker._run_realtime(
                body, turn, RealtimePcmTimeline(25, 25), RealtimeTurnMetrics(), root
            )
            received = bytearray()
            frames = []
            while not turn.packets.empty():
                kind, ms, data = turn.packets.get_nowait()
                if kind == "audio":
                    assert (ms - 1000) * 32 == len(received)
                    received.extend(data)
                if kind == "video":
                    frames.append(ms)
                    i = ms // 40 - 25
                    if 0 <= i < (len(pcm) + 1279) // 1280:
                        (out / f"{i:04}.jpg").write_bytes(data)
            assert received == pcm and frames == list(
                range(0, ((len(pcm) + 1279) // 1280 + 50) * 40, 40)
            ), (len(received), len(pcm), len(frames))
            (out / "ok").write_text(str(len(frames) - 50))
            print("PASS", pre, audio.name, len(frames) - 50, flush=True)


if __name__ == "__main__":
    asyncio.run(run())
