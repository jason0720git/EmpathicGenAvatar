"""One GPU at a time. Retarget continuous motion with neutral boundary velocities."""

import json
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
from mine import Path, here, root
from scipy.interpolate import interp1d

sys.path.insert(0, "scripts/gesture_lab")
from capsule import volume


def smooth(t):
    u = np.clip(t, 0, 1)
    return u * u * (3 - 2 * u)


def prepare(clip, row):
    key, start, voice, gain = row
    d = root / "bank" / clip
    d.mkdir(parents=True, exist_ok=True)
    q = np.load(Path("artifacts/gv09") / (key + ".npz"))["q"][
        start : start + 141, :, :2
    ]
    # Reserve time to release the hands after the gesture.
    t = np.arange(113)
    q = interp1d(np.arange(141), q, axis=0)(np.clip((t - 4) * 140 / 104, 0, 140))
    src = np.load("artifacts/gv06/idle.npy")[0, :, :2] * [384, 672]
    ref = np.insert(
        src[[0, 11, 13, 15, 12, 14, 16, 23, 25, 27, 24, 26, 28, 2, 5, 7, 8]],
        1,
        (src[11] + src[12]) / 2,
        axis=0,
    )
    joints = np.tile(ref, (113, 1, 1))
    envelope = (smooth((t - 3) / 14) * smooth((109 - t) / 20))[:, None, None]
    delta = (q - q[:1]) * [3.25, -3.25] * envelope
    for j, h in [(2, 2), (5, 8)]:
        arm = delta[:, h : h + 3]
        joints[:, j : j + 3] += arm[:, :1] + gain * (arm - arm[:, :1])
    joints[:, [0, 14, 15, 16, 17]] += delta[:, 1:2]
    joints[:, 1] = (joints[:, 2] + joints[:, 5]) / 2
    for j, h in [(8, 5), (11, 11)]:
        joints[:, j : j + 2] += delta[:, h : h + 2] * 0.78
    assert (
        np.allclose(joints[[0, -1]], ref)
        and joints[:, :, 0].min() > 12
        and joints[:, :, 0].max() < 372
    )
    cap = cv2.VideoCapture("apps/web/public/sera-body/idle.mp4")
    ok, img = cap.read()
    cap.release()
    assert ok and cv2.imwrite(str(d / "matched.png"), img)
    np.save(d / "target.npy", joints)
    np.save(
        d / "matched-guide.npy", np.stack([volume(ref)] + [volume(j) for j in joints])
    )
    shutil.copyfile(root / voice / "voice.wav", d / "voice.wav")
    return d


if __name__ == "__main__":
    for clip, row in json.loads((here / "motions.json").read_bytes()).items():
        if (root / "bank" / clip / "done.json").exists():
            continue
        d = prepare(clip, row)
        stamp = time.monotonic()
        print("start", clip, flush=True)
        with (d / "model.log").open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "scripts/gesture_lab/mega_probe.py",
                    "--matched",
                ],
                env=dict(os.environ, GV11_CLIP=clip),
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        cap = cv2.VideoCapture(str(d / "matched.mp4"))
        assert sum(1 for _ in iter(cap.grab, False)) == 113
        cap.release()
        (d / "done.json").write_text(
            json.dumps({"seconds": time.monotonic() - stamp, "source": row})
        )
        print("done", clip, time.monotonic() - stamp, flush=True)
