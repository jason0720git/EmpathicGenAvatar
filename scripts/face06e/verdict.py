from sync import pcm, Path
import numpy as np, json

p = Path("artifacts/face06e")


def score(a, g):
    rms = np.sqrt(np.mean(a.reshape(-1, 640) ** 2, 1))
    active = np.where(rms > 220)[0]
    on, off = active[0], active[-1]
    ix = np.arange(max(0, on - 3), min(len(rms) - 5, off + 4))
    opened = np.flatnonzero(g > 1.5)
    return [
        40 * (opened[0] - on),
        40 * (opened[-1] - off),
        np.sum(g[off + 4 :] > 1.5),
        np.corrcoef(rms[ix], g[ix])[0, 1],
        np.sum((rms > 1500) & (g < 1.5)),
        np.sum(rms > 1500),
    ]


def load(s, m):
    return np.loadtxt(p / f"{s}-{m}.csv")


if __name__ == "__main__":
    for s in ("sad1", "joy1", "doubt1"):
        a = pcm(p / f"{s}.wav")
        old = np.loadtxt(Path("artifacts/face06d") / f"{s}-soft.csv")
        for m in ("old", "base-0-1", "rig-2-1", "tune-2-1", "vowel-2-1"):
            x = np.vstack((old[2:], old[[-1, -1]])) if m == "old" else load(s, m)
            print(s, m, np.round([*score(a, x[:, 0]), x[:, 1].mean()], 3))
    for s, k in [("sad1", "nonod"), ("doubt1", "noeye")]:
        if not (p / f"{s}-{k}-2-1.csv").exists():
            continue
        a = load(s, "tune-2-1")
        b = load(s, k + "-2-1")
        if k == "nonod":
            print("nod", np.round((a - b)[35:56, 2], 2))
        else:
            target = np.array(json.loads((p / (s + ".json")).read_text()))[:, 3]
            print(
                "eye",
                np.round(
                    [
                        np.max(abs(a[:, 3] - b[:, 3])),
                        np.corrcoef(target, a[:, 3] - b[:, 3])[0, 1],
                    ],
                    3,
                ),
            )
    for f in sorted(p.glob("long-*-2-*.json")):
        o = json.loads(f.read_text())
        ts = np.array(o["times"])
        assert len(ts) == 1170
        lag = ts - np.arange(len(ts)) / 25
        print(
            f.stem, np.round([o["setup"], ts[0], ts[-1], max(lag), sum(lag > 0.8)], 3)
        )
