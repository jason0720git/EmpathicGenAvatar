"""Exploratory rerun with additive noise in the model and detector."""

import json

import numpy as np
from compare import setup, torch
from scipy.signal import lfilter
from stabilize import dest, metrics, motion, process, read

run = setup("emage")
rows = {}
for k in ("exact", "conversation", "pause0", "pause1"):
    a, x = read("emage", k)
    tests = {"clean": (a, x)}
    if k.startswith("pause"):
        for seed in (517, 619):
            for pole in (0, 0.95):
                z = lfilter(
                    [1.0], [1.0, -pole], np.random.default_rng(seed).normal(size=len(x))
                )
                y = np.clip(
                    np.rint(
                        (x + z / np.sqrt(np.mean(z * z)) * 10 ** (-35 / 20)) * 32768
                    ),
                    -32768,
                    32767,
                ).astype("<i2")
                with torch.no_grad():
                    torch.manual_seed(1234)
                    out = run(y.tobytes())
                assert out.shape == a.shape and np.isfinite(out).all()
                np.save(dest / f"{k}-{seed}-{pole}.npy", out)
                tests[f"{seed}-{pole}"] = (out, y.astype(float) / 32768)
    for name, (arr, sound) in tests.items():
        u = motion(arr, 30, k)
        for flat in (False, True):
            corrected = process(arr, sound, 30, 85, -45, flat)
            v = motion(corrected, 30, k)
            d = metrics(u, v)
            if k.startswith("pause"):
                t = (np.arange(len(u)) + 0.5) / 15
                quiet = (t >= 2.3) & (t < 2.9)
                resume = (t >= 3.2) & (t < 3.6)
                p, q = [np.linalg.norm(y, axis=2) for y in (u, v)]
                d.update(
                    quiet=q[quiet].mean() / p[quiet].mean(),
                    resume=q[resume].max() / p[resume].max(),
                )
                d["ok"] = bool(d["quiet"] <= 0.30 and d["resume"] <= 1.25)
            rows[f"{k}/{name}/{flat}"] = d
            print(k, name, flat, *[round(float(r), 2) for r in d.values()])
(dest / "noise.json").write_text(json.dumps(rows, allow_nan=False))
