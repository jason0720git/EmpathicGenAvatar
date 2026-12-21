"""Machine checks are triage. Human-like motion must be judged again on the final mux."""

import json
import sys
import time

import cv2
import numpy as np
from mine import here, root

sys.path.insert(0, "scripts/gv09")
from review import metrics, r


def inspect(clip):
    d = root / "bank" / clip
    data = metrics(d)
    v = list(r.read_frames(d / "matched.mp4"))
    m = np.load(d / "matched.npy")[:, :, :2] * [384, 672]
    wrist = m[:, [15, 16]] - m[:, [11, 12]]
    speed = np.linalg.norm(np.diff(wrist, axis=0), axis=2).max(1)
    data["end"] = round(
        float(np.linalg.norm(wrist[-5:].mean(0) - wrist[:5].mean(0), axis=1).max()), 2
    )
    data["peak"] = int(
        np.argmax(np.linalg.norm(wrist - wrist[:5].mean(0), axis=2).max(1))
    )
    data["rapid"] = int(speed.argmax())
    data["flash"] = round(float(np.ptp([f[170:490, :24].mean() for f in v])), 2)
    cover = cv2.hconcat(
        [
            cv2.resize(v[i], (116, 203), interpolation=cv2.INTER_AREA)
            for i in [0, 17, 30, 44, 56, 72, 89, 103, 112]
        ]
    )
    fast = max(3, min(data["rapid"], 107))
    detail = cv2.hconcat(
        [
            cv2.resize(v[i][110:410, 14:370], (116, 97), interpolation=cv2.INTER_AREA)
            for i in range(fast - 3, fast + 6)
        ]
    )
    cv2.imwrite(str(d / "check.jpg"), cv2.vconcat([cover, detail]))
    (d / "screen.json").write_text(json.dumps(data))


if __name__ == "__main__":
    for name in json.loads((here / "motions.json").read_bytes()):
        folder = root / "bank" / name
        if "--wait" in sys.argv:
            limit = time.monotonic() + 150
            while not (folder / "done.json").exists() and time.monotonic() < limit:
                time.sleep(2)
        if (folder / "done.json").exists() and not (folder / "screen.json").exists():
            inspect(name)
