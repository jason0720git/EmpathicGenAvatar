"""Counterexample probe after selection. Vary only detector noise."""

import json
import shutil
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R
from stabilize import arms, dest, metrics, motion, process, read, root

choice = json.loads((dest / "selection.json").read_bytes())["emage"]["fixed"]
args = (30, choice["tau"], choice["db"])
rows = {}
for key in ("exact", "conversation", "pause0", "pause1"):
    a, x = read("emage", key)
    b = process(a, x, *args)

    def native(y):
        q = y.reshape(-1, 22, 3)[:, arms]
        return (
            (
                R.from_rotvec(q[:-1].reshape(-1, 3)).inv()
                * R.from_rotvec(q[1:].reshape(-1, 3))
            )
            .as_rotvec()
            .reshape(-1, 6, 3)
        )

    rows[key] = {"lag30_ms": metrics(native(a), native(b))["lag_ms"] / 2}
    if key.startswith("pause"):
        noise = np.random.default_rng(421).normal(size=len(x))
        noise /= np.sqrt(np.mean(noise**2))
        v = np.linalg.norm(motion(a, 30, key), axis=2)
        t = (np.arange(len(v)) + 0.5) / 15
        mid = (t >= 2.3) & (t < 2.9)
        late = (t >= 3.6) & (t < 4.2)
        for db in [-55, -45, -35]:
            y = process(a, x + noise * 10 ** (db / 20), *args)
            z = np.linalg.norm(motion(y, 30, key), axis=2)
            rows[key][str(db)] = z[mid].mean() / v[mid].mean()
        w = np.linalg.norm(motion(b, 30, key), axis=2)
        rows[key]["late_peak"] = w[late].max() / v[late].max()
        rows[key]["near_static_fraction"] = np.mean(w[mid].max(axis=1) < 1)
    else:
        shutil.copyfile(root / (key + ".wav"), dest / (key + ".wav"))
print(rows)
(dest / "stress.json").write_text(json.dumps(rows, allow_nan=False))
template = Path(__file__).with_name("preview.html").read_text(encoding="utf8")
(dest / "index.html").write_text(
    template.replace("/*POSES*/", (dest / "poses.json").read_text()), encoding="utf8"
)
