"""Local chart of measured rotation components, in degrees."""

import json

import numpy as np
from policy import guard, out, root
from scipy.io import wavfile

guard()
src = root / "scripts/face01"
data = {}
labels = json.loads((src / "labels.json").read_bytes())
for key, case in json.loads((src / "cases.json").read_bytes()).items():
    series = {}
    x = np.load(out / key / "inputs.npz")["target_audio"]
    wavfile.write(
        root / f"apps/web/public/face01/media/steer-{key}.wav",
        16000,
        (x * 32768).astype("int16"),
    )
    for cmd, i in [
        ("contact", 57),
        ("avert", 57),
        ("nod", 53),
        ("still", 53),
        ("shake", 54),
        ("still", 54),
    ]:
        a = np.load(out / key / "output" / f"steer_{cmd}.npz")["motion61"]
        series[cmd + str(i)] = np.degrees(a[:, i]).astype(float).round(3).tolist()
    data[key] = {"label": labels[key[:-1]] + " · " + case[0], "series": series}
(root / "apps/web/public/face01/media/steer.json").write_text(json.dumps(data))
