"""Decode the delivered movies again, never score source curves."""

import json
import sys

sys.path.extend(["scripts/gv11","scripts/gv07"])
from contact import trace
from measure import measure
from run import cuts, cv2, lengths, np, r, root


def score(mode):
    p = root / (mode + ".mp4")
    n = sum(lengths)
    info = measure(p, n)
    marks = np.load(p.with_suffix(".npy"))
    wrist = marks[:, 15:17, 1] * 768
    lift = np.max(np.median(wrist, axis=0) - wrist, axis=1)
    samples = [list(range(t - 12, t + 19, 5)) for t in (80, sum(lengths[:6]))]
    events = [sum(lengths[:i]) + cuts[i] for i in cuts]
    samples += [list(range(t, t + 70, 10)) for t in events]
    samples += [list(range(210, 378, 24)), list(range(0, n, n // 7 + 1))]
    frames = {}
    body = []
    feet = []
    for i, f in enumerate(r.read_frames(p)):
        if any(i in row for row in samples):
            frames[i] = cv2.resize(f, (120, 214))
        body.append(cv2.resize(f, (108, 192))[34:140])
        feet.append(cv2.resize(f, (384, 672))[585:669])
    shoes = trace([np.pad(f, ((585, 3), (0, 0), (0, 0))) for f in feet])
    change = np.abs(np.diff(np.array(body, dtype=float), axis=0)).mean(axis=(1, 2, 3))
    cv2.imwrite(
        str(root / (mode + ".jpg")),
        np.vstack([np.hstack([frames[i] for i in row]) for row in samples]),
    )
    for t in events:
        print(mode, t, lift[t : t + 60 : 5].round().astype(int), flush=True)
    return {
        "early": [round(float(lift[t : t + 20].max() - lift[t]), 1) for t in events],
        "sha": info["sha"],
        "visibility": info["visibility"],
        "boundary": [
            round(float(np.median(lift[t - 4 : t + 5])), 1)
            for t in (80, sum(lengths[:6]))
        ],
        "late": [round(float(lift[t + 20 : t + 58].max()), 1) for t in events],
        "peak": round(float(change.max()), 2),
        "peakFrame": int(change.argmax()),
        "shoeRange": np.ptp(shoes, axis=0).round(1).tolist(),
    }


if __name__ == "__main__":
    for mode in sys.argv[1:]:
        report = score(mode)
        print(report, flush=True)
        (root / (mode + "-report.json")).write_text(json.dumps(report))
