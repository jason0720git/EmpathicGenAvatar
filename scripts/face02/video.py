"""Measure public demo panels and frozen Ditto outputs separately."""

import json
import os
import sys

import cv2
import numpy as np
from policy import guard, out, root

guard()
os.chdir(root)
sys.path.insert(0, str(root / "scripts/face01"))
from measure import detector, features

d = detector()
rows = {}


def read(f, panels):
    c = cv2.VideoCapture(str(f))
    total = int(c.get(cv2.CAP_PROP_FRAME_COUNT))
    assert total >= 25
    sample = set(np.linspace(0, total - 1, 50, dtype=int))
    frames = []
    images = []
    for i in range(total):
        if not c.grab():
            break
        if i not in sample:
            continue
        _, im = c.retrieve()
        crops = panels(im)
        vals = []
        for a in crops:
            try:
                vals.append(features(d, a))
            except ValueError:
                vals.append(np.full(18, np.nan))
        frames.append(vals)
        if len(frames) % 10 == 1:
            images.append(np.hstack([cv2.resize(a, (108, 108)) for a in crops]))
    c.release()
    key = f.parent.name if f.name == "portrait.mp4" else f.stem
    cv2.imwrite(str(out / (key + ".jpg")), np.vstack(images))
    arr = np.array(frames)
    np.save(out / (key + ".npy"), arr)
    good = arr[np.isfinite(arr).all(axis=(1, 2))]
    r = {"valid": len(good), "sample": len(arr)}
    if len(good) > 4:
        for j, k in [
            (0, "inner"),
            (8, "smile"),
            (11, "blink"),
            (14, "yaw"),
            (17, "jaw"),
        ]:
            x = good[:, 0, j]
            r[k] = [round(float(np.ptp(np.percentile(x, [5, 95]))), 4)]
            if len(crops) == 2:
                r[k].append(round(float(np.corrcoef(x, good[:, 1, j])[0, 1]), 3))
    rows[key] = r
    print(key, r)
    (out / "observed.json").write_text(json.dumps(rows, allow_nan=False))


for f in sorted((out / "FactorPortrait/static/figures_video/cross").glob("mgr*.mp4")):
    read(f, lambda im: np.array_split(im, 6, axis=1)[4:])
for f in sorted((out / "EmbodiedHead/docs/assets").glob("?-?.mp4")):
    read(f, lambda im: [im[558:990, 834:1266]])
for key in json.loads((root / "scripts/face01/cases.json").read_bytes()):
    read(root / "artifacts/face01" / key / "portrait.mp4", lambda im: [im])
