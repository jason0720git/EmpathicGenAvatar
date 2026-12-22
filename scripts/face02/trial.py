"""Official STEER motion-only inference with shared loaded weights."""

import functools
import json
import sys
import time

import numpy as np
from policy import guard, out, partner, repo, root
from scipy.io import wavfile

guard()
sys.path.insert(0, str(repo))
import run_inference as model
import torch

model.load_steer = functools.lru_cache(None)(model.load_steer)
meta = dict(np.load(partner))
cases = json.loads((root / "scripts/face01/cases.json").read_bytes())
results = {}


def run(folder, args=""):
    sys.argv = [
        "run_inference.py",
        "--example",
        str(folder),
        "--no-render",
        *args.split(),
    ]
    torch.cuda.synchronize()
    start = time.perf_counter()
    model.main()
    torch.cuda.synchronize()
    tag = args.split()[-1] if args else "base"
    a = np.load(folder / "output" / f"steer_{tag}.npz")["motion61"]
    assert np.isfinite(a).all() and a.shape[1] == 61
    results.setdefault(folder.name, {})[args or "base"] = time.perf_counter() - start
    (out / "timings.json").write_text(json.dumps(results))
    return a


run(partner.parent)
for key in sorted(cases, key=lambda k: k[-1]):
    rate, x = wavfile.read(root / "artifacts/face01" / key / "voice.wav")
    assert rate == 16000 and x.dtype == np.int16
    folder = out / key
    folder.mkdir(exist_ok=True)
    n = (len(x) + 639) // 640
    d = {
        k: v[:n] if k in ("partner_motion61", "partner_gaze") else v
        for k, v in meta.items()
    }
    np.savez(
        folder / "inputs.npz",
        **dict(
            d,
            target_audio=np.pad(x.astype("f") / 32768, (0, n * 640 - len(x))),
            partner_audio=np.zeros(n * 640, "f"),
            n_frames=n,
        ),
    )
    a = run(folder)
    if key == "neutral0":
        print("repeat max", np.abs(a - run(folder)).max())
    for cmd in [
        "--gaze contact",
        "--gaze avert",
        "--head nod",
        "--head still",
        "--head shake",
        "--emotion happy",
        "--emotion sad",
        "--emotion surprise",
        "--emotion angry",
        "--emotion fear",
        "--emotion disgust",
        "--emotion neutral",
    ]:
        run(folder, cmd)
