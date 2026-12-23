import json, wave
import numpy as np
from jobs import guard, old, dest


def metrics(a, k):
    with wave.open(str(old / (k + ".wav"))) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 640) / 32768
    assert a.shape == (len(x) + 50, 19) and np.isfinite(a).all()
    active = np.sqrt((x * x).mean(1)) > 0.007
    pre = []
    post = []
    for i in range(0, len(x), 117):
        voice = np.where(active[i : i + 117])[0] + 25 + i
        pre.extend(range(voice[0] - 5, voice[0]))
        post.extend(range(voice[-1] + 1, voice[-1] + 6))
    z = a[30:-35]
    z = z[z[:, 11] < 0.25]
    return dict(
        iris=np.median(z[:, 18]),
        upper=np.percentile(z[:, 18], 5),
        brow=z[:, 0].mean(),
        pre=a[pre, 17].mean(),
        post=a[post, 17].mean(),
        speed=abs(np.diff(a[:, 14:17], axis=0)).max() * 25,
    )


def main():
    guard()
    trials = []
    inputs = list(dest.glob("*.npy"))
    expected = (
        {"sad1-control", "sad1-fit"}
        | {"old-sad1-" + v for v in ("nogaze", "noface", "down", "fix")}
        | {
            k + "-" + v
            for k in (
                "K04-sad1",
                "K01-sad1",
                "K06-sad1",
                "K04-long",
                "K04-shock1",
                "K04-joy1",
                "K04-doubt1",
            )
            for v in ("base", "fix", "ramp")
        }
    )
    assert {p.stem for p in inputs} == expected
    for p in sorted(inputs):
        k = p.stem.split("-")[-2]
        a = np.load(p)
        r = metrics(a, k)
        m = p.stem.split("-")[-1]
        if m in ("ramp", "fix"):
            ref = (
                "sad1-fit"
                if p.stem.startswith("old")
                else p.stem.rsplit("-", 1)[0] + "-base"
            )
            r["jaw"] = abs(a[:, 17] - np.load(dest / (ref + ".npy"))[:, 17]).mean()
        r = {key: round(float(v), 5) for key, v in r.items()}
        print(p.stem, *r.values())
        trials.append(
            dict(
                id=p.stem,
                metric="iris fraction and motion proxies",
                condition=m,
                result=r,
                evidence=p.name,
            )
        )
    j = json.loads((dest / "joint/ok.json").read_bytes())
    t = np.load(dest / "long.npz")["timing"]
    assert len(j["track"]) == 1170 and len(t) == 293
    trials.append(
        dict(
            id="pipe",
            metric="concurrent seconds",
            condition="pipe",
            result=dict(seconds=j["elapsed"], late=int(sum(t > 0.16))),
            evidence="joint/ok.json",
        )
    )
    record = dict(
        project="genava-video",
        cycle=5,
        question="Does reducing stacked expression prevent upward iris drift?",
        baseline="face04 fit same portrait and PCM",
        failure="jaw MAE > .03, iris or peak speed regression, 160ms overrun",
        split="sad1 calibration, mixed long sequence and three other short regressions",
        criteria="iris between lids plus browser review and speed",
        alternatives=["nogaze", "noface", "down", "fix", "ramp"],
        controls="fixed seed, WAV, blink, no A2F",
        trials=trials,
        corrected="less upward eye drift in sad1",
        lost="weaker brow",
        unverified="human gaze targets and live network latency",
        decision="hold",
        papers=[
            "2607.23840",
            "10.1109/CVPR.2015.7299081",
            "10.1109/CVPRW.2010.5543262",
            "10.1109/T-AFFC.2013.4",
        ],
        wiki="GenAva-Video face05",
        next="measure target fixation and post-stitch rotation on new speech",
    )
    (dest / "verdict.json").write_text(json.dumps(record))


if __name__ == "__main__":
    main()
