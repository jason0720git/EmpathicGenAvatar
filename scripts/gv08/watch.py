"""Decode the delivered comparison, including transitions and high motion cuts."""

import json

import cv2
import numpy as np
from audit import r, root

for k in r.cases:
    d = root / k
    if not (d / "receipt.json").exists():
        continue
    frames = list(r.read_frames(d / "review.mp4"))
    assert len(frames) == 167
    rows = [
        cv2.resize(frames[i], (378, 224), interpolation=cv2.INTER_AREA)
        for i in (15, 42, 57, 72, 90, 108, 142)
    ]
    cv2.imwrite(str(root / (k + "-watch.jpg")), cv2.vconcat(rows))
    idx = json.loads((d / "receipt.json").read_bytes())["order"].index("C")
    bodies = [v[139:472, 432 * idx + 27 : 432 * idx + 405] for v in frames]
    gray = np.asarray(
        [
            cv2.resize(
                cv2.cvtColor(b, cv2.COLOR_BGR2GRAY),
                (90, 80),
                interpolation=cv2.INTER_AREA,
            )
            for b in bodies
        ],
        float,
    )
    diff = np.abs(np.diff(gray, axis=0)).mean((1, 2))
    peaks = []
    for i in np.argsort(-diff):
        if 3 <= i < 163 and all(abs(p - i) > 12 for p in peaks):
            peaks.append(int(i))
        if len(peaks) == 3:
            break
    print(k, peaks, [round(float(diff[i]), 2) for i in peaks])
    rows = [
        cv2.hconcat(
            [
                cv2.resize(bodies[j], (123, 109), interpolation=cv2.INTER_AREA)
                for j in range(i - 2, i + 4)
            ]
        )
        for i in peaks
    ]
    cv2.imwrite(str(root / (k + "-fast.jpg")), cv2.vconcat(rows))
