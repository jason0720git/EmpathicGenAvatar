"""Re-track encoded pixels. Exclude separate scenario cuts from motion metrics."""

import json
import sys

sys.path.extend(["scripts/gv11", "scripts/gv07"])
from contact import trace
from measure import measure
from movie import cv2, length, np, onsets, r, root


def score(k):
    path = root / (k + ".mp4")
    result = measure(path, sum(length))
    marks = np.load(path.with_suffix(".npy"))
    frames = list(r.read_frames(path))
    shots = []
    events = []
    delayed = []
    idle = []
    shoes = []
    changes = []
    still = []
    for i, n in enumerate(length):
        lo = sum(length[:i])
        hi = lo + n
        at = onsets[i]
        w = marks[lo:hi, 15:17, 1] * 768
        lift = np.max(np.median(w[-20:], axis=0) - w, axis=1)
        events.append(
            round(float(lift[at : at + (20 if i % 2 else 66)].max() - lift[at]), 1)
        )
        delayed.append(round(float(lift[at + 20 : at + 66].max() - lift[at]), 1))
        idle.append(round(float(np.ptp(lift[at + 66 :])), 1))
        seq = frames[lo:hi]
        foot = trace([cv2.resize(f, (384, 672)) for f in seq])
        shoes.append(round(float(np.ptp(foot, axis=0).max()), 2))
        change = np.abs(
            np.diff(
                np.array([cv2.resize(f, (108, 192))[34:140] for f in seq], dtype=float),
                axis=0,
            )
        ).mean(axis=(1, 2, 3))
        changes.append(round(float(change.max()), 2))
        still.append(int(np.sum(change[at : at + 30] < 0.12)))
        shots.append(
            np.hstack(
                [
                    cv2.resize(seq[at + t], (106, 188))
                    for t in [-3, 1, 5, 9, 13, 17, 22, 28, 40, 64]
                ]
            )
        )
    cv2.imwrite(str(root / (k + ".jpg")), np.vstack(shots))
    return {
        "sha": result["sha"],
        "lift": events,
        "delayed": delayed,
        "idle": idle,
        "shoe": shoes,
        "peak": changes,
        "still": still,
        "visibility": round(float(result["visibility"]), 3),
    }


if __name__ == "__main__":
    for k in sys.argv[1:]:
        d = score(k)
        print(k, d["lift"], max(d["shoe"]), max(d["peak"]), d["still"], flush=True)
        (root / (k + "-metrics.json")).write_text(json.dumps(d))
