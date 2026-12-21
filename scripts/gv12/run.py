"""Scripted two-channel replay. Execute from repository root."""

import json
import sys
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "scripts/gv11")
from common import portrait, r
from compose import bridge, sequence
from contact import ease

root = Path("artifacts/gv12")
cases = json.loads(Path("scripts/gv12/cases.json").read_bytes())
clips = [
    "pulse",
    "reflect",
    "invite",
    "whole",
    "rest",
    "pulse",
    "outline",
    "uplift",
    "whole",
    "pulse",
]
lengths = [80, 84, 218, 94, 89, 80, 73, 148, 83, 87]
cuts = {2: 28, 7: 46}
pairs = {0: "invite", 5: "uplift"}


def read(k):
    with wave.open(str(root / k / "voice.wav")) as w:
        return np.frombuffer(w.readframes(74400), "<i2").astype(float)


def layout():
    data = np.zeros((sum(lengths) * 640, 2))
    parts = []
    for i, n in enumerate(lengths):
        k = "s" + str(i)
        off = sum(lengths[:i])
        start = (off + 10) * 640
        v = read(k)
        if i in cuts:
            v = v[: (cuts[i] - 10 + 5) * 640]
            v[-1600:] *= np.linspace(1, 0, 1600)
        v = v[: (n - 10) * 640]
        data[start : start + len(v), 0] = v
        parts.append(
            {
                "offset": off,
                "count": n,
                "text": cases[k][0],
                "lane": "A" if clips[i] in ("whole", "pulse", "rest") else "B",
                "new": clips[i],
            }
        )
    for i, j, at in [(0, 10, 38), (2, 11, 28), (2, 12, 126), (7, 13, 46)]:
        v = read("guest_" + str(j))
        if j == 11:
            v = v[7 * 640 :]
        t = (sum(lengths[:i]) + at) * 640
        data[t : t + len(v), 1] = v
    for name, a in [("channels", data), ("speech", data.mean(axis=1, keepdims=True))]:
        with wave.open(str(root / (name + ".wav")), "wb") as f:
            f.setparams((a.shape[1], 2, 16000, 0, "NONE", ""))
            f.writeframes(a.astype("<i2").tobytes())
    (root / "plan.json").write_text(json.dumps(parts))
    return parts


def face(i, t):
    def get(j):
        return cv2.resize(
            cv2.imread(str(root / f"s{i}" / f"{j * 40}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )

    if i not in cuts:
        return get(15 + t)
    stop = cuts[i] + 5
    if t < stop:
        return get(15 + t)
    # Closed-mouth tail, alternating direction without a hard jump.
    j = abs((t - stop) % 100 - 50)
    idle = get(115 + j)
    return (
        bridge(get(14 + stop), idle, float(ease((t - stop + 1) / 6)))
        if t < stop + 5
        else idle
    )


def take(clip, n):
    return sequence({"new": clip, "count": n, "voiced": [10, n - 14]}, "final")


def motion(i, mode):
    n = lengths[i]
    if mode == "oracle" and i == 7:
        a, x = take(clips[i], 86)
        b, y = take("rest", n - 86)
        a[46:64] = [bridge(a[46], a[64], float(ease(t / 18))) for t in range(18)]
        x[46:64] = np.linspace(x[46], x[64], 19)[:-1]
        return a + b, np.concatenate([x, y])
    if mode == "oracle":
        mode = "final"
    if mode == "final" and i == 5:
        # Delay the first palm withdrawal to cover the gap before the alternatives.
        a, x = take("uplift", 153)
        ids = np.interp(np.arange(153), [0, 80, 123, 152], [0, 61, 116, 152])
        return [
            bridge(a[int(j)], a[int(j) + 1], j % 1) if j % 1 else a[int(j)] for j in ids
        ], np.stack([np.interp(ids, np.arange(153), v) for v in x.T], axis=1)
    if mode == "final" and i == 8:
        return take("whole", n)
    if i in pairs and mode != "base":
        return take(pairs[i], n + lengths[i + 1])
    if i not in cuts:
        return take(clips[i], n)
    a, x = take(clips[i], 86)
    b, y = take("whole" if i == 2 else "rest", n - 86)
    if mode == "final" and i == 2:
        # Matched low palm at frames 40 and 63. Preserve the natural descent.
        a = (
            a[:40]
            + [bridge(a[40], a[63], float(ease(t / 5))) for t in range(6)]
            + a[64:]
        )
        x = np.concatenate([x[:40], np.linspace(x[40], x[63], 6), x[64:]])
        assert len(a) == 68
        b, y = take("whole", n - len(a))
    if mode == "release":
        first = cuts[i] + 5
        for j in range(first, 86):
            w = float(ease((j - first) / 18))
            a[j] = bridge(a[min(j, first + 4)], b[0], w) if w < 1 else b[0]
            x[j] = (1 - w) * x[min(j, first + 4)] + w * y[0]
    return a + b, np.concatenate([x, y])


def render(mode, parts):
    enc = r.encoder(root / (mode + ".mp4"), 432, 768, root / "speech.wav")
    last = prior = None
    for i, n in enumerate(lengths):
        print(mode, i, flush=True)
        if mode == "base" or i - 1 not in pairs:
            frames, anchors = motion(i, mode)
            idx = 0
        seam = 68 if mode in ("final", "oracle") and i == 2 else 86
        for t in range(n):
            f = face(i, t)
            if mode in ("joined", "final", "oracle") and i - 1 in pairs and t < 7:
                f = bridge(face(i - 1, lengths[i - 1] - 1), f, float(ease((t + 1) / 8)))
            now = portrait(frames[idx], f, anchors[idx])
            if last is not None and (idx < 9 or (i in cuts and idx == seam)):
                prior = last if idx in (0, seam) else prior
            if prior is not None and (
                idx < 9 or (i in cuts and seam <= idx < seam + 9)
            ):
                now = bridge(
                    prior, now, float(ease(((idx if idx < 9 else idx - seam) + 1) / 10))
                )
            enc.stdin.write(now.tobytes())
            last = now
            idx += 1
    enc.stdin.close()
    assert enc.wait() == 0


if __name__ == "__main__":
    parts = layout()
    for mode in sys.argv[1:]:
        assert mode in ["base", "joined", "release", "final", "oracle"]
        render(mode, parts)
