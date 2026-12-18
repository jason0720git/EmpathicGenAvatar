"""Compare local joint rotations and write a synchronized approximate skeleton preview."""

import json
import wave
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R
from scipy.spatial.transform import Slerp

root = Path("artifacts/gv04")
models = {"camn": 15, "emage": 30, "lsm": 25}
arms = [16, 17, 18, 19, 20, 21]


def sample(a, fps, count):
    t = np.arange(len(a)) / fps
    assert t[-1] >= (count - 1) / 15 - 1e-6
    return np.stack(
        [
            Slerp(t, R.from_rotvec(b))(
                np.minimum(t[-1], np.arange(count) / 15)
            ).as_matrix()
            for b in a.reshape(len(a), 22, 3).transpose(1, 0, 2)
        ],
        1,
    )


def speed(r):
    d = r[:-1, arms].transpose(0, 1, 3, 2) @ r[1:, arms]
    return (
        np.rad2deg(R.from_matrix(d.reshape(-1, 3, 3)).as_rotvec()).reshape(-1, 6, 3)
        * 15
    )


def skeleton(r):
    # Approximate rest offsets in cm, SMPL-X joint order. No estimated translation.
    pts = [np.zeros((len(r), 3))]
    mats = [r[0, 0].T @ r[:, 0]]
    for j, (parent, offset) in enumerate(
        [
            (0, (9, -7, 0)),
            (0, (-9, -7, 0)),
            (0, (0, 11, 0)),
            (1, (0, -42, 0)),
            (2, (0, -42, 0)),
            (3, (0, 12, 0)),
            (4, (0, -42, 0)),
            (5, (0, -42, 0)),
            (6, (0, 12, 0)),
            (7, (0, -4, 12)),
            (8, (0, -4, 12)),
            (9, (0, 17, 0)),
            (9, (8, 10, 0)),
            (9, (-8, 10, 0)),
            (12, (0, 12, 0)),
            (13, (11, 0, 0)),
            (14, (-11, 0, 0)),
            (16, (28, 0, 0)),
            (17, (-28, 0, 0)),
            (18, (25, 0, 0)),
            (19, (-25, 0, 0)),
        ],
        1,
    ):
        pts.append(pts[parent] + mats[parent] @ offset)
        mats.append(mats[parent] @ r[:, j])
    return np.stack(pts, 1).round(2).tolist()


if __name__ == "__main__":
    data = {}
    rows = []
    for k, n in {"exact": 70, "conversation": 96, "silent": 70, "prefix": 15}.items():
        data[k] = {}
        if k in ("exact", "conversation"):
            with wave.open(str(root / (k + ".wav")), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes(
                    Path("../tmp/sera-gesture-probe", k + ".raw").read_bytes()
                )
        for name, fps in models.items():
            a = [np.load(root / f"{name}-{k}-{i}.npy") for i in range(5)]
            assert all(np.isfinite(x).all() and x.shape == a[0].shape for x in a)
            r = sample(a[0], fps, n)
            v = speed(r)
            med = lambda x: round(float(x), 2)
            row = [
                k,
                name,
                len(a[0]),
                med(np.median(json.loads((root / f"{name}.json").read_text())[k])),
                med(np.mean(np.linalg.norm(v, axis=2))),
                med(np.percentile(np.linalg.norm(np.diff(v, axis=0), axis=2), 95)),
                med(np.max(np.abs(np.array(a) - a[0]))),
                med(a[0][:, [12, 13, 14, 15, 16, 17]].std(axis=0).max()),
            ]
            print(*row)
            rows.append(row)
            data[k][name] = skeleton(r)
    (root / "metrics.json").write_text(json.dumps(rows))
    (root / "index.html").write_text(
        Path(__file__)
        .with_name("preview.html")
        .read_text(encoding="utf8")
        .replace("/*POSES*/", json.dumps(data)),
        encoding="utf8",
    )
