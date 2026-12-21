"""Sensitivity test. Remove both clips used for rendering. Compare non-overlapping starts."""

import json

import numpy as np
from capture import root
from events import features


def timing():
    windows = []
    for p in sorted(root.glob("???.npz")):
        if p.stem in {"009", "019"}:
            continue
        with np.load(p) as data:
            q, t = data["q"], data["times"]
        active = np.zeros(len(q), bool)
        for a, b in t:
            active[max(0, round(a * 30)) : round(b * 30)] = True
        last = -999
        for i in range(48, len(q) - 60):
            if not active[i] or active[i - 24 : i].any() or i - last < 108:
                continue
            windows.append([features(q[i + j : i + j + 36]) for j in (-48, -12, 24)])
            last = i
    summary = []
    for v in np.transpose(np.asarray(windows), (1, 0, 2)):
        summary.append(
            [
                len(v),
                int(v[:, 2].sum()),
                int(v[:, 3].sum()),
                round(float(np.median(v[:, 0])), 2),
            ]
        )
    print(summary)
    (root / "timing.json").write_text(json.dumps(summary))


if __name__ == "__main__":
    timing()
