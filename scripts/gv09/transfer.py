"""Map measured joint changes onto SERA proportions. Keep treatment pairs identical above waist."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from capture import root
from scipy.interpolate import interp1d

sys.path.insert(0, "scripts/gesture_lab")
from capsule import volume

cases = {"shift": "comfort", "step": "compare"}
idx = [0, 11, 13, 15, 12, 14, 16, 23, 25, 27, 24, 26, 28, 2, 5, 7, 8]


def prepare(kind, mode):
    if kind not in cases or mode not in ("fixed", "real", "corrected"):
        raise ValueError("unknown condition")
    d = root / f"{kind}-{mode}"
    if (d / "done.json").exists():
        return d
    d.mkdir(exist_ok=True)
    _, key, i, *_ = json.loads((root / "events.json").read_bytes())[kind][0]
    q = np.load(root / (key + ".npz"))["q"][i : i + 141, :, :2]
    q = interp1d(np.arange(141), q, axis=0)(np.arange(113) * 30 / 24)
    src = np.load("artifacts/gv06/idle.npy")[0, :, :2] * [384, 672]
    ref = np.insert(src[idx], 1, (src[11] + src[12]) / 2, axis=0)
    joints = np.tile(ref, (113, 1, 1))
    delta = (q - q[:1]) * [3.25, -3.25]
    for j, h in [(2, 2), (5, 8)]:
        joints[:, j] += delta[:, h]
        for k in [1, 2]:
            joints[:, j + k] += delta[:, h + k]
    joints[:, [0, 14, 15, 16, 17]] += delta[:, 1:2]
    joints[:, 1] = (joints[:, 2] + joints[:, 5]) / 2
    if mode != "fixed":
        for j, h in [(8, 5), (11, 11)]:
            joints[:, j] += delta[:, h]
            joints[:, j + 1] += delta[:, h + 1]
            if kind == "step" and j == 8:
                joints[:, j + 2] += delta[:, h + 2]
                joints[:, j + 2, 0] = np.maximum(joints[:, j + 2, 0], ref[13, 0] + 18)
                joints[:, j + 2, 1] = np.minimum(joints[:, j + 2, 1], ref[j + 2, 1])
        if mode == "corrected":
            # The source stance is wider. Open instead of crossing the other shoe.
            if kind == "step":
                outward = np.clip(-delta[:, 7, 0], 0, 23)
                joints[:, 10, 0] = ref[10, 0] + outward
                joints[:, 10, 1] = ref[10, 1] + np.clip(delta[:, 7, 1] * 2.2, -24, 0)
                joints[:, 9, 0] += outward * 0.65
                joints[:, 12] = ref[12] + delta[:, 12] * 0.4
            else:
                joints[:, 8:14] = ref[8:14] + (joints[:, 8:14] - ref[8:14]) * 0.65
    assert np.all(joints[:, :, 0] > 10) and np.all(joints[:, :, 0] < 374)
    cap = cv2.VideoCapture("apps/web/public/sera-body/idle.mp4")
    ok, img = cap.read()
    cap.release()
    assert ok
    cv2.imwrite(str(d / "matched.png"), img)
    np.save(d / "target.npy", joints)
    np.save(
        d / "matched-guide.npy", np.stack([volume(ref)] + [volume(j) for j in joints])
    )
    shutil.copyfile(Path("artifacts/gv07") / cases[kind] / "voice.wav", d / "voice.wav")
    return d


if __name__ == "__main__":
    for name in sys.argv[1:]:
        kind, mode = name.split("-")
        d = prepare(kind, mode)
        if (d / "done.json").exists():
            continue
        start = time.perf_counter()
        with (d / "model.log").open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "scripts/gesture_lab/mega_probe.py",
                    "--matched",
                ],
                env=dict(os.environ, GV09_RUN=name),
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        cap = cv2.VideoCapture(str(d / "matched.mp4"))
        assert sum(1 for _ in iter(cap.grab, False)) == 113
        cap.release()
        (d / "done.json").write_text(
            json.dumps({"seconds": time.perf_counter() - start})
        )
        print(name, time.perf_counter() - start, flush=True)
