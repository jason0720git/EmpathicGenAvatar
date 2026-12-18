"""Register the Ditto portrait against the eyes in the generated full-body takes.

Use the avatar perception environment, e.g.
$env:PYTHONPATH="workers/avatar"
.venv-perception/Scripts/python.exe scripts/track_sera_body.py
Only alignment metadata is written. Master and shipped takes are inputs.
"""

import json
from pathlib import Path

import cv2
import numpy as np

from app.cog_landmarks import detect_mesh, detector

ROOT = Path(__file__).resolve().parents[1]
BODY = ROOT / "apps/web/public/sera-body"


def eyes(tracker, image, portrait=False):
    h, w = image.shape[:2]
    x, y = (0, 0) if portrait else (int(w * 0.26), 0)
    face = image if portrait else image[: int(h * 0.24), x : w - x]
    points, _ = detect_mesh(tracker, face[:, :, ::-1])
    left, right = points[[33, 263]] + (x, y)
    cx, cy = (left + right) / 2
    dx, dy = right - left
    return np.array([cx / w, cy / h, np.hypot(dx, dy) / w, np.arctan2(dy, dx)])


def motion(tracker, path, reference):
    source = cv2.VideoCapture(str(path))
    fps = float(source.get(cv2.CAP_PROP_FPS))
    track = []
    while True:
        ok, image = source.read()
        if not ok:
            break
        track.append(eyes(tracker, image))
    source.release()
    if len(track) < fps or fps <= 0:
        raise ValueError(f"Invalid take {path.name}")
    raw = np.array(track)
    if np.any(np.abs(raw - reference) > [0.10, 0.05, 0.04, 0.4]):
        raise ValueError(f"Unexpected tracking excursion in {path.name}")
    # Face detector jitter in the lower-resolution body frames should never
    # become a new source of head gestures. Keep the registered width fixed.
    padded = np.pad(raw, ((3, 3), (0, 0)), mode="edge")
    weights = np.array([1, 2, 3, 4, 3, 2, 1]) / 16
    smooth = sum(w * padded[i : i + len(track)] for i, w in enumerate(weights))
    smooth[:, 2] = reference[2]
    print(path.name, len(track), fps, "range", np.ptp(smooth, axis=0).round(4))
    return {"fps": fps, "anchors": smooth.round(6).tolist()}


def main():
    with detector() as tracker:
        portrait = cv2.imread(
            str(ROOT / "apps/api/app/assets/default-sera-counselor.png")
        )
        full = cv2.imread(str(BODY / "sera.png"))
        source = eyes(tracker, portrait, True)
        reference = eyes(tracker, full)
        clips = {
            p.stem: motion(tracker, p, reference) for p in sorted(BODY.glob("*.mp4"))
        }
        data = dict(
            portrait=source.round(6).tolist(),
            master=reference.round(6).tolist(),
            clips=clips,
        )
        print("registration", data["portrait"], data["master"])
        (BODY / "anchors.json").write_text(
            json.dumps(data, separators=(",", ":")) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    main()
