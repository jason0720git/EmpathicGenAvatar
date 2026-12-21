"""CPU validation for completed candidates. All lengths are at 24 fps."""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gv07"))
import render as r
from measure import measure

root = Path("artifacts/gv08")
here = Path("scripts/gv08")


def audit(path):
    stats = measure(path, 65)
    v = np.array(
        [
            cv2.resize(f, (108, 192), interpolation=cv2.INTER_AREA)
            for f in r.read_frames(path)
        ]
    )
    gray = v.mean(3)
    # Fixed background, lower blouse, and motion over the forearm region.
    bg = gray[:, 40:150, :12].mean((1, 2))
    white = np.percentile(gray[:, 44:71, 40:68], 80, axis=(1, 2))
    diff = np.abs(np.diff(gray[:, 46:112, 15:93], axis=0)).mean((1, 2))
    stats.update(
        bg=float(np.ptp(bg)),
        blouse=float(np.ptp(white)),
        jump=float(diff.max()),
        peak_frame=int(diff.argmax() + 1),
    )
    return stats


if __name__ == "__main__":
    data = {}
    for p in sorted((root / "bank").glob("*.mp4")):
        if not p.with_name(p.stem + "-contact.jpg").is_file():
            continue
        stats = audit(p)
        data[p.stem] = stats
        print(
            p.stem,
            *[
                round(stats[k], 2)
                for k in (
                    "wrist95",
                    "speed95",
                    "foot95",
                    "end",
                    "bg",
                    "blouse",
                    "jump",
                    "peak_frame",
                )
            ],
            flush=True,
        )
    (root / "audit.json").write_text(json.dumps(data, indent=2))
