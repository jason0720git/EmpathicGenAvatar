"""Causal selection probe: pick one take from the first second and play at native rate."""

import json
import time

import numpy as np
from photoreal import (
    clips,
    features,
    out,
    process,
    read,
    sample,
    skeleton,
    stretch,
    track,
)
from pose_index import cv2
from stabilize import root

a = np.load(root / "emage-prefix-0.npy")
_, x = read("emage", "exact")
tracks = {
    k: track(k)
    for k in clips
    if k not in ("text", "direct", "fixed", "muted", "volume", "front", "matched")
}


def rate(k):
    v = cv2.VideoCapture(str(clips[k]))
    r = v.get(cv2.CAP_PROP_FPS)
    v.release()
    return r


prefix = {k: stretch(v[: round(rate(k))], 15) for k, v in tracks.items()}
times = []
for i in range(20):
    start = time.perf_counter()
    p = np.asarray(skeleton(sample(process(a, x[:16000], 30, 85, -45), 30, 15)))[
        :, :, :2
    ] * [1, -1]
    t = stretch(features(p, [16, 17, 18, 19, 20, 21]), 15)
    errors = {k: np.linalg.norm(v - t, axis=1).mean() / 2 for k, v in prefix.items()}
    times.append(1000 * (time.perf_counter() - start))
summary = {
    "errors": errors,
    "best": min(errors, key=errors.get),
    "median_ms": np.median(times),
}
print(summary)
(out / "prefix.json").write_text(json.dumps(summary))
