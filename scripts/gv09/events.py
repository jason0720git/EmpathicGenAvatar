"""Compare tagged phrase starts with within-speech windows. Descriptive only."""

import json

import numpy as np
from capture import root


def features(q):
    feet = q[:, [7, 13]]
    # Compare endpoint means. A displaced foot must lift and settle.
    pre = feet[:6].mean(0)
    post = feet[-6:].mean(0)
    delta = np.linalg.norm((post - pre)[:, [0, 2]], axis=1)
    lift = feet[:, :, 1].max(0) - np.maximum(pre[:, 1], post[:, 1])
    stable = np.linalg.norm(feet - post, axis=2)[-6:].max(0)
    drift = np.linalg.norm(feet - pre, axis=2).max(0)
    hip = abs(q[:6, 0, 0].mean() - q[-6:, 0, 0].mean())
    step = any(
        delta[i] >= 6 and lift[i] >= 1.5 and stable[i] < 2 and drift[1 - i] < 4
        for i in range(2)
    )
    return [
        float(hip),
        float(drift.max()),
        int(step),
        int(hip >= 4 and drift.max() < 3),
    ]


def run():
    stats = {"start": [], "speech": [], "gap": []}
    examples = {"shift": [], "step": []}
    files = sorted(root.glob("???.npz"))
    assert len(files) == 40, len(files)
    seconds = 0
    for p in files:
        with np.load(p) as data:
            q, t = data["q"], data["times"]
        seconds += len(q) / 30
        active = np.zeros(len(q), bool)
        for a, b in t:
            active[max(0, round(a * 30)) : round(b * 30)] = True
        for i in range(30, len(q) - 30):
            if active[i] and not active[i - 24 : i].any():
                group = "start"
            elif i % 36:
                continue
            elif active[i - 24 : i + 24].mean() > 0.85:
                group = "speech"
            elif not active[i - 24 : i + 24].any():
                group = "gap"
            else:
                continue
            stats[group].append(features(q[i - 12 : i + 24]))
        for i in range(0, len(q) - 141, 6):
            v = q[i : i + 141]
            if active[i : i + 141].mean() < 0.32:
                continue
            wrists = v[:, [4, 10], :2] - v[:, [2, 8], :2]
            reach = np.linalg.norm(wrists - wrists[:1], axis=2).max()
            if not 12 < reach < 55 or wrists[0, :, 1].max() > -22:
                continue
            feet = v[:, [7, 13], :]
            travel = np.linalg.norm(feet - feet[:1], axis=2).max(0)
            pelvis = np.ptp(v[:, 0, 0])
            if not 5 < pelvis < 17:
                continue
            f = features(v[48:84])
            if f[3] and travel.max() < 3:
                kind = "shift"
            elif f[2] and travel.max() < 19 and travel.min() < 4:
                kind = "step"
            else:
                continue
            score = (
                abs(pelvis - 10)
                + abs(reach - 32) * 0.1
                + abs(wrists[0, :, 1] + 44).sum() * 0.3
            )
            examples[kind].append(
                (
                    round(float(score), 2),
                    p.stem,
                    i,
                    round(float(pelvis), 2),
                    travel.round(1).tolist(),
                )
            )
    summary = {"files": len(files), "seconds": seconds}
    for k, v in stats.items():
        x = np.array(v)
        summary[k] = {
            "n": len(x),
            "step": int(x[:, 2].sum()),
            "shift": int(x[:, 3].sum()),
            "median_cm": round(float(np.median(x[:, 0])), 3),
        }
    for k, v in examples.items():
        summary[k] = sorted(v)[:4]
    (root / "events.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    run()
