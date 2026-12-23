import cv2, numpy as np, mediapipe as mp, subprocess, imageio_ffmpeg, os
from pathlib import Path

os.chdir("artifacts/face06")
for s in ["sad1", "joy1", "doubt1", "shock1", "anger0", "anger1"]:
    p = (
        f"../face04/{s}.wav"
        if not s.startswith("anger")
        else f"../face01/{s}/voice.wav"
    )
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-i",
            p,
            "-af",
            "apad",
            "-t",
            "4.68",
            "-ar",
            "16000",
            "-ac",
            "1",
            s + ".wav",
        ],
        check=True,
    )
v = mp.tasks.vision
seg = v.ImageSegmenter.create_from_options(
    v.ImageSegmenterOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path="person.tflite")
    )
)
for k in ["K06", "K04"]:
    a = cv2.resize(
        cv2.imread("../../apps/api/app/assets/call-" + k + ".png"), (560, 700)
    )
    mask = (
        seg.segment(
            mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(a, cv2.COLOR_BGR2RGB),
            )
        )
        .confidence_masks[0]
        .numpy_view()
        .copy()
        .squeeze()
    )
    print(mask[230, 280], mask[2, 2])
    if mask[230, 280] < 0.5:
        mask = 1 - mask
    m = cv2.GaussianBlur(np.clip(mask * 3 - 1, 0, 1), (9, 9), 2)
    bg = cv2.inpaint(
        a,
        cv2.dilate((m > 0.05).astype("uint8"), np.ones((5, 5), np.uint8)),
        5,
        cv2.INPAINT_TELEA,
    )
    y, x = np.indices(m.shape, dtype="float32")
    h = np.clip((440 - y) / 110, 0, 1)
    z = np.sqrt(np.clip(1 - ((x - 280) / 160) ** 2 - ((y - 225) / 212) ** 2, 0, 1)) * 98
    out = cv2.VideoWriter(k + ".mp4", cv2.VideoWriter_fourcc(*"mp4v"), 25, (560, 700))
    for i in range(117):
        t = i / 25
        roll = 0.017 * np.sin(t * 2.1) * h
        yaw = 0.035 * np.sin(t * 1.53)
        pitch = 0.045 * (
            np.exp(-(((t - 1.7) / 0.26) ** 2))
            + 0.6 * np.exp(-(((t - 3.6) / 0.31) ** 2))
        )
        u = x + roll * (y - 370) - yaw * z - 2 * np.sin(t * 1.7)
        w = y - roll * (x - 280) - pitch * (z + 44 * h) + 1.6 * np.sin(t * 1.6)

        def sample(b):
            return cv2.remap(
                b, u.astype("f"), w.astype("f"), 1, borderMode=cv2.BORDER_REPLICATE
            )

        alpha = sample(m)[:, :, None]
        b = (sample(a) * alpha + bg * (1 - alpha)).astype("uint8")
        out.write(b)
    out.release()
    cap = cv2.VideoCapture(k + ".mp4")
    cv2.imwrite(k + ".png", cap.read()[1])
