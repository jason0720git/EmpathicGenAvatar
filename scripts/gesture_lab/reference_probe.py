"""Post-hoc clean reference and per-joint recovery limit, using cached noisy poses."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R
from stabilize import (
    arms,
    counts,
    dest,
    metrics,
    motion,
    process,
    read,
    sample,
    skeleton,
)

results = {}
views = json.loads((dest / "poses.json").read_text())
views["limited"] = {}
for limit in (False, True):
    rows = {}
    for k in ("exact", "conversation", "pause0", "pause1"):
        a, x = read("emage", k)
        cases = {"clean": a}
        if k.startswith("pause"):
            for seed in (517, 619):
                for pole in (0, 0.95):
                    tag = f"{seed}-{pole}"
                    cases[tag] = np.load(dest / f"{k}-{tag}.npy")
        for name, raw in cases.items():
            b = process(raw, x, 30, 85, -45, limit=limit)
            n = 105 if k.startswith("pause") else 45
            np.testing.assert_allclose(
                process(raw[:n], x[: n * 16000 // 30], 30, 85, -45, limit=limit), b[:n]
            )
            if limit and name == "clean":
                views["limited"][k] = [
                    skeleton(sample(y, 30, counts[k])) for y in (raw, b)
                ]
            u, v = [motion(y, 30, k) for y in (raw, b)]
            d = metrics(u, v)
            if k.startswith("pause"):
                t = (np.arange(len(u)) + 0.5) / 15
                quiet = (t >= 2.3) & (t < 2.9)
                resume = (t >= 3.2) & (t < 3.6)
                p, q = [np.linalg.norm(y, axis=2) for y in (u, v)]
                r, s = [R.from_rotvec(y[120].reshape(22, 3)[arms]) for y in (raw, b)]
                d.update(
                    quiet=q[quiet].mean() / p[quiet].mean(),
                    resume=q[resume].max() / p[resume].max(),
                    error=np.rad2deg((r.inv() * s).magnitude()).max(),
                )
                d["ok"] = bool(d["quiet"] <= 0.30 and d["resume"] <= 1.25)
            rows[f"{k}/{name}"] = d
    noisy = [v for k, v in rows.items() if not k.endswith("clean")]
    print(
        limit,
        sum(v["ok"] for v in noisy),
        max(v["resume"] for v in noisy),
        max(v["error"] for v in noisy),
        [
            (round(v["retain"], 3), round(v["p95"], 3), round(v["lag_ms"]))
            for v in list(rows.values())[:2]
        ],
    )
    results[str(limit)] = rows
(dest / "reference.json").write_text(json.dumps(results, allow_nan=False))

template = Path(__file__).with_name("preview.html").read_text(encoding="utf8")
(dest / "index.html").write_text(
    template.replace("/*POSES*/", json.dumps(views)), encoding="utf8"
)
