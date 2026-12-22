"""Matched command contrasts, not estimates of human accuracy."""

import json

import numpy as np
from policy import guard, out, partner, root

guard()
cases = json.loads((root / "scripts/face01/cases.json").read_bytes())
timing = json.loads((out / "timings.json").read_bytes())
rows = {}
for key in cases:
    a = {
        p.stem[6:]: np.load(p)["motion61"]
        for p in (out / key / "output").glob("steer_*.npz")
    }
    assert len(a) == 13 and all(
        x.shape == (117, 61) and np.isfinite(x).all() for x in a.values()
    )

    def span(cmd, i, a=a):
        return np.ptp(np.percentile(np.degrees(a[cmd][:, i]), [5, 95]))

    def rms(x):
        return np.sqrt(np.mean(x**2))

    gaze = np.degrees(a["avert"][8:-8, 57] - a["contact"][8:-8, 57]).mean()
    d = {
        "yaw": gaze,
        "without_offset": gaze + np.degrees(0.25),
        "nod": span("nod", 53) - span("still", 53),
        "shake": span("shake", 54) - span("still", 54),
    }
    for emotion in ["happy", "sad", "angry", "fear", "disgust", "surprise"]:
        x = a[emotion] - a["neutral"]
        d[emotion] = rms(x[:, :50])
        d[emotion + "_jaw_deg"] = np.degrees(rms(x[:, 50:53]))
    rows[key] = {k: round(float(v), 5) for k, v in d.items()}
for part in ["0", "12", "012"]:
    for k in [
        "yaw",
        "without_offset",
        "nod",
        "shake",
        "happy",
        "happy_jaw_deg",
        "surprise",
        "angry",
    ]:
        v = [d[k] for key, d in rows.items() if key[-1] in part]
        print(
            part, k, np.round(np.percentile(v, [5, 50, 95]), 4), sum(x > 0 for x in v)
        )
times = [v for key in cases for v in timing[key].values()]
print("seconds", len(times), np.percentile(times, [50, 95]))
ref = np.load(partner)["partner_motion61"]
print(
    "partner pitch/yaw 90% span",
    np.ptp(np.percentile(np.degrees(ref[:, 53:55]), [5, 95], axis=0), axis=0),
)
(out / "metrics.json").write_text(json.dumps(rows))
