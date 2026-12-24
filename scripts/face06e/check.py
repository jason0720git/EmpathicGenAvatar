import cv2, numpy as np, mediapipe as mp, sys, json
from sync import pcm, measure, Path

p = Path("artifacts/face06e")
v = mp.tasks.vision
model = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_face_blendshapes=True,
    )
)


def stats(a):
    r = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=a.copy()))
    b = np.array([(pt.x * 320, pt.y * 400) for pt in r.face_landmarks[0]])
    val = {z.category_name: z.score for z in r.face_blendshapes[0]}
    eye = b[263] - b[33]
    unit = eye / np.linalg.norm(eye)
    y = np.array([-unit[1], unit[0]])
    return [
        np.linalg.norm(b[13] - b[14]),
        (val["mouthSmileLeft"] + val["mouthSmileRight"]) / 2,
        (b[1] - b[[33, 263]].mean(0)) @ y,
        (b[[468, 473]].mean(0) - b[[33, 133, 362, 263]].mean(0)) @ unit,
        val["browInnerUp"],
        val["eyeBlinkLeft"],
        b[1, 0],
        b[1, 1],
        np.linalg.norm(eye),
    ]


def movie(f):
    cap = cv2.VideoCapture(str(f))
    while True:
        ok, b = cap.read()
        if not ok:
            break
        yield b[:, :, ::-1]
    cap.release()


for arg in sys.argv[1:]:
    src = Path(arg)
    f = p / (src.stem + ".csv")
    a = movie(src) if src.suffix == ".mp4" else np.load(src, mmap_mode="r")
    shots = []
    rows = []
    for i, b in enumerate(a):
        rows.append(stats(b))
        if i in (1, 15, 39, 58, 79, 103, 116):
            shots.append(b[:210, 60:260, ::-1])
    cv2.imwrite(str(f.with_suffix(".jpg")), np.hstack(shots))
    x = np.array(rows)
    np.savetxt(f, x)
    print(
        src.stem,
        len(x),
        "gap median/95/max",
        np.percentile(x[:, 0], [50, 95, 100]).round(2),
        "smile blink travel",
        np.round([x[:, 1].mean(), x[:, 5].max(), np.ptp(x[:, 6]), np.ptp(x[:, 7])], 2),
    )
    if src.suffix == ".npy":
        s = src.stem.split("-")[0]
        t = np.array(json.loads(src.with_suffix(".json").read_text())["times"])
        print(
            "timing",
            np.round([t[0], max(t - np.arange(len(t)) / 25), t[-1]], 3),
            "sync",
            np.round(measure(pcm(p / (s + ".wav")), x[:, 0]), 2),
        )
