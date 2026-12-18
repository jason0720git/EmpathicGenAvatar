"""Index real takes with MediaPipe, storing normalized joint coordinates only."""

import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision

out = Path("artifacts/gv06")
body = Path("apps/web/public/sera-body")
lab = Path("../tmp/sera-video-probe")
clips = {k: body / (k + ".mp4") for k in ("both", "welcome", "heart", "idle")}
for k in ("beat4", "explain", "greet"):
    clips[k] = next(lab.glob("study" + k + "-*.mp4"))
clips["text"] = lab / "gv06talk-6611-576-113-18.mp4"
for take in ("direct", "fixed", "muted", "volume", "front", "matched"):
    if (out / (take + ".mp4")).exists():
        clips[take] = out / (take + ".mp4")


def frames(key):
    cap = cv2.VideoCapture(str(clips[key]))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        yield frame
    cap.release()


if __name__ == "__main__":
    for k in clips:
        p = out / (k + ".npy")
        if p.exists():
            continue
        opt = vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(out / "pose.task")),
            running_mode=vision.RunningMode.VIDEO,
        )
        start = time.perf_counter()
        with vision.PoseLandmarker.create_from_options(opt) as model:
            data = []
            for i, x in enumerate(frames(k)):
                image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(x, cv2.COLOR_BGR2RGB),
                )
                obs = model.detect_for_video(image, i * 40)
                if not obs.pose_landmarks:
                    raise ValueError((k, i))
                data.append([(v.x, v.y, v.visibility) for v in obs.pose_landmarks[0]])
        np.save(p, data)
        print(k, len(data), time.perf_counter() - start, flush=True)
