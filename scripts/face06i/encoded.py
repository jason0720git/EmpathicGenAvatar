import cv2, json, numpy as np
from pathlib import Path
import mediapipe as mp

v = mp.tasks.vision
opt = v.FaceLandmarkerOptions(
    base_options=mp.tasks.BaseOptions(
        model_asset_path="models/perception/face_landmarker.task"
    )
)
records = json.loads(Path("artifacts/face06h/anchors.json").read_bytes())
peaks = [
    j * 117 + round(25 * t)
    for j in range(1, 30, 2)
    for ch, t, prob in records[j]
    if prob >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
]
with v.FaceLandmarker.create_from_options(opt) as det:
    for version in ["base", "final"]:
        cap = cv2.VideoCapture("apps/web/public/face05/media/i/" + version + ".mp4")
        values = []
        for k in peaks:
            cap.set(1, k - 3)
            ds = []
            for _ in range(7):
                ok, img = cap.read()
                assert ok
                rgb = cv2.cvtColor(img[50:], cv2.COLOR_BGR2RGB)
                pts = det.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                ).face_landmarks[0]
                ds.append(
                    np.hypot(
                        320 * (pts[13].x - pts[14].x), 400 * (pts[13].y - pts[14].y)
                    )
                )
            values.append([min(ds[:3]), max(ds[3:])])
        a, b = np.array(values).T
        print(
            version,
            len(a),
            sum(a < 1.5),
            sum((a < 1.5) & (b > 2)),
            [k / 25 for k, x in zip(peaks, a) if x >= 1.5],
            flush=True,
        )
        cap.release()
