"""CPU-only per-take validation. Discard missing frames, never extrapolate absent joints."""

import hashlib
import json
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision
from scipy.ndimage import gaussian_filter1d

root = Path("artifacts/gv07")
cases = json.loads(Path("scripts/gv07/cases.json").read_bytes())


def measure(path, expected):
    key = path.with_suffix(".json")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if key.exists() and json.loads(key.read_bytes()).get("sha") == sha:
        return json.loads(key.read_bytes())
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(5)
    opts = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path="artifacts/gv06/pose.task"),
        running_mode=vision.RunningMode.VIDEO,
    )
    data = []
    with vision.PoseLandmarker.create_from_options(opts) as model:
        while True:
            ok, img = cap.read()
            if not ok:
                break
            x = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB),
            )
            obs = model.detect_for_video(x, round(1000 * len(data) / fps))
            data.append(
                [(v.x, v.y, v.visibility) for v in obs.pose_landmarks[0]]
                if obs.pose_landmarks
                else np.full((33, 3), np.nan)
            )
    cap.release()
    assert len(data) == expected, path
    marks = np.asarray(data)
    if not np.isfinite(marks).all():
        raise ValueError(str(path))
    np.save(path.with_suffix(".npy"), marks)
    p = gaussian_filter1d(marks[:, :, :2] * [576, 1024], 1.3, axis=0)
    span = np.median(np.linalg.norm(p[:, 11] - p[:, 12], axis=1))
    wrist = p[:, [15, 16]] - p[:, [11, 12]]
    v = np.linalg.norm(np.diff(wrist, axis=0), axis=2) * fps / span
    disp = np.linalg.norm(wrist - wrist[:1], axis=2) / span
    foot = np.linalg.norm(p[:, [27, 28]] - p[:1, [27, 28]], axis=2)
    info = {
        "sha": sha,
        "frames": expected,
        "fps": fps,
        "visibility": np.percentile(marks[:, 15:17, 2], 5),
        "wrist95": np.percentile(disp, 95),
        "speed95": np.percentile(v, 95),
        "foot95": np.percentile(foot, 95),
        "end": float(disp[-1].max()),
        "peak": float(disp.max(axis=1).argmax() / (expected - 1)),
    }
    key.write_text(json.dumps(info, allow_nan=False))
    return info


def sheet(paths, name, frames=5, w=120):
    rows = []
    for path in paths:
        cap = cv2.VideoCapture(str(path))
        n = int(cap.get(7))
        wanted = set(np.linspace(0, n - 1, frames + 2).round().astype(int)[1:-1])
        pics = []
        for i in range(n):
            _ok, v = cap.read()
            if i in wanted:
                pics.append(
                    cv2.resize(v, (w, round(w * 16 / 9)), interpolation=cv2.INTER_AREA)
                )
        cap.release()
        row = cv2.hconcat(pics)
        cv2.putText(
            row,
            path.parent.name if path.stem == "matched" else path.stem,
            (2, 16),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.47,
            (15, 15, 15),
            1,
            cv2.LINE_AA,
        )
        rows.append(row)
    cv2.imwrite(str(root / (name + ".jpg")), cv2.vconcat(rows))


if __name__ == "__main__":
    paths = [
        root / k / "matched.mp4"
        for k in cases
        if (root / k / "verified-c.json").exists()
    ]
    paths.extend(
        sorted(
            p
            for p in (root / "bank").glob("*.mp4")
            if p.with_name(p.stem + "-contact.jpg").exists()
        )
    )
    for path in paths:
        try:
            stats = measure(path, 113 if path.stem == "matched" else 65)
            print(
                path.stem if path.stem != "matched" else path.parent.name,
                *[
                    round(stats[k], 2)
                    for k in ["visibility", "wrist95", "speed95", "foot95", "end"]
                ],
                flush=True,
            )
        except ValueError as exc:
            print("missing", exc)
    for i in range(0, len(paths), 5):
        sheet(paths[i : i + 5], f"takes{i // 5}")
