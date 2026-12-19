"""GV07 offline mouth diagnostic. Lag is visual time minus audio time."""

import json
import wave
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision

root = Path("artifacts/gv07")
cases = json.loads(Path("scripts/gv07/cases.json").read_bytes())


def stats(k):
    path = root / k
    opts = vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(root / "face.task")),
        running_mode=vision.RunningMode.VIDEO,
    )
    mouth = []
    samples = []
    with vision.FaceLandmarker.create_from_options(opts) as detector:
        for t in range(0, 6680, 40):
            im = cv2.resize(cv2.imread(str(path / f"{t}.jpg")), (384, 480))
            obs = detector.detect_for_video(
                mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(im, cv2.COLOR_BGR2RGB),
                ),
                t,
            )
            assert len(obs.face_landmarks) == 1
            p = np.array([[v.x * 384, v.y * 480] for v in obs.face_landmarks[0]])
            eye = np.linalg.norm(p[33] - p[263])
            mouth.append(
                [
                    np.linalg.norm(p[13] - p[14]) / eye,
                    np.linalg.norm(p[61] - p[291]) / eye,
                ]
            )
            samples.append(im)
    with wave.open(str(path / "voice.wav")) as f:
        x = np.frombuffer(f.readframes(74400), "<i2").astype(float)
    energy = np.log1p(
        np.sqrt(np.mean(np.pad(x, (16000, 16480)).reshape(167, 640) ** 2, axis=1))
    )
    m = np.asarray(mouth)[:, 0]

    def corr(lag):
        idx = np.arange(24, 144)
        return np.corrcoef(energy[idx], m[idx + lag])[0, 1]

    best = max(range(-6, 7), key=corr)
    np.save(path / "mouth.npy", mouth)
    ids = [
        np.argmax(energy[25:65]) + 25,
        np.argmax(m[25:74]) + 25,
        np.argmin(m[60:90]) + 60,
        np.argmax(m[81:138]) + 81,
    ]
    cv2.imwrite(
        str(path / "face.jpg"),
        cv2.hconcat([cv2.resize(samples[i], (144, 180)) for i in ids]),
    )
    return {
        "peak_lag_ms": best * 40,
        "zero": corr(0),
        "best": corr(best),
        "range95": np.percentile(m, 95) - np.percentile(m, 5),
        "jaw_end": m[-5:].mean(),
        "ids": [int(i) for i in ids],
    }


results = {k: stats(k) for k in cases}
(root / "mouth.json").write_text(json.dumps(results, allow_nan=False))
cv2.imwrite(
    str(root / "faces.jpg"),
    cv2.vconcat([cv2.imread(str(root / k / "face.jpg")) for k in cases]),
)
