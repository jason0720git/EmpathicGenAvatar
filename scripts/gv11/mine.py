"""Rank GENEA intervals by rest poses, support, reach and gesture direction."""

import json
from pathlib import Path

import numpy as np

root = Path("artifacts/gv11")
here = Path("scripts/gv11")
cases = json.loads((here / "cases.json").read_bytes())


def mine():
    output = []
    for p in sorted(Path("artifacts/gv09").glob("???.npz")):
        if p.stem in {"009", "019"}:
            continue
        with np.load(p) as d:
            frames = d["q"]
            voiced = np.zeros(len(frames))
            for a, b in d["times"]:
                voiced[round(a * 30) : round(b * 30)] = 1
        for i in range(0, len(frames) - 142, 5):
            q = frames[i : i + 141]
            if voiced[i : i + 141].mean() < 0.25:
                continue
            feet = q[:, [7, 13]]
            slide = np.linalg.norm(feet - feet[:1], axis=2).max()
            if slide > 4:
                continue
            wr = q[:, [4, 10], :2] - q[:, [2, 8], :2]
            lift = wr[:, :, 1] - wr[:1, :, 1]
            spread = (wr[:, :, 0] - wr[:1, :, 0]) * [1, -1]
            extent = np.linalg.norm(wr - wr[:1], axis=2)
            peak = extent.max()
            if not 8 < peak < 68 or extent.argmax() // 2 not in range(22, 117):
                continue
            if wr[0, :, 1].max() > -29 or lift.min() < -15:
                continue
            hip = q[:, 0, 0] - q[0, 0, 0]
            if np.abs(hip).max() > 10:
                continue
            endpoint = np.linalg.norm(
                q[-1, [4, 10], :2] - q[0, [4, 10], :2], axis=1
            ).max()
            score = (
                endpoint
                + 0.2 * np.abs(wr[0, :, 1] + 46).sum()
                + abs(hip[-1])
                + slide
                + 0.04 * abs(extent.argmax() // 2 - 66)
            )
            output.append(
                [
                    p.stem,
                    i,
                    *[
                        round(float(x), 2)
                        for x in (
                            score,
                            peak,
                            *lift.max(0),
                            *spread.max(0),
                            *spread.min(0),
                            np.ptp(hip),
                            endpoint,
                        )
                    ],
                ]
            )
    return sorted(output, key=lambda x: x[2])


if __name__ == "__main__":
    rows = mine()
    (root / "windows.json").write_text(json.dumps(rows))
    print(len(rows))
    for key in sorted({x[0] for x in rows}):
        print(next(x for x in rows if x[0] == key))
