"""Streaming guest channel trigger and a precomputed full-body motion bank."""

import json
import sys
import time
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path[:0] = ["scripts/gv11", "scripts/gv07"]
from common import portrait, r
from compose import bridge, sequence
from contact import ease

root = Path("artifacts/gv13")
length = [130, 215, 130, 176]
onsets = [40, 40, 41, 43]


def pcm(k):
    with wave.open(str(root / k / "voice.wav")) as f:
        return (
            np.frombuffer(f.readframes(74400), "<i2")
            .astype(float)[:74240]
            .reshape(-1, 640)
        )


def stream(samples, lag=0, threshold=15):
    # 40ms completed audio frames. No access to future samples.
    start = None
    quiet = 0
    stop = None
    action = "none"
    for t, frame in enumerate(samples):
        hot = np.mean(frame.astype(float) ** 2) > 160**2
        if start is None and hot:
            start = t + 1 + lag
        if start is not None and stop is None:
            quiet = 0 if hot else quiet + 1
            if quiet >= 4 or t + 2 + lag - start >= threshold:
                stop = t + 1 + lag
                action = "keep" if quiet >= 4 else "cancel"
        yield start, stop, action


def layout():
    parts = []
    audio = []
    for i, n in enumerate(length):
        at = onsets[i]
        a = np.zeros((n, 640, 2))
        v = pcm("s" + str(i))
        u = pcm("guest_" + str(i + 4))
        a[10:126, :, 0] = v
        if i in (1, 3):
            a[at + 6 :, :, 0] = 0
            a[at + 4 : at + 6, :, 0] *= np.linspace(1, 0, 1280).reshape(2, 640)
        a[at : at + len(a[at:][:116]), :, 1] = u[: n - at]
        if i == 1:
            a[119:, :, 1] = pcm("guest_12")[: n - 119]
        parts.append(
            {
                "offset": sum(length[:i]),
                "count": n,
                "text": [
                    "창구 안내 · 짧은 맞장구",
                    "신분증 정정 · 긴 경청",
                    "방문 안내 · 긴 맞장구",
                    "배송지 정정",
                ][i],
            }
        )
        audio.append(a)
    (root / "plan.json").write_text(json.dumps(parts))
    with wave.open(str(root / "speech.wav"), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(np.concatenate(audio).mean(axis=2).astype("<i2").tobytes())
    return audio


def probe():
    rows = []
    for lag in [0, 3, 6, 10]:
        for i in range(4, 12):
            v = pcm("guest_" + str(i))
            first = int(np.where(np.mean(v * v, axis=1) > 160**2)[0][0])
            for threshold in [1, 15]:
                tick = time.perf_counter_ns()
                start, end, action = list(stream(v, lag, threshold))[-1]
                us = (time.perf_counter_ns() - tick) / 1000
                rows.append(
                    {
                        "key": i,
                        "lag": lag * 40,
                        "threshold": threshold,
                        "start": (start - first) * 40,
                        "end": (end - first) * 40,
                        "action": action,
                        "correct": (action == "cancel") == (i in [5, 7, 8, 11]),
                        "us": us,
                    }
                )
    assert list(stream(np.zeros((80, 640))))[-1][0] is None
    (root / "probe.json").write_text(json.dumps(rows))
    print(
        [(s["key"], s["action"], s["end"]) for s in rows[:16] if s["threshold"] == 15],
        flush=True,
    )


def take(key, n):
    return sequence({"new": key, "count": n, "voiced": [10, n - 14]}, "final")


def schedule(n, state, mode):
    # Advance in the clip until a safe preparatory pose. Never jump back mid-stroke.
    ids = []
    j = 0
    hold = None
    cancel = False
    for t, (start, end, act) in enumerate(state):
        if mode != "base" and start is not None and t >= start and j <= 46:
            if mode == "instant":
                cancel = True
            elif mode != "confirm" and hold is None:
                hold = j
            if end is not None and t >= end and act == "cancel":
                cancel = True
        waiting = hold is not None and (end is None or t < end)
        ids.append(min(j, 85))
        if not cancel and not waiting:
            j += 1
    return ids


def smooth_path(samples, lag, pad):
    # The slow candidate uses a wider preparation window, selected before audio.
    h = 46 + pad
    path = []
    gate = None
    resume = None
    for t, (start, end, act) in enumerate(stream(samples, lag)):
        if gate is None and start is not None and t == start and t <= h:
            gate = t
        if (
            gate is not None
            and end is not None
            and t >= end
            and act == "keep"
            and resume is None
        ):
            resume = t
        clock = t
        blend = 0.0
        if gate is not None:
            clock = gate
            blend = float(ease((t - gate) / 13))
            if resume is not None:
                clock += max(0, t - resume - 7)
                blend *= 1 - float(ease((t - resume) / 9))
        j = float(np.interp(clock, [0, 20, h, 85 + pad], [0, 20, 46, 85]))
        blend = max(blend, float(ease((clock - 84 - pad) / 13)))
        path.append((j, blend))
    return path


def faces(i, n):
    def get(t):
        return cv2.resize(
            cv2.imread(str(root / f"s{i}" / f"{40 * t}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )

    stop = onsets[i] + 6 if i in (1, 3) else 98
    for t in range(n):
        if t < stop:
            yield get(15 + t)
        else:
            idle = get(114 + abs((t - stop) % 100 - 50))
            yield (
                bridge(get(14 + stop), idle, float(ease((t - stop + 1) / 6)))
                if t < stop + 5
                else idle
            )


def align(frame, source, target):
    # Match head centres before optical flow. Decay displacement above planted feet.
    yy, xx = np.mgrid[:672, :384].astype("float32")
    scale = np.clip((510 - yy) / 330, 0, 1)
    dx, dy = (target[:2] - source[:2]) * [384, 672]
    return cv2.remap(
        frame,
        xx - scale * float(dx),
        yy - scale * float(dy),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def render(audio, modes):
    a, x = take("uplift", 86)
    enc = {
        k: r.encoder(root / (k + ".mp4"), 432, 768, root / "speech.wav") for k in modes
    }
    for i, s in enumerate(audio):
        print("scene", i, flush=True)
        n = len(s)
        b, y = take("whole" if i % 2 else "rest", n)
        curves = {
            k: schedule(
                n, stream(s[:, :, 1], int(k[4:]) if k.startswith("wait") else 0), k
            )
            for k in modes
        }
        smooth = {
            k: smooth_path(
                s[:, :, 1], int(k[-1]), 8 if k.startswith(("slow", "pad")) else 0
            )
            for k in modes
            if k.startswith(("flow", "slow", "align", "pad"))
        }
        for t, f in enumerate(faces(i, n)):
            for k in modes:
                j = curves[k][t]
                frame = a[j]
                anchor = x[j]
                active = k not in ["base", "instant", "confirm"]
                if k in smooth:
                    pos, weight = smooth[k][t]
                    lo = int(pos)
                    hi = min(85, lo + 1)
                    u = pos - lo
                    frame = bridge(a[lo], a[hi], u) if u else a[lo]
                    anchor = x[lo] * (1 - u) + x[hi] * u
                    if weight:
                        target = anchor * (1 - weight) + y[t] * weight
                        if weight < 1 and k.startswith(("align", "pad")):
                            frame = bridge(
                                align(frame, anchor, target),
                                align(b[t], y[t], target),
                                weight,
                            )
                        else:
                            frame = bridge(frame, b[t], weight) if weight < 1 else b[t]
                        anchor = target
                elif j == 85 or (
                    t > 48 and j <= 46 and j == curves[k][t - 1] and t >= 70
                ):
                    start = curves[k].index(85) if j == 85 else 70
                    weight = float(ease((t - start + 1) / 13))
                    frame = bridge(a[j], b[t], weight) if weight < 1 else b[t]
                    anchor = x[j] * (1 - weight) + y[t] * weight
                if active and k != "free":
                    frame = frame.copy()
                    frame[556:] = a[0][556:]
                    mix = np.linspace(0, 1, 50)[:, None, None]
                    frame[506:556] = frame[506:556] * (1 - mix) + a[0][506:556] * mix
                if active and i % 2 and t > 80:
                    anchor = anchor.copy()
                    anchor[1] += 0.006 * np.exp(-(((t - 105) / 6) ** 2))
                enc[k].stdin.write(portrait(frame, f, anchor).tobytes())
    for e in enc.values():
        e.stdin.close()
        assert e.wait() == 0


if __name__ == "__main__":
    probe()
    render(layout(), sys.argv[1:])
