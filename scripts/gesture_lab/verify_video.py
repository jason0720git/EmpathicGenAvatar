"""Decode all candidate streams and check audio/video alignment & pose proxies."""

import json
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from photoreal import cv2, out, stretch, target, track
from pose_index import clips
from scipy.ndimage import gaussian_filter1d

bench = json.loads((out / "bench.json").read_text())
web = Path("apps/web/public/gv06/media")
web.mkdir(parents=True, exist_ok=True)
target_arm = stretch(target("exact"), 70).reshape(70, 4, 2)
metrics = {}
for k in (
    "both",
    "idle",
    "text",
    "direct",
    "muted",
    "fixed",
    "volume",
    "front",
    "matched",
):
    if k not in clips:
        continue
    a = stretch(track(k), 70).reshape(70, 4, 2)
    marks = np.load(out / (k + ".npy"))
    feet = gaussian_filter1d(marks[:, [27, 28], :2], 2, axis=0)
    movement = np.linalg.norm(a[:, 2:] - a[:1, 2:], axis=-1)
    metrics[k] = {
        "position": np.sqrt(((a - target_arm) ** 2).sum(2).mean(1)).mean(),
        "wrist95": np.percentile(movement, 95),
        "foot95": np.percentile(
            np.linalg.norm((feet - feet[0]) * [576, 1024], axis=2), 95
        ),
        "visibility": np.percentile(marks[:, [15, 16], 2], 5),
    }
    print(k, [round(float(x), 3) for x in metrics[k].values()])
for k in bench:
    file = out / (k + ".mp4")
    cap = cv2.VideoCapture(str(file))
    assert cap.get(5) == 25
    count = 0
    while cap.grab():
        count += 1
    cap.release()
    assert count == 167
    pcm = subprocess.check_output(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-i",
            str(file),
            "-map",
            "0:a",
            "-f",
            "s16le",
            "-",
        ]
    )
    if k == "baseline":
        ref = pcm
    assert len(pcm) >= 167 * 1280 and pcm == ref
    if k != "retrieval":
        shutil.copyfile(file, web / file.name)
(out / "metrics.json").write_text(json.dumps(metrics, allow_nan=False))
