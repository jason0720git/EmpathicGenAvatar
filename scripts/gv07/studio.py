"""MAIN-only 07 studio. Run from repository root with the project interpreter."""

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np
from gestures import BANK
from scipy.signal import resample_poly
from series import contextual, guard
from starlette.applications import Starlette
from starlette.responses import HTMLResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

root = Path("artifacts/gv07/room")
sys.path.extend(["scripts/face06j", "scripts/face06h"])
from korean import trajectory

PORT = 4187
model = None
proc = None
lock = asyncio.Lock()


class Engine:
    def __init__(self):
        container = "empathic-avatar-avatar-worker-trt10-1"
        d = "/tmp/gv707"

        def run(*args):
            subprocess.run(["docker", *args], check=True)

        run("exec", container, "mkdir", "-p", d)
        for f in [
            "scripts/face06e/live.py",
            "scripts/face06j/korean.py",
            "scripts/gv07/engine.py",
            "artifacts/face06k/07.png",
        ]:
            run("cp", f, container + ":" + d + "/")
        self.p = subprocess.Popen(
            [
                "docker",
                "exec",
                "-i",
                "-e",
                "PYTHONPATH=/worker:/opt/ditto",
                container,
                "python",
                "-u",
                d + "/engine.py",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self.read(b"READY")
        self.tail = []

    def read(self, prefix):
        while line := self.p.stdout.readline():
            if line.startswith(prefix):
                return line[len(prefix) :]
            print(line[:150], file=sys.stderr)
        raise RuntimeError("GPU renderer disconnected")

    def send(self, pcm, rows, labels):
        line = json.dumps([base64.b64encode(pcm.tobytes()).decode(), rows.tolist()])
        self.p.stdin.write(line.encode() + b"\n")
        self.p.stdin.flush()
        images = json.loads(self.read(b"OUT"))
        self.tail.extend(labels)
        pairs = list(zip(images, self.tail))
        self.tail = self.tail[len(images) :]
        return pairs

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.p.terminate()


_audio_lock = threading.Lock()


def logits(a):
    with _audio_lock:
        return _logits(a)


def _logits(a):
    global proc, model
    import torch

    if model is None:
        os.environ["HF_HOME"] = str(Path("artifacts/hf").resolve())
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

        torch.set_num_threads(5)
        name = "kresnik/wav2vec2-large-xlsr-korean"
        proc = Wav2Vec2Processor.from_pretrained(name, local_files_only=True)
        model = Wav2Vec2ForCTC.from_pretrained(name, local_files_only=True).eval()
    with torch.inference_mode():
        return (
            model(
                proc(
                    a.astype(float) / 32768, sampling_rate=16000, return_tensors="pt"
                ).input_values
            )
            .logits[0]
            .log_softmax(-1)
            .numpy()
        )


def recognize(pcm):
    z = logits(pcm)
    return proc.decode(z.argmax(1)).strip()


def lips(pcm, anchors):
    a = pcm.astype(np.float32) / 32768
    _, seal, speech = trajectory(a, [{"anchors": anchors}])
    t = np.arange(len(speech))
    release = np.zeros(len(t))
    for ch, sec, q in anchors:
        c, v = divmod((ord(ch) - 44032) // 28, 21)
        if c not in (6, 7, 8, 17) or q < 0.001:
            continue
        k = round(sec * 25)
        release = np.maximum(
            release,
            (0.024 if v == 8 else 0.012) * np.exp(-0.5 * ((t - k - 2) / 1.15) ** 2),
        )
    return np.column_stack([np.minimum(speech, 1 - seal), release * (1 - seal)])


def speak(text):
    import dialog

    with tempfile.TemporaryDirectory(dir=root) as folder:
        command = """$ErrorActionPreference='Stop';Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('Microsoft Heami Desktop')
$s.SetOutputToWaveFile((Join-Path (Get-Location) 'answer.wav'))
$s.Speak($env:GV_TEXT)
$s.Dispose()"""
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            env={**os.environ, "GV_TEXT": text},
            cwd=folder,
            check=True,
            timeout=25,
        )
        with wave.open(str(Path(folder) / "answer.wav")) as w:
            x = (
                resample_poly(
                    np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float),
                    16000,
                    w.getframerate(),
                )
                .clip(-32768, 32767)
                .astype(np.int16)
            )
    x = np.pad(x, (1280, 1280 + (-len(x)) % 640))
    z = logits(x)
    chars = re.sub("[^가-힣]", "", text)
    ids = proc.tokenizer(chars).input_ids
    anchors = []
    if chars and len(chars) == len(ids) and len(z) > 2 * len(ids):
        anchors = [
            [ch, t, q]
            for ch, (t, q) in zip(chars, dialog.align(z, ids, model), strict=True)
        ]
    return x, lips(x, anchors)


def reply(history, text):
    import requests

    messages = [
        {
            "role": "system",
            "content": "너의 이름은 유나야. 온전한 문장으로 따뜻하고 구체적으로 답해. 상대의 말을 듣고 자연스러운 한국어 존댓말로 한 문장, 28자 이내로 대답해. 기호, 이모지, 설명 없이 발화만 써.",
        },
        *history[-6:],
        {"role": "user", "content": text},
    ]
    r = requests.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": "qwen3.5:9b-q4_K_M",
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"num_ctx": 2048, "num_predict": 65, "temperature": 0.45},
        },
        timeout=105,
    )
    r.raise_for_status()
    value = re.sub(
        r"[^가-힣 ㄱ-ㅎ0-9a-zA-Z,.!?]", "", r.json()["message"]["content"]
    ).strip()
    if not value:
        raise ValueError("empty answer")
    return value[:65]


from functools import lru_cache


@lru_cache(maxsize=1)
def lower_body():
    import cv2

    cap = cv2.VideoCapture(str(root.parent / "roomOffer.mp4"))
    shots = []
    for i in range(42):
        ok, frame = cap.read()
        if not ok:
            break
        shots.append(cv2.resize(frame, (320, 400)))
    cap.release()
    return shots


def overlay(jpg, k):
    import cv2

    shots = lower_body()
    if len(shots) != 42:
        return jpg
    img = cv2.imdecode(np.frombuffer(base64.b64decode(jpg), np.uint8), 1)
    # Restrict to the lower body and feather only across the collar.
    alpha = np.clip((np.arange(400) - 217) / 25, 0, 1)[:, None, None] * min(
        1, k / 5, (41 - k) / 9
    )
    out = img + (shots[k].astype(float) - img) * alpha
    return base64.b64encode(
        cv2.imencode(".jpg", out.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 94])[1]
    ).decode()


# Local copy keeps the original fixture bank immutable.
BANK = {**BANK, "greeting": (2.2, -0.65, 0.5, -0.04, -0.05, 0.32, 0.11, 0.04)}


class Timeline:
    def __init__(self):
        self.i = 0
        self.lift = self.target = 10.0
        self.turn = 0
        self.events = []

        self.prev = np.zeros(1920, np.int16)
        self.clear()

    def clear(self):
        self.start = -100000
        self.voice = np.zeros(0, np.int16)
        self.ctrl = np.empty((0, 2))
        self.answer = ""

    def cancel(self):
        self.turn += 1
        self.clear()
        for e in self.events:
            e[2] = min(e[2], self.i)

    def gesture(self, name):
        if name == "hand":  # Old clients may still send this retired action.
            name = "greeting"
        if name == "greeting" and any(self.i - e[0] < 60 for e in self.events):
            return
        if name in BANK and not any(
            e[1] == name and self.i - e[0] < 45 and e[2] > self.i for e in self.events
        ):
            self.events.append([self.i, name, 10**9])

    def say(self, text, x, c):
        self.answer = text
        self.start = self.i
        self.voice = x
        self.ctrl = c

    def batch(self):
        t = np.arange(self.i, self.i + 10)
        x = np.zeros((10, 11))
        self.events = [e for e in self.events if self.i < min(e[0] + 75, e[2] + 10)]
        for start, name, stop in self.events:
            for j, amp in enumerate(BANK[name]):
                d = t - start - (0 if j in (3, 4) else 4)
                u = np.clip(np.minimum(d / 18, (68 - d) / 50), 0, 1)
                v = np.clip((stop + 9 - t) / 9, 0, 1)
                x[:, j] += (
                    amp
                    * u**3
                    * (10 - 15 * u + 6 * u * u)
                    * v**3
                    * (10 - 15 * v + 6 * v * v)
                )
        for i in range(10):
            self.lift += np.clip(self.target - self.lift, -0.22, 0.22)
            x[i, 0] -= self.lift
        # Slow respiratory pitch and a separately timed visual attention drift.
        x[:, 0] += 0.29 * np.sin(0.054 * t + 0.4 * np.sin(t / 177)) + 0.11 * np.sin(
            0.079 * t
        )
        x[:, 4] += 0.031 * np.sin(t / 61 + 0.7 * np.sin(t / 125))
        x[:, 1] += 1.35 * np.sin(t / 48 + 0.35 * np.sin(t / 82))
        x[:, 2] += 0.43 * np.sin(0.038 * t)
        x[:, 3] += 0.068 * np.sin(t / 33 + 0.55 * np.sin(t / 101))
        x[:, 10] = 0.12 + np.maximum(0, x[:, 6] - 0.18) * 0.5
        offset = self.i - self.start
        controls = self.ctrl[offset : offset + 10]
        x[: len(controls), 8:10] = controls
        x[:, 5] *= 1 - 0.6 * np.clip(x[:, 9] / 0.012, 0, 1)
        part = self.voice[offset * 640 : offset * 640 + 8320]
        a = np.concatenate((self.prev, np.pad(part, (0, 8320 - len(part)))))
        self.prev = a[6400:8320]
        labs = []
        for j in range(10):
            talking = offset + j < len(self.ctrl)
            labs.append(
                (
                    self.turn,
                    self.i + j,
                    a[1920 + 640 * j : 2560 + 640 * j].copy(),
                    self.answer if talking else "",
                    self.events[-1][1] if self.events else "neutral",
                )
            )
        self.i += 10
        return a, x, labs


async def conversation(ws):
    if ws.headers.get("origin") not in {
        f"http://127.0.0.1:{PORT}",
        f"http://localhost:{PORT}",
    }:
        await ws.close(code=1008)
        return
    await ws.accept()
    if lock.locked():
        await ws.send_json(
            {"error": "다른 창에서 07과 대화 중입니다. 그 창을 먼저 닫아 주세요."}
        )
        await ws.close()
        return
    async with lock:
        state = Timeline()
        history = []
        jobs = asyncio.Queue(1)

        async def answer():
            while True:
                epoch, text, raw = await jobs.get()
                try:
                    if raw is not None:
                        text = await asyncio.to_thread(recognize, raw)
                        if epoch != state.turn:
                            continue
                        if not text:
                            raise ValueError("empty speech")
                        await ws.send_json({"heard": text, "epoch": epoch})
                    state.gesture(contextual(text))
                    msg = await asyncio.to_thread(reply, list(history), text)
                    if epoch != state.turn:
                        continue
                    x, c = await asyncio.to_thread(speak, msg)
                    if epoch != state.turn:
                        continue
                    history.extend(
                        [
                            {"role": "user", "content": text},
                            {"role": "assistant", "content": msg},
                        ]
                    )
                    del history[:-6]
                    state.say(msg, x, c)
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    RuntimeError,
                    subprocess.SubprocessError,
                    AssertionError,
                ) as e:
                    print("response error", type(e).__name__, flush=True)
                    if epoch == state.turn:
                        await ws.send_json(
                            {"error": "답변을 준비하지 못했습니다. 다시 말씀해 주세요."}
                        )

        async def commands():
            while True:
                data = await ws.receive_json()
                if "lift" in data:
                    state.target = max(0, min(14, float(data["lift"])))
                elif "gesture" in data:
                    state.gesture(data["gesture"])
                else:
                    state.cancel()
                    if jobs.full():
                        jobs.get_nowait()
                    await ws.send_json({"reset": state.turn})
                    text = str(data.get("text", "")).strip()[:160]
                    raw = None
                    if "pcm" in data:
                        raw = np.frombuffer(
                            base64.b64decode(data["pcm"], validate=True), np.int16
                        )[:160000]
                        if len(raw) < 4800:
                            continue
                    if text or raw is not None:
                        jobs.put_nowait((state.turn, text, raw))

        def prime():
            import requests

            try:
                requests.post(
                    "http://127.0.0.1:11434/api/chat",
                    json={
                        "model": "qwen3.5:9b-q4_K_M",
                        "messages": [{"role": "user", "content": "안녕"}],
                        "stream": False,
                        "think": False,
                        "options": {"num_ctx": 2048, "num_predict": 1},
                    },
                    timeout=105,
                )
            except requests.RequestException:
                pass

        warm = [
            asyncio.create_task(asyncio.to_thread(prime)),
            asyncio.create_task(asyncio.to_thread(logits, np.zeros(16000, np.int16))),
        ]
        engine = await asyncio.to_thread(Engine)
        tasks = [asyncio.create_task(commands()), asyncio.create_task(answer())]
        try:
            start = time.monotonic()
            while not tasks[0].done():
                batch = state.batch()
                result = await asyncio.to_thread(engine.send, *batch)
                frames = []
                for (jpg, alt), (turn, i, pcm, msg, g) in result:
                    frames.append(
                        [i, jpg, base64.b64encode(pcm).decode(), msg, g, alt, turn]
                    )
                if frames:
                    await ws.send_json({"epoch": state.turn, "frames": frames})
                deadline = start + state.i / 25
                if time.monotonic() > deadline + 0.25:
                    start = time.monotonic() - state.i / 25
                await asyncio.sleep(max(0, deadline - time.monotonic()))
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.to_thread(engine.close)
            for t in warm:
                t.cancel()
            await asyncio.gather(*warm, return_exceptions=True)


async def page(request):
    from room import HTML

    return HTMLResponse(
        HTML,
        headers={
            "Cache-Control": "no-store",
            "Permissions-Policy": "microphone=(self)",
        },
    )


app = Starlette(routes=[Route("/", page), WebSocketRoute("/live", conversation)])
if __name__ == "__main__":
    import uvicorn

    guard()
    root.mkdir(exist_ok=True, parents=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, ws_max_size=600000)
