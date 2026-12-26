"""Matched measurements on 320x400 H05 outputs. Fixed regions are scene-specific."""

from pathlib import Path
import numpy as np, cv2, sys, json
from scipy.ndimage import gaussian_filter1d as smooth

p = Path("artifacts/face06h")
out = Path("artifacts/face06i")


def measure(v):
    a = np.vstack([np.loadtxt(p / f"{v}{i}.csv") for i in range(3)])
    records = json.loads((p / "anchors.json").read_bytes())
    close = []
    opened = []
    for j in range(1, 30, 2):
        for ch, t, prob in records[j]:
            if prob < 0.001:
                continue
            c, w = divmod((ord(ch) - 44032) // 28, 21)
            k = j * 117 + round(25 * t)
            if c in (6, 7, 8, 17):
                close.append((k, a[k - 3 : k, 0].min(), a[k : k + 4, 0].max()))
            if w in (0, 2, 4, 6):
                opened.append(a[k : k + 3, 0].max())
    print(
        v,
        "miss",
        [(t / 25, round(float(d), 2)) for t, d, z in close if d >= 1.5],
        "closure/release, vowel",
        sum(d < 1.5 and z > 2 for t, d, z in close),
        round(float(np.mean(opened)), 2),
    )
    # Flow of tracked image features at the hair tips, neckline and two shoulders.
    file = out / f"{v}-lk.csv"
    if not file.exists() or any(
        (p / f"{v}{j}.npy").stat().st_mtime > file.stat().st_mtime for j in range(3)
    ):
        cv2.setNumThreads(2)
        prev = None
        rows = []
        for j in range(3):
            for frame in np.load(p / f"{v}{j}.npy", mmap_mode="r"):
                gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
                if prev is not None:
                    pts = []
                    for x, y, w, h in [
                        (65, 117, 46, 69),
                        (207, 117, 46, 69),
                        (110, 172, 100, 47),
                        (15, 184, 86, 62),
                        (219, 184, 86, 62),
                    ]:
                        q = cv2.goodFeaturesToTrack(
                            prev[y : y + h, x : x + w], 24, 0.01, 4
                        )
                        pts.append(
                            q.reshape(-1, 2) + np.float32([x, y])
                            if q is not None
                            else np.empty((0, 2), "f")
                        )
                    q = np.vstack(pts)
                    b, ok, e = cv2.calcOpticalFlowPyrLK(
                        prev, gray, q, None, winSize=(15, 15), maxLevel=2
                    )
                    delta = b - q
                    delta[(ok[:, 0] == 0) | (e[:, 0] > 14)] = np.nan
                    shifts = [
                        np.nanmedian(z, axis=0)
                        for z in np.split(delta, np.cumsum(list(map(len, pts)))[:-1])
                    ]
                    rows.append(np.ravel(shifts))
                prev = gray
        np.savetxt(file, rows)
    rows = np.loadtxt(file).reshape(-1, 5, 2)
    hair = np.nanmean(rows[:, :2], axis=1)
    neck = rows[:, 2]
    shoulder = np.nanmean(rows[:, 3:], axis=1)
    idx = np.arange(1, len(rows) + 1)
    turns = np.flatnonzero(np.diff(np.sign(np.gradient(smooth(a[:, 4], 1.6)))) != 0)
    near = np.zeros(len(idx), bool)
    for t in turns:
        if np.ptp(a[max(0, t - 10) : t + 11, 4]) > 2:
            near |= abs(idx - t) <= 5
    hair_err = np.loadtxt(p / f"{v}-hair.csv")[:, 2]
    for name, d in [
        ("hair-neck", hair - neck),
        ("neck-shoulder", neck - shoulder),
        ("hair-face", hair_err[:, None]),
    ]:
        x = np.linalg.norm(d, axis=1)
        print(
            name,
            "all/turn/seam p95 max.time",
            np.round(
                [
                    np.nanpercentile(x[m], 95)
                    for m in [idx > 0, near, abs((idx + 58) % 117 - 58) < 10]
                ]
                + [(np.nanargmax(x) + 1) / 25],
                3,
            ),
        )


def matched(versions):
    # Select evaluation frames once from the baseline to avoid moving the target.
    a = np.vstack([np.loadtxt(p / f"R{i}.csv") for i in range(3)])
    roll = smooth(a[:, 4], 1.6)
    turns = np.flatnonzero(np.diff(np.sign(np.gradient(roll))) != 0)
    near = np.zeros(len(roll) - 1, bool)
    for j in turns:
        if np.ptp(roll[max(0, j - 10) : j + 11]) > 2:
            near[max(0, j - 5) : j + 6] = True
    print("fixed reversal frames", near.sum())
    for v in versions:
        x = np.loadtxt(p / f"{v}-hair.csv")[:, 2]
        a = np.vstack([np.loadtxt(p / f"{v}{i}.csv") for i in range(3)])
        r = smooth(a[:, 4], 1.6)
        rows = np.loadtxt(out / f"{v}-lk.csv").reshape(-1, 5, 2)
        hair = np.nanmean(rows[:, :2], axis=1)
        neck = rows[:, 2]
        shoulder = np.nanmean(rows[:, 3:], axis=1)
        print(
            v,
            "matched face, tips, neck, 46.8, 93.6, 99..102 roll speed, roll amplitude",
            np.round(
                [
                    np.percentile(x[near], 95),
                    *[
                        np.nanpercentile(np.linalg.norm(y[near], axis=1), 95)
                        for y in [hair - neck, neck - shoulder]
                    ],
                    x[1169],
                    x[2339],
                    np.abs(np.gradient(r) * 25)[2475:2550].max(),
                    np.ptp(r[2475:2550]),
                ],
                3,
            ),
        )


if __name__ == "__main__":
    for v in sys.argv[1:]:
        measure(v)
    matched(sys.argv[1:])
