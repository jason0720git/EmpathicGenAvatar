"""Guard the exact relief case and report proxy measurements, not accuracy."""

from pathlib import Path
import numpy as np, json, wave

p = Path("artifacts/face06g")
c = Path("artifacts/face06e")
d = Path("artifacts/face06f")


def evaluate():
    with wave.open(str(c / "long.wav")) as f:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(f.readframes(f.getnframes()), np.int16)
                .astype(float)
                .reshape(-1, 640)
                ** 2,
                1,
            )
        )
    plan = json.loads((c / "plan.json").read_bytes())
    anchors = json.loads((d / "anchors.json").read_bytes())
    stop = 468 + np.flatnonzero(rms[468:585] > 220)[-1]
    assert stop == 522
    for path in [
        d / "long-vowel-2-1",
        d / "long-soft",
        p / "mid",
        p / "hold",
        p / "mix",
        p / "long-body",
        p / "review",
    ]:
        x = np.loadtxt(path.with_suffix(".csv"))
        assert x.shape == (1170, 14) and np.isfinite(x).all()
        roll = x[:, 4]
        pause = roll[stop:585]
        closed = []
        for i, (name, *_) in enumerate(plan):
            for ch, t, w in anchors[name]:
                j = round(t * 25) + 117 * i
                if (ord(ch) - 44032) // 588 in (6, 7, 8, 17) and w >= 0.001 and j >= 3:
                    closed.append(x[j - 3 : j, 0].min() < 1.5)
        print(
            path.name,
            np.round(
                [
                    np.ptp(roll),
                    np.ptp(roll[468 : stop + 1]),
                    np.max(abs(np.diff(pause))) * 25,
                    pause.max(),
                    np.percentile(x[:, 5], 99),
                    np.mean(x[:, 1]),
                    np.corrcoef(roll[232:], roll[:-232])[0, 1],
                    np.corrcoef(x[:, 0], rms)[0, 1],
                    sum(closed),
                    len(closed),
                ],
                3,
            ),
        )
        if path.name in ("hold", "mix", "review"):
            assert (
                11 < np.ptp(roll) < 20
                and pause.max() < 0
                and np.max(abs(np.diff(pause))) * 25 < 33
            )
            assert 0.42 < np.percentile(x[:, 5], 99) < 0.47


if __name__ == "__main__":
    evaluate()
