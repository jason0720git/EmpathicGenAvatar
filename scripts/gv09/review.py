"""Measure all 113 decoded frames. Shoulder, pelvis and feet in 384x672 pixels."""

import json
import shutil
import sys
import wave

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d
from transfer import Path, cases, root

sys.path.insert(0, "scripts/gv07")
import render as r
from measure import measure


def relative(x):
    return x - x[:6].mean(0)


def shoes(path):
    # Outer edges of black shoes below the calves. Shoe width must stay stable.
    values = []
    for frame in r.read_frames(path):
        y, x = np.where(cv2.cvtColor(frame[585:669, 85:300], cv2.COLOR_BGR2GRAY) < 65)
        if len(x) < 150:
            return None
        mid = (np.percentile(x, 1) + np.percentile(x, 99)) / 2
        values.append(
            [
                np.percentile(x, 1),
                np.percentile(x, 99),
                np.percentile(y[x < mid], 98),
                np.percentile(y[x >= mid], 98),
            ]
        )
    v = gaussian_filter1d(np.array(values), 1, axis=0)
    delta = relative(v)
    return {
        "edge_px": np.abs(delta[:, :2]).max(0).round(2).tolist(),
        "sole_lift": (-delta[:, 2:].min(0)).round(2).tolist(),
        "width": np.percentile(v[:, 1] - v[:, 0], [5, 95]).round(2).tolist(),
    }


def metrics(d):
    path = d / "matched.mp4"
    measure(path, 113)
    indices = [11, 13, 15, 12, 14, 16, 23, 25, 27, 24, 26, 28]
    y = np.load(path.with_suffix(".npy"))[:, indices, :2] * [384, 672]
    x = np.load(d / "target.npy")[:, 2:14]
    y = gaussian_filter1d(y, 2, axis=0)

    def describe(p):
        hip = relative(p[:, [6, 9], 0].mean(1))
        feet = relative(p[:, [8, 11]])
        hand = relative(p[:, [2, 5]] - p[:, [0, 3]])
        return hip, feet, hand

    a, b, c = describe(x)
    h, f, w = describe(y)

    def peak(v):
        return round(float(np.max(np.abs(v))), 2)

    def match(a, b):
        if np.std(a) < 0.2 or np.std(b) < 0.2:
            return None
        return round(float(np.corrcoef(a, b)[0, 1]), 3)

    def best_lag(a, b):
        if match(a, b) is None:
            return None
        return int(
            max(
                range(-12, 13),
                key=lambda t: np.corrcoef(a[12:-12], b[12 + t : 101 + t])[0, 1],
            )
        )

    def foot(v):
        return [peak(np.linalg.norm(v[:, i], axis=1)) for i in (0, 1)]

    result = {
        "pelvis_goal": peak(a),
        "pelvis": peak(h),
        "hip_r": match(a, h),
        "lag_frames": best_lag(a, h),
        "foot_goal": foot(b),
        "feet": foot(f),
        "lift_goal": round(float(-b[:, 0, 1].min()), 1),
        "lift": round(float(-f[:, 0, 1].min()), 1),
        "wrist_rmse": round(float(np.sqrt(np.mean((c - w) ** 2))), 2),
        "wrist_r": [match(c[:, i, 1], w[:, i, 1]) for i in (0, 1)],
        "wrist_goal": foot(c),
        "wrist": foot(w),
        "knee": foot(relative(y[:, [7, 10]])),
    }
    result["shoes"] = shoes(path)
    (d / "metrics.json").write_text(json.dumps(result, indent=2))
    print(d.name, result, flush=True)
    return result


def compose(kind, modes):
    key = cases[kind]
    dest = root / kind
    dest.mkdir(exist_ok=True)
    ctrl = Path("artifacts/gv08") / key
    shutil.copyfile(ctrl / "C.mp4", dest / "A.mp4")
    shutil.copyfile(ctrl / "audio.wav", dest / "audio.wav")
    faces = [
        cv2.resize(
            cv2.imread(str(r.root / key / f"{i * 40}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )
        for i in range(167)
    ]
    with wave.open(str(r.root / key / "voice.wav")) as f:
        raw = f.readframes(74400)
    info = {"A": {"clip": "gv08"}}
    for code, mode in zip("BCD", modes):
        d = root / (kind + "-" + mode)
        metrics(d)
        path = d / "matched.mp4"

        def timing(frames, anchors, level):
            ids = np.round(np.clip((np.arange(167) - 25) / 116, 0, 1) * 112).astype(int)
            return [frames[i] for i in ids], anchors[ids], 0, 116

        info[code] = r.render(
            key, mode, code, faces, raw, dest, path=path, schedule=timing
        )
    order = list(info)
    receipt = r.stack(dest, order, info)
    assert receipt["pcm"] == json.loads((ctrl / "receipt.json").read_bytes())["pcm"]
    rows = []
    for i, frame in enumerate(r.read_frames(dest / "review.mp4")):
        if i in (24, 46, 64, 78, 86, 100, 119, 143):
            rows.append(
                cv2.resize(frame, (126 * len(order), 224), interpolation=cv2.INTER_AREA)
            )
    cv2.imwrite(str(dest / "screen.jpg"), cv2.vconcat(rows))


if __name__ == "__main__":
    for k in sys.argv[1:]:
        compose(
            k,
            ["fixed", "real"]
            + (
                ["corrected"]
                if (root / (k + "-corrected") / "done.json").exists()
                else []
            ),
        )
