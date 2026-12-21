"""Contact constraints on measured shoe edges. No synthetic steps on planted clips."""

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d


def ease(x):
    u = np.clip(x, 0, 1)
    return u * u * (3 - 2 * u)


def trace(frames):
    records = []
    for frame in frames:
        y, x = np.where(cv2.cvtColor(frame[585:669, 85:300], cv2.COLOR_BGR2GRAY) < 65)
        if len(x) < 180:
            raise ValueError("black shoes not visible")
        lo, hi = np.percentile(x, [1, 99])
        left = x < (lo + hi) / 2
        records.append(
            [
                lo + 85,
                hi + 85,
                585 + np.percentile(y[left], 98),
                585 + np.percentile(y[~left], 98),
            ]
        )
    return np.asarray(records)


def stabilize(frames, step=False):
    raw = trace(frames)
    pos = gaussian_filter1d(raw, 0.8, axis=0)
    center = np.median(raw[:8], axis=0) if step else np.median(raw, axis=0)
    desired = np.tile(center, (len(frames), 1))
    if step:
        # Dedicated GV10 counterexample. Swing interval measured from the raw shoe track.
        t = np.arange(len(frames))
        desired[:, 1] += 24 * ease((t - 53) / 8)
        desired[:, 3] -= 11 * np.sin(np.pi * np.clip((t - 50) / 15, 0, 1)) ** 2
    elif np.max(np.abs(pos - center)) > 7:
        raise ValueError("Not a stable support interval")
    y, x = np.mgrid[460:672, :384].astype("float32")
    weight = ease((y - 468) / 137) * ease((x - 95) / 50) * ease((300 - x) / 48)
    out = []
    for f, (dl, dr, ul, ur), point in zip(frames, desired - pos, pos, strict=True):
        a = f.copy()
        lateral = ease((x - (point[0] + point[1]) * 0.5 + 6) / 12)
        dx = weight * (dl + (dr - dl) * lateral)
        dy = weight * (ul + (ur - ul) * lateral)
        a[460:] = cv2.remap(
            f,
            (x - dx).astype("float32"),
            (y - dy).astype("float32"),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        out.append(a)
    return out


if __name__ == "__main__":
    import json
    from pathlib import Path

    from common import r, root

    v = list(r.read_frames(Path("artifacts/gv09/step-corrected/matched.mp4")))
    fixed = stabilize(v, True)
    data = {}
    for key, arr in [("before", v), ("after", fixed)]:
        p = trace(arr)
        lift = p[:15, 3].mean() - p[:, 3]
        data[key] = [
            float(lift.max()),
            float(np.ptp(p[:, 0])),
            float(np.abs(np.diff(p[43:76, 1]))[lift[44:76] < 3].sum()),
        ]
    print(data)
    (root / "step.json").write_text(json.dumps(data))
    pic = cv2.vconcat(
        [
            cv2.hconcat([x[i][505:670, 120:277] for i in [49, 52, 55, 57, 59, 61, 65]])
            for x in [v, fixed]
        ]
    )
    cv2.imwrite(str(root / "step.jpg"), pic)
    # Lower-body-only view. Do not pair synthesized speech with an undriven mouth.
    enc = r.encoder(root / "step.mp4", 768, 672, Path("artifacts/gv09/step/audio.wav"))
    for i in range(167):
        j = round(np.clip((i - 25) / 116, 0, 1) * 112)
        view = cv2.hconcat([x[j][336:672, 96:288] for x in [v, fixed]])
        enc.stdin.write(cv2.resize(view, (768, 672)).tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
