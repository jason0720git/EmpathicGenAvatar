"""Inspect existing face05 JPEGs only. No model, rendering, or new cycle."""

import json
from pathlib import Path

import cv2
import numpy as np
from jobs import base, dest, guard, sha

# x, y, width, height on the original 1122 x 1402 frame. Never reuse on other identities.
REGIONS = {
    "리본 매듭": (535, 78, 65, 47),
    "리본 왼쪽": (395, 71, 86, 71),
    "앞머리": (513, 254, 100, 88),
    "코": (545, 494, 95, 63),
    "귀걸이": (404, 515, 48, 70),
    "가슴 앞 머리카락": (334, 875, 105, 124),
    "오른쪽 어깨": (876, 807, 117, 85),
    "옷깃": (528, 766, 112, 62),
    "창틀": (72, 204, 60, 69),
}
WEB = base / "apps/web/public/face05/media"
RADIUS = 40


def measure(variant):
    path = dest / f"K06-sad1-{variant}"
    meta = json.loads((path / "ok.json").read_bytes())
    if (
        meta["id"] != path.name
        or meta["portrait"] != sha(base / "apps/api/app/assets/call-K06.png")
        or meta["sha"] != sha(base / "artifacts/face04/sad1.wav")
    ):
        raise ValueError("Unexpected face05 input")

    def gray(i):
        im = cv2.imread(str(path / f"{i}.jpg"), cv2.IMREAD_GRAYSCALE)
        if im is None or im.shape != (1402, 1122):
            raise ValueError(f"Missing or resized {path.name}/{i}.jpg")
        return im

    ref = gray(0)
    result = {name: [] for name in REGIONS}
    for i in range(25, 142):
        frame = gray(i)
        for name, (x, y, w, h) in REGIONS.items():
            template = ref[y : y + h, x : x + w]
            r = RADIUS
            window = frame[y - r : y + h + r, x - r : x + w + r]
            scores = cv2.matchTemplate(window, template, cv2.TM_CCOEFF_NORMED)
            _, score, _, (u, v) = cv2.minMaxLoc(scores)
            if score < 0.85 or max(abs(u - r), abs(v - r)) == r:
                raise ValueError(f"Unreliable match {name} at {i}")
            result[name].append([u - r, v - r, round(score, 4)])
    return result


def main():
    guard()
    data = [measure(v) for v in ("base", "ramp")]
    rows = []
    for name, box in REGIONS.items():
        values = []
        for series in data:
            x, y, score = np.asarray(series[name]).T
            values.append(
                [round(float(np.percentile(np.hypot(x, y), 95)), 2), float(score.min())]
            )
        rows.append(
            dict(name=name, box=box, stats=values, tracks=[s[name] for s in data])
        )
        print(name, values)
    if not (WEB / "K06-sad1.mp4").is_file():
        raise FileNotFoundError("Generate the existing face05 pairs first")
    html = Path(__file__).with_name("k06.html").read_text(encoding="utf-8")
    (WEB / "k06.html").write_text(
        html.replace("/*MEASUREMENTS*/[]", json.dumps(rows)), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
