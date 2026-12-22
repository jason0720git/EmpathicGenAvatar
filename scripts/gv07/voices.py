"""Create original Korean dialogue. Existing successful requests are reused."""

import io
import json
import sys
import wave
from pathlib import Path

import numpy as np
import requests
from dotenv import dotenv_values
from scipy.signal import resample_poly

study = "face01" if "--face01" in sys.argv else "gv15" if "--gv15" in sys.argv else "gv14" if "--gv14" in sys.argv else "gv13" if "--gv13" in sys.argv else "gv12" if "--gv12" in sys.argv else "gv11" if "--gv11" in sys.argv else "gv07"
root = Path("artifacts") / study
cases = json.loads((Path("scripts") / study / "cases.json").read_bytes())
for name, (text, stance, exp, style) in cases.items():
    d = root / name
    d.mkdir(exist_ok=True, parents=True)
    if (d / "voice.wav").exists():
        continue
    resp = requests.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": "Bearer " + dotenv_values(".env")["OPENAI_API_KEY"]},
        json={
            "model": "gpt-4o-mini-tts",
            "voice": name.split("_")[1] if study=="gv14" and name.startswith("guest_") else "ash" if name.startswith("guest_") else "marin",
            "input": text,
            "instructions": ("한국어 고객. " if study=="gv14" and name.startswith("guest_") else "한국어 남성 고객. " if name.startswith("guest_") else "한국어 여성 상담사. ") + "자연스러운 대화 속도로 4초 안에 말한다. "
            + style,
            "response_format": "wav",
        },
        timeout=70,
    )
    resp.raise_for_status()
    with wave.open(io.BytesIO(resp.content)) as f:
        assert f.getnchannels() == 1 and f.getsampwidth() == 2
        v = resample_poly(
            np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float),
            16000,
            f.getframerate(),
        )
    (d / "source.wav").write_bytes(resp.content)
    print(name, len(v) / 16000, flush=True)
    if len(v) > 74400:
        raise ValueError("long take")
    with wave.open(str(d / "voice.wav"), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(
            np.pad(v, (0, 74400 - len(v)))
            .round()
            .clip(-32768, 32767)
            .astype("<i2")
            .tobytes()
        )
