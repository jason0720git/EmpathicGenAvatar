from pathlib import Path
import sys
import cv2, numpy as np, mediapipe as mp
from scipy.ndimage import gaussian_filter1d as smooth

p = Path("artifacts/face06b")
v = mp.tasks.vision


def opt(path):
    return mp.tasks.BaseOptions(model_asset_path=str(path))


seg = v.ImageSegmenter.create_from_options(
    v.ImageSegmenterOptions(base_options=opt(p.parent / "face06/person.tflite"))
)
face = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(base_options=opt("models/perception/face_landmarker.task"))
)


def rgb(a):
    return mp.Image(
        image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(a, cv2.COLOR_BGR2RGB)
    )


def points(a):
    f = face.detect(rgb(a)).face_landmarks[0]
    return np.array([[o.x * a.shape[1], o.y * a.shape[0]] for o in f])


def track(path, start):
    cap = cv2.VideoCapture(str(path))
    seq = []
    for i in range(start + 142 if start else 117):
        a = cap.read()[1]
        if i < start:
            continue
        q = points(a)
        l, r = q[33], q[263]
        width = np.linalg.norm(r - l)
        seq.append([*(((r + l) / 2)), np.arctan2(*(r - l)[::-1]), width])
    s = np.array(seq)
    s[:, :2] *= 110 / s[:, 3:].mean()
    return s[np.rint(np.arange(117) * (1.2 if start else 1)).astype(int), :3]


def shape(s):
    s = smooth(s, 2.2, axis=0)
    s -= s[0]
    limits = np.array([9, 6, 0.035])
    return s * np.minimum(1, limits / (np.max(abs(s), axis=0) + 1e-6))


for voice, idx, start, offset in [("sad1", "010", 1045, 18), ("joy1", "035", 0, 161)]:
    q = np.load(p.parent / "gv09" / (idx + ".npz"))["q"][start : start + 141][
        np.rint(np.arange(117) * 1.2).astype(int)
    ]
    shoulders = q[:, 2] - q[:, 8]
    tracks = [
        shape(track(p.parent / "face06" / f"K04-{voice}-d0.mp4", 0)),
        shape(
            np.stack(
                [
                    q[:, 1, 0] * 4,
                    -q[:, 1, 1] * 4,
                    -np.arctan2(shoulders[:, 1], shoulders[:, 0]),
                ],
                1,
            )
        ),
        shape(track(p / "driving/d3.mp4", offset)),
    ]
    for k in (["H05"] if "--h05" in sys.argv else ["K04", "K06", "H03"]):
        if k != "H03" and (p / f"{k}-{voice}-3.input.mp4").exists():
            continue
        a = cv2.resize(
            cv2.imread(
                str(
                    p / "H03.png"
                    if k == "H03"
                    else Path("apps/api/app/assets") / ("call-" + k + ".png")
                )
            ),
            (560, 700),
        )
        pts = points(a)
        cx, cy = pts[1]
        m = seg.segment(rgb(a)).confidence_masks[0].numpy_view().copy().squeeze()
        if m[int(cy), int(cx)] < 0.5:
            m = 1 - m
        m = cv2.GaussianBlur(np.clip(m * 3 - 1, 0, 1), (9, 9), 2)
        bg = cv2.inpaint(
            a,
            cv2.dilate((m > 0.05).astype("uint8"), np.ones((5, 5), np.uint8)),
            5,
            cv2.INPAINT_TELEA,
        )
        y, x = np.indices(m.shape, dtype="f")
        neck = cy + 135
        h = np.clip((neck + 65 - y) / 114, 0, 1)
        h = h * h * (3 - 2 * h)
        foliage = (
            cv2.GaussianBlur(
                ((x < (143 if k == "H05" else 111)) & (y < 315)).astype("f"),
                (15, 15),
                4,
            )
            if k in ("H03", "H05")
            else 0
        )
        for j, s in enumerate(tracks, 1):
            name = p / f"{k}-{voice}-{j}.input.mp4"
            out = cv2.VideoWriter(
                str(name), cv2.VideoWriter_fourcc(*"mp4v"), 25, (560, 700)
            )
            for i, (dx, dy, angle) in enumerate(s):
                t = i / 25
                ax, ay, _ = s[max(i - 4, 0)]
                u = x - (dx * h + 0.48 * ax * (1 - h)) + angle * (y - cy) * h
                w = (
                    y
                    - (dy * h + (0.38 * ay + 1.6 * np.sin(1.3 * t)) * (1 - h))
                    - angle * (x - cx) * (0.4 + 0.6 * h)
                )
                wind = foliage * (
                    2.7 * np.sin(2.5 * t + y * 0.03) + 0.7 * np.sin(t * 4 + x * 0.1)
                )

                def sample(im, u, w):
                    return cv2.remap(
                        im,
                        u.astype("f"),
                        w.astype("f"),
                        1,
                        borderMode=cv2.BORDER_REPLICATE,
                    )

                alpha = sample(m, u, w)[:, :, None]
                out.write(
                    (
                        sample(a, u, w) * alpha
                        + sample(bg, x + wind, y + wind * 0.4) * (1 - alpha)
                    ).astype("uint8")
                )
            out.release()
            print(name, flush=True)
