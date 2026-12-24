"""H05 offline experiment. Only selected recordings and estimated syllable anchors."""

import numpy as np, json
from pathlib import Path

p = Path("/tmp/f06f")


def cues(records, n):
    close = np.zeros(n)
    roundlip = np.zeros(n)
    opened = np.zeros(n)
    idx = np.arange(n)
    for i, row in enumerate(records):
        for ch, t, confidence in row:
            c, v = divmod((ord(ch) - 44032) // 28, 21)
            peak = i * 117 + t * 25
            if confidence < 0.001:
                continue
            # Brief preparatory lip closure before a likely vowel nucleus.
            if c in (6, 7, 8, 17):
                close = np.maximum(
                    close, np.exp(-0.5 * ((idx - peak + 2.05) / 0.78) ** 2)
                )
            pulse = np.exp(-0.5 * ((idx - peak - 0.35) / 1.02) ** 2)
            if v in (8, 9, 12, 13, 14, 17):
                roundlip = np.maximum(roundlip, pulse)
            if v in (0, 2, 4, 6):
                opened = np.maximum(opened, pulse)
    return close, roundlip, opened


def moderate(track, s, m, root=p):
    src = np.loadtxt(root / "source.csv")
    plan = json.loads((root / "plan.json").read_text())
    anchors = json.loads((root / "anchors.json").read_text())
    words = [anchors[key] for key, _, _ in plan] if s == "long" else [anchors[s]]
    close, rounded, opened = cues(words, len(track))
    prev = np.zeros(3)
    eye = np.zeros((2, 2))
    lid = 0
    for i, k in track.items():
        exp = k["delta_exp"].reshape(21, 3)
        axes = ["delta_pitch", "delta_yaw", "delta_roll"]
        if m != "source":
            # Keep gaze and pitch separate from lip timing.
            target = np.clip([k[a] for a in axes], [-2, -1.6, -0.6], [4, 1.6, 0.6]) * [
                0.46,
                0.55,
                0.38,
            ]
            prev += np.clip(0.45 * (target - prev), -0.21, 0.21)
            k.update(dict(zip(axes, prev.tolist())))
            eye += 0.42 * (exp[[11, 15], :2] * [0.48, 0.22] - eye)
            exp[[11, 15], :2] = eye
            exp[[1, 2], :2] *= 0.64
            wide = np.clip((src[i, 5] - 0.335) / 0.085, 0, 1)
            lid += 0.35 * (wide - lid)
            exp[13, 1] = min(0.00025, exp[13, 1] * 0.43) - 0.0034 * lid
            exp[16, 1] = min(0, exp[16, 1] * 0.36) - 0.00105 * lid
            exp[14, 1] *= 0.85
            if m == "probe":
                amount = [0.0, 0.006, 0.012, 0.018, 0.024][min(4, i // 22)]
                exp[13, 1] = -amount
                exp[16, 1] = -amount * 0.34
                exp[[11, 15], 1] = 0.0014
            if m in ("final", "soft"):
                # H05-specific lid calibration. Suppress the effect on already closing eyes.
                level = np.clip((src[i, 5] - 0.295) / 0.115, 0, 1)
                amount = 0.009 * level * (1 - 0.6 * min(1, src[i, 7]))
                if m == "soft":
                    from live import Muscles, face_delta

                    emotion = (
                        plan[i // 117][2]["expression"]
                        if s == "long"
                        else {"sad1": "sad", "doubt1": "question", "joy1": "happy"}[s]
                    )
                    amount *= 0.72 if emotion != "happy" else 0.87
                    if emotion in ("fear", "sad", "contempt", "question"):
                        envelope = min(1, (i % 117) / 10, (116 - i % 117) / 6)
                        rest = 1 - min(1, k["vad_alpha"])
                        exp += face_delta(
                            Muscles(
                                mouth_frown=(0.24 + 0.42 * rest) * envelope,
                                brow_inner_up=0.15 * envelope,
                            )
                        ).reshape(21, 3)
                exp[13, 1] = -0.001 - amount
                exp[16, 1] = -0.0003 - 0.29 * amount
                exp[[11, 15], 1] += 0.0012 * level
                exp[20, 1] *= 0.87
                exp[14, 1] *= 1.09
                k["vad_alpha"] *= float(1 - 0.68 * close[i])
                exp[20, 1] *= 1 - 0.55 * close[i]
            if m == "art":
                # Keep the underlying acoustic opening when the text cue is weak.
                k["vad_alpha"] *= float(1 - 0.82 * close[i])
                exp[19, 1] += 0.004 * opened[i]
                exp[20, 1] *= 1 - 0.76 * close[i]
                exp[17, 2] += 0.004 * rounded[i]
                exp[14, 1] += 0.002 * rounded[i]
        k["vad_alpha"] = float(k["vad_alpha"])
        k["delta_exp"] = np.ascontiguousarray(exp.reshape(1, 63), dtype=np.float32)
    return track
