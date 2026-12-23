from pathlib import Path
import cv2, mediapipe as mp, numpy as np, wave, json

p = Path("artifacts/face06b")
v = mp.tasks.vision
model = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
)
d = {}
for f in sorted(p.glob("*.out.mp4")):
    if f.name.startswith("G"):
        continue
    k, s, m = f.name.split(".")[0].split("-")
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
    cap = cv2.VideoCapture(str(f))
    assert cap.get(7) == 117
    gap = []
    xy = []
    patch = []
    for i in range(117):
        a = cap.read()[1]
        face = model.detect(
            mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(a, cv2.COLOR_BGR2RGB),
            )
        ).face_landmarks[0]
        gap.append(abs(face[14].y - face[13].y) * 700)
        xy.append([face[1].x * 560, face[1].y * 700])
        g = cv2.cvtColor(a, 6)
        if i == 0:
            ref = g
        z = []
        for x, y in [(264, 36), (37, 112), (114, 84)]:
            _, score, _, pos = cv2.minMaxLoc(
                cv2.matchTemplate(
                    g[y - 20 : y + 60, x - 20 : x + 60],
                    ref[y : y + 40, x : x + 40],
                    cv2.TM_CCOEFF_NORMED,
                )
            )
            z.append(np.linalg.norm(np.array(pos) - 20))
        patch.append(z)
    arr = np.array(xy)
    corr = [
        np.corrcoef(np.roll(gap, lag)[6:-6], rms[6:-6])[0, 1] for lag in range(-5, 6)
    ]
    values = [
        np.corrcoef(rms, gap)[0, 1],
        np.argmax(corr) - 5,
        np.percentile(np.linalg.norm(arr - arr[0], axis=1), 95),
        np.max(np.linalg.norm(np.diff(arr, axis=0), axis=1)),
        *np.percentile(patch, 95, axis=0),
    ]
    values.append(np.corrcoef(rms[:-2], gap[2:])[0, 1])
    d[f.name] = np.round(values, 3).tolist()
    print(f.name, d[f.name], flush=True)
assert len(d) == 18
(p / "stats.json").write_text(json.dumps(d, indent=2))
