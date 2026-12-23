import numpy as np, cv2, json, hashlib
from pathlib import Path

p = Path("artifacts/face06")


def measure(f):
    cap = cv2.VideoCapture(str(f))
    assert cap.get(5) == 25 and cap.get(7) == 117, f
    k = f.name[:3]
    y = 298 if k == "K06" else 251
    a = []
    tracks = []
    for i in range(117):
        im = cv2.cvtColor(cap.read()[1], 6)
        a.append(im[y - 16 : y + 16, 250:330])
        if k == "K06":
            if not i:
                ref = im
            row = []
            for x, b, w, h in [
                (267, 39, 33, 24),
                (272, 247, 47, 32),
                (438, 404, 58, 42),
                (36, 102, 30, 35),
            ]:
                r = 20
                _, score, _, pos = cv2.minMaxLoc(
                    cv2.matchTemplate(
                        im[b - r : b + h + r, x - r : x + w + r],
                        ref[b : b + h, x : x + w],
                        cv2.TM_CCOEFF_NORMED,
                    )
                )
                row.extend([float(np.linalg.norm(np.array(pos) - r)), score])
            tracks.append(row)
    out = {"mouth_std": round(float(np.std(a, axis=0).mean()), 2)}
    if tracks:
        out["p95"] = np.round(
            np.percentile(np.array(tracks)[:, ::2], 95, axis=0), 2
        ).tolist()
        out["min_corr"] = np.round(
            np.min(np.array(tracks)[:, 1::2], axis=0), 2
        ).tolist()
    return out


data = {f.name: measure(f) for f in sorted(p.glob("K??-*-??.mp4"))}
assert len(data) == 48
if (p / "first/K06-sad1-m0.mp4").exists():
    data["first"] = measure(p / "first/K06-sad1-m0.mp4")
data["wav"] = {
    f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in p.glob("*.wav")
}
assert len(set(data["wav"].values())) == 6
(p / "evidence.json").write_text(json.dumps(data, indent=2))
for key in data:
    if "sad1" in key or key == "first":
        print(key, data[key])
