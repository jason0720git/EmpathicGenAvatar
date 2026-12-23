"""Evaluate only rendered candidates. No character footage as a label."""

from pathlib import Path
import cv2, json, wave
import numpy as np
import mediapipe as mp

p = Path("artifacts/face06c")
web = Path("apps/web/public/face05/media/c")
v = mp.tasks.vision
model = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
)
d = {}
for s in ["joy1", "sad1"]:
    with wave.open(str(p / (s + ".wav"))) as w:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(w.readframes(w.getnframes()), np.int16)
                .astype(float)
                .reshape(117, 640)
                ** 2,
                axis=1,
            )
        )
    for name in ["ditto", "stock", "fixed", "longcat"]:
        f = web / f"{s}-{name}.mp4"
        if not f.exists():
            continue
        cap = cv2.VideoCapture(str(f))
        assert cap.get(7) == 117 and cap.get(5) == 25
        g = []
        nose = []
        blink = []
        shots = []
        for i in range(117):
            ok, a = cap.read()
            assert ok
            faces = model.detect(
                mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(a, cv2.COLOR_BGR2RGB),
                )
            ).face_landmarks
            if not faces:
                raise ValueError((name, i))
            b = np.array([(pt.x * 560, pt.y * 700) for pt in faces[0]])
            g.append(np.linalg.norm(b[14] - b[13]))
            nose.append(b[1])
            blink.append(
                np.linalg.norm(b[159] - b[145]) / np.linalg.norm(b[33] - b[133])
            )
            if i in (5, 22, 41, 65, 91, 113):
                shots.append(cv2.resize(a, (192, 240)))
        cv2.imwrite(str(p / (f.stem + ".jpg")), np.hstack(shots))
        g = np.array(g)
        corr = [np.corrcoef(rms[5:-5], g[5 + i : 112 + i])[0, 1] for i in range(-4, 5)]
        values = [
            corr[4],
            corr[6],
            np.argmax(corr) - 4,
            np.percentile(np.linalg.norm(np.diff(nose, axis=0), axis=1), 95),
            np.min(blink) / np.median(blink),
            np.median(g[-12:]),
        ]
        d[f.stem] = np.round(values, 3).tolist()
        print(f.stem, d[f.stem], flush=True)
(p / "stats.json").write_text(json.dumps(d, indent=2))
