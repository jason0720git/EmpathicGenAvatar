from pathlib import Path
import cv2, mediapipe as mp, numpy as np, sys

p = Path("artifacts/face06f")
v = mp.tasks.vision
det = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_face_blendshapes=True,
    )
)


def measure(a):
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=a.copy()))
    pts = np.array([[z.x * 320, z.y * 400] for z in r.face_landmarks[0]])
    val = {z.category_name: z.score for z in r.face_blendshapes[0]}

    def pair(k):
        return (val[k + "Left"] + val[k + "Right"]) / 2

    def d(i, j):
        return np.linalg.norm(pts[i] - pts[j])

    u = pts[263] - pts[33]
    ang = np.degrees(np.arctan2(u[1], u[0]))
    x = u / np.linalg.norm(u)
    y = np.array([-x[1], x[0]])
    center = pts[[33, 133, 263, 362]].mean(0)
    iris = pts[[468, 473]].mean(0) - center
    return [
        d(13, 14),
        pair("mouthSmile"),
        pts[1, 0],
        pts[1, 1],
        ang,
        (d(159, 145) / d(33, 133) + d(386, 374) / d(362, 263)) / 2,
        pair("eyeWide"),
        pair("eyeBlink"),
        iris @ x,
        iris @ y,
        d(61, 291),
        d(78, 308),
        val["browInnerUp"],
        (pts[1] - center) @ y,
    ]


def frames(f):
    if f.suffix == ".npy":
        yield from np.load(f, mmap_mode="r")
    else:
        c = cv2.VideoCapture(str(f))
        while True:
            ok, b = c.read()
            if not ok:
                break
            yield b[:, :, ::-1]
        c.release()


def summary(x):
    return np.round(
        [
            np.ptp(x[:, 3]),
            np.ptp(x[:, 4]),
            np.percentile(abs(np.diff(x[:, 3])), 95),
            np.percentile(x[:, 5], 50),
            np.percentile(x[:, 5], 99),
            np.max(x[:, 6]),
            np.mean(x[:, 1]),
            np.max(x[:, 0]),
            sum(x[:, 7] > 0.45),
        ],
        3,
    )


def process(f):
    name = f.stem
    dst = p / (name + ".csv")
    if not dst.exists() or dst.stat().st_mtime < f.stat().st_mtime:
        x = np.array([measure(a) for a in frames(f)])
        assert len(x) in (117, 1170)
        np.savetxt(dst, x)
    x = np.loadtxt(dst)
    print(name, summary(x), flush=True)
    ids = [
        np.argmax(x[:, 5]),
        np.argmax(x[:, 6]),
        np.argmin(x[:, 3]),
        np.argmax(x[:, 3]),
        np.argmin(x[:, 4]),
        np.argmax(x[:, 4]),
    ]
    shots = {i: a[5:195, 65:255, ::-1] for i, a in enumerate(frames(f)) if i in ids}
    cv2.imwrite(str(p / (name + ".jpg")), np.hstack([shots[i] for i in ids]))


if __name__ == "__main__":
    for a in sys.argv[1:]:
        process(Path(a))
