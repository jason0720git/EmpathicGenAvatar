from pathlib import Path
import json, numpy as np, wave

p = Path("artifacts/face06f")


def metrics(s, m):
    x = np.loadtxt(p / f"{s}-{m}.csv")
    with wave.open(str(Path("artifacts/face06e") / (s + ".wav"))) as w:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(w.readframes(w.getnframes()), np.int16)
                .astype(float)
                .reshape(-1, 640)
                ** 2,
                1,
            )
        )
    use = np.where(rms > 220)[0]
    ix = np.arange(max(0, use[0] - 3), min(len(rms), use[-1] + 4))
    gap = x[:, 0]
    close = []
    rounded = []
    wide = []
    plan = json.loads(Path("artifacts/face06e/plan.json").read_bytes())
    info = json.loads((p / "anchors.json").read_bytes())
    for seg, key in enumerate([row[0] for row in plan] if s == "long" else [s]):
        for ch, t, c in info[key]:
            if c < 0.001:
                continue
            first, v = divmod((ord(ch) - 44032) // 28, 21)
            j = round(t * 25) + seg * 117
            if first in (6, 7, 8, 17) and j >= 3:
                close.append(gap[j - 3 : j].min())
            if v in (8, 13):
                rounded.append(x[j, 11])
            if v in (0, 4):
                wide.append(gap[j])
    path = p / f"{s}-{m}.json"
    lag = 0
    if path.exists():
        ts = np.array(json.loads(path.read_text())["times"])
        lag = max(ts - np.arange(len(ts)) / 25)
    return np.round(
        [
            np.corrcoef(rms[ix], gap[ix])[0, 1],
            np.sum(np.array(close) < 1.5),
            len(close),
            np.mean(rounded) if rounded else -1,
            len(rounded),
            np.mean(wide) if wide else -1,
            len(wide),
            np.max(gap),
            max(0, lag),
            np.ptp(x[:, 3]),
            np.ptp(x[:, 4]),
            np.percentile(x[:, 5], 99),
            np.mean(x[:, 1]),
            np.sum(x[:, 7] > 0.45),
        ],
        3,
    )


if __name__ == "__main__":
    for s in ("sad1", "joy1", "doubt1", "long"):
        for m in ("vowel-2-1", "source", "muse", "quiet", "art", "final", "soft"):
            if (p / f"{s}-{m}.csv").exists():
                print(s, m, metrics(s, m))
    if (p / "long-final.csv").exists():
        x = np.loadtxt(p / "long-final.csv")
        print("repeat", np.corrcoef(x[232:, 3], x[:-232, 3])[0, 1])
        print("blink episodes", sum(np.diff((x[:, 7] > 0.45).astype(int)) == 1))
        print("lids at 37 s", x[925, 5])
