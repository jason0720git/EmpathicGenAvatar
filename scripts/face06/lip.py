import cv2, numpy as np, mediapipe as mp, wave, json
from pathlib import Path

p = Path("artifacts/face06")
v = mp.tasks.vision
model = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
)
d = {}
for f in sorted(p.glob("K??-*-??.mp4")):
    cap = cv2.VideoCapture(str(f))
    with wave.open(str(p / (f.stem.split("-")[1] + ".wav"))) as w:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(w.readframes(w.getnframes()), np.int16)
                .astype(float)
                .reshape(117, 640)
                ** 2,
                axis=1,
            )
        )
    gaps = []
    for i in range(117):
        a = cap.read()[1]
        face = model.detect(
            mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(a, cv2.COLOR_BGR2RGB),
            )
        ).face_landmarks[0]
        gaps.append(abs(face[14].y - face[13].y) * 700)
    d[f.stem] = [
        round(float(x), 3)
        for x in [
            np.percentile(gaps, 95),
            np.corrcoef(gaps, rms)[0, 1],
            np.mean(np.array(gaps) < 2),
        ]
    ]
    print(f.stem, d[f.stem], flush=True)
(p / "lip.json").write_text(json.dumps(d))
