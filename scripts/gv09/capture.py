"""GENEA 2022 validation. Detect events in cm, never label them as measured forces."""

import zipfile
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

root = Path("artifacts/gv09")
names = ["b_root", "b_head"] + [
    f"b_{side}_{joint}"
    for side in "lr"
    for joint in ("arm", "forearm", "wrist", "upleg", "leg", "foot")
]


def decode(data):
    h, m = data.decode().split("MOTION")
    stack = []
    nodes = {}
    for line in h.splitlines():
        a = line.split()
        if not a:
            continue
        if a[0] in ("ROOT", "JOINT", "End"):
            parent = stack[-1] if stack else None
            stack.append(a[1])
        elif a[0] == "CHANNELS":
            assert a[1:] == [
                "6",
                "Xposition",
                "Yposition",
                "Zposition",
                "Zrotation",
                "Xrotation",
                "Yrotation",
            ]
            nodes[stack[-1]] = (len(nodes), parent)
        elif a[0] == "}":
            stack.pop()
    _, n, t, values = m.split("\n", 3)
    assert abs(float(t.split()[-1]) - 1 / 30) < 1e-5
    raw = np.fromstring(values, sep=" ").reshape(int(n.split()[-1]), len(nodes), 6)
    cache = {}

    def fk(k):
        if k not in cache:
            i, parent = nodes[k]
            p = raw[:, i, :3]
            r = Rotation.from_euler("ZXY", raw[:, i, 3:], degrees=True)
            if parent:
                x, a = fk(parent)
                p = x + a.apply(p)
                r = a * r
            cache[k] = (p, r)
        return cache[k]

    q = np.stack([fk(k)[0] for k in names], axis=1)
    assert np.isfinite(q).all() and 60 < np.median(q[:, 0, 1] - q[:, 7, 1]) < 115
    return gaussian_filter1d(q, 2, axis=0)


def extract():
    with zipfile.ZipFile(root / "bvh.zip") as b, zipfile.ZipFile(root / "tsv.zip") as t:
        for file in sorted(b.namelist()):
            if not file.endswith(".bvh"):
                continue
            key = Path(file).stem[-3:]
            dest = root / (key + ".npz")
            if dest.exists():
                continue
            q = decode(b.read(file))
            words = t.read(file.replace("bvh", "tsv")).decode("utf-8-sig").splitlines()
            times = np.array(
                [[float(x) for x in w.split("\t")[:2]] for w in words if w.strip()]
            ).reshape(-1, 2)
            np.savez(dest, q=q, times=times)
            print(key, len(q), len(times), flush=True)


if __name__ == "__main__":
    extract()
