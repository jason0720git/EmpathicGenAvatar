"""Measure captured RGB images, not driving parameters."""

import json

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision
from probe import channels, limits, root


def detector():
    return vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_path="models/perception/face_landmarker.task"
            ),
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
    )


def features(model, im):
    result = model.detect(
        mp.Image(
            image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
        )
    )
    if not result.face_landmarks:
        raise ValueError("no face")
    f = {c.category_name: c.score for c in result.face_blendshapes[0]}
    p = np.array([[q.x, q.y] for q in result.face_landmarks[0]]) * im.shape[1::-1]

    def eye(a, b, i):
        axis = p[b] - p[a]
        center = (p[a] + p[b]) / 2
        return (p[i] - center) @ np.array([axis, [axis[1], -axis[0]]]).T / (axis @ axis)

    x, y = (eye(33, 133, 468) + eye(362, 263, 473)) / 2
    M = result.facial_transformation_matrixes[0]
    yaw, pitch, roll = np.rad2deg(
        [
            np.arcsin(np.clip(-M[2, 0], -1, 1)),
            np.arctan2(M[2, 1], M[2, 2]),
            np.arctan2(M[1, 0], M[0, 0]),
        ]
    )

    def avg(k):
        return (f[k + "Left"] + f[k + "Right"]) / 2

    return np.array(
        [
            f["browInnerUp"],
            f["browOuterUpLeft"],
            f["browOuterUpRight"],
            avg("browDown"),
            -np.linalg.norm(p[107] - p[336]) / np.linalg.norm(p[33] - p[263]),
            avg("eyeWide"),
            avg("eyeSquint"),
            avg("cheekSquint"),
            avg("mouthSmile"),
            avg("mouthFrown"),
            avg("mouthDimple"),
            avg("eyeBlink"),
            x,
            y,
            yaw,
            pitch,
            roll,
            f["jawOpen"],
        ]
    )


def inspect():
    data = {}
    with detector() as model:
        for k in json.loads((root / "targets.json").read_bytes()):
            data[k] = features(model, cv2.imread(str(root / "probe" / (k + ".jpg"))))
    rows = []
    for j, k in enumerate(channels):
        row = {"key": k}
        for mode in ["classic", "cog"]:
            z = data[mode + "-zero"]
            levels = [-8, -4, 4, 8] if k in limits else [4, 8]
            diff = np.stack([data[f"{mode}-{k}_{i}"] - z for i in levels])
            row[mode] = diff[:, j].round(4).tolist()
            if mode == "cog":
                other = np.abs(diff[-1, :12])
                other[j : j + 1] = 0
                row["other"] = [channels[other.argmax()], round(float(other.max()), 4)]
                row["jaw"] = round(float(diff[-1, -1]), 4)
        print(k, row["classic"], row["cog"], row["other"])
        rows.append(row)
    (root / "summary.json").write_text(json.dumps(rows))
    (root / "features.json").write_text(
        json.dumps({k: v.tolist() for k, v in data.items()})
    )


if __name__ == "__main__":
    inspect()
