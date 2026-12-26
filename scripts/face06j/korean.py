from pathlib import Path
import numpy as np, json
from scipy.ndimage import gaussian_filter1d as smooth


def perturb(n):
    return np.random.default_rng(601).choice([-1.0, 1.0], (n, 9, 3)) * 0.008


def configure(folder, a, version, control):
    # Matched open-loop 06G control without replaying another utterance's feedback.
    track = control(folder, a, "K")
    if version == "baseline":
        return track
    src = np.loadtxt(folder / "source.csv")
    roll = smooth(src[:, 4], 3)
    beats = json.loads((folder / "beats.json").read_bytes())
    if version == "probe_ko":
        probe = perturb(len(track))
    for i, k in track.items():
        k["delta_roll"] = float(
            0.18 * k["delta_roll"]
            - np.clip(roll[i] * (0.84 if i // 117 % 2 == 0 else 0.48), -2.6, 2.6)
        )
        if version == "probe_ko":
            k["delta_exp"].reshape(21, 3)[[3, 5, 6, 7, 12, 14, 17, 19, 20]] += probe[i]
    if version in ("art", "tuned"):
        articulate(track, a, beats, version)
    return track


def lip_gate(info, dst, alpha):
    # Use the worker's lip landmarks only; preserve brow, cheek, lid and gaze controls.
    out = info["exp"].copy()
    m = out.reshape(21, 3)
    ids = [6, 12, 14, 17, 19, 20]
    m[ids] = alpha * m[ids] + (1 - alpha) * dst["exp"].reshape(21, 3)[ids]
    info["exp"] = out
    return info


def trajectory(a, beats):
    """Syllables nominate gestures; the local voiced envelope refines the peak."""
    rms = np.std(a.reshape(-1, 640), axis=1)
    n = len(rms)
    x = np.arange(n)
    mask = np.clip(rms / 0.026, 0, 1)
    speech = np.clip(smooth(mask, 0.8) * 1.5, 0, 1)
    voiced = np.abs(np.fft.rfft(a.reshape(-1, 640) * np.hanning(640)))[:, 4:49]
    power = smooth(np.linalg.norm(voiced, axis=1), 0.5)
    y = np.zeros((n, 2))
    weights = np.zeros(n)
    seal = np.zeros(n)
    for i, b in enumerate(beats):
        for j, (ch, t, q) in enumerate(b["anchors"]):
            if q < 0.001:
                continue
            c, v = divmod((ord(ch) - 44032) // 28, 21)
            tail = (ord(ch) - 44032) % 28
            k = i * 117 + round(t * 25)
            if not 0 <= k < n:
                continue
            if c in (6, 7, 8, 17):
                seal = np.maximum(seal, np.exp(-0.5 * ((x - (k - 2)) / 0.76) ** 2))
            nxt = b["anchors"][j + 1] if j + 1 < len(b["anchors"]) else None
            end = i * 117 + round(nxt[1] * 25) if nxt else min(n, k + 8)
            if tail in (16, 17, 18, 26) and end - k >= 4:
                # Do not impose a second stop before a vowel-initial following syllable.
                if not nxt or (ord(nxt[0]) - 44032) // 588 != 11:
                    until = min(k + 6, end - 1)
                    lo = k + 2
                    mid = lo + int(np.argmin(power[lo : until + 1]))
                    seal = np.maximum(
                        seal, 0.78 * np.exp(-0.5 * ((x - mid) / 0.86) ** 2)
                    )
            peak = k + np.argmax(power[k : min(n, k + 3, end + 1)])
            center = 0.45 * k + 0.55 * peak
            target = {
                0: (1.0, 0.0),
                2: (1.0, 0.0),
                4: (0.72, -0.15),
                6: (0.72, -0.15),
                20: (-2.35, 1.2),
                18: (-1.8, 0.6),
                1: (-0.25, 0.5),
                5: (-0.32, 0.55),
                8: (-1.25, -2.15),
                12: (-1.25, -2.15),
                13: (-2.0, -2.25),
                17: (-2.0, -2.25),
            }.get(v, (0.0, 0.0))
            w = np.exp(
                -0.5 * ((x - center) / np.clip((end - k) * 0.30, 1.08, 1.9)) ** 2
            )
            weights += w
            y += w[:, None] * target
    return (
        y / np.maximum(weights[:, None], 0.95) * speech[:, None] * (1 - seal[:, None]),
        seal,
        speech,
    )


def articulate(track, a, beats, version):
    from core.atomic_components import motion_stitch

    motion_stitch.ctrl_vad = lip_gate
    y, seal, speech = trajectory(a, beats)
    # Regularized inverse of measured H05 aperture/width responses. Avoid corner
    # and eye controls; use only lip center points, bounded near the probe range.
    response = (
        np.loadtxt(Path(__file__).with_name("axes.csv"))
        .reshape(9, 3, 2)[-3:]
        .reshape(9, 2)
    )
    inv = np.linalg.solve(response.T @ response + 1800 * np.eye(2), response.T)
    if version == "tuned":
        # Per-utterance visual feedback; do not use any labels from a reference speaker.
        previous = np.loadtxt(Path(__file__).with_name("observed.csv"))
        y += feedback(previous, a, y, seal)
    for i, k in track.items():
        d = k["delta_exp"].reshape(21, 3)
        k["vad_alpha"] = float(min(k["vad_alpha"], 1 - seal[i]))
        delta = y[i] @ inv
        d[[17, 19, 20]] += np.clip(delta.reshape(3, 3), -0.009, 0.009)
        d[20, 1] *= 1 - 0.85 * seal[i]


def blink(track, source, src):
    """Transfer a native eyelid excursion into long blink-free spans."""
    ear = src[:, 5]
    closed = int(np.argmin(ear))
    if ear[closed] > 0.12:
        return
    nearby = np.arange(max(0, closed - 16), min(len(src), closed + 16))
    opened = nearby[np.argmax(ear[nearby])]
    exp = lambda i: np.asarray(source[i]["exp"]).reshape(21, 3)
    axes = [11, 13, 15, 16, 18]
    delta = exp(closed)[axes] - exp(opened)[axes]
    native = np.flatnonzero(ear < 0.22)
    gaps = np.r_[0, native, len(ear) - 1]
    for start, end in zip(gaps, gaps[1:]):
        span = end - start
        if span < 160:
            continue
        for mid in np.linspace(start, end, 2 + int((span - 40) // 120))[1:-1]:
            at = int(mid)
            for j, w in enumerate([0.12, 0.54, 0.95, 0.85, 0.55, 0.28, 0.1]):
                track[at + j - 2]["delta_exp"].reshape(21, 3)[axes] += w * delta


def feedback(previous, a, y, seal):
    rms = np.std(a.reshape(-1, 640), axis=1)
    loud = np.clip((rms - 0.014) / 0.09, 0, 1)
    active = np.clip((rms - 0.008) / 0.04, 0, 1)
    # Allow sonorous consonants to close, and keep vowel shape contrasts.
    target = (4.6 + 3.6 * loud + 0.92 * y[:, 0]) * active
    gap = previous[:, 0]
    weight = active * (1 - seal) ** 2
    adjust = np.clip((target - gap) * 0.48, -1.8, 2.1) * weight
    out = np.zeros_like(y)
    out[:, 0] = (0.6 * adjust + 0.4 * smooth(adjust, 0.85)) * (1 - seal)
    return out
