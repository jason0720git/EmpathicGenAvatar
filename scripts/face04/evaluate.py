"""Paired diagnostics on rendered pixels. Never use generated images as human labels."""

import json, wave
import numpy as np
from stream import guard, dest, short


def report():
    guard()
    trials = []
    for k in short + ["long"]:
        a, b = [np.load(dest / f"{k}-{m}.npy") for m in ("control", "fit")]
        n = 1220 if k == "long" else 167
        assert a.shape == b.shape == (n, 18) and np.isfinite([a, b]).all()
        jobs = [
            json.loads((dest / f"{k}-{m}/ok.json").read_bytes())
            for m in ("control", "fit")
        ]
        assert all(jobs[0][x] == jobs[1][x] for x in ("portrait", "sha", "plan"))
        x = np.array(jobs[1]["track"])
        v = np.diff(x[:, :3], axis=0)
        assert abs(v).max() <= 0.380001 and abs(np.diff(v, axis=0)).max() <= 0.068001
        with wave.open(str(dest / f"{k}.wav")) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 640)
        rms = np.sqrt(((pcm.astype(float) / 32768) ** 2).mean(1))
        pre = []
        post = []
        for i in range(0, len(x), 117):
            voice = np.where(rms[i : i + 117] > 0.007)[0] + i + 25
            pre.extend(range(voice[0] - 5, voice[0]))
            post.extend(range(voice[-1] + 1, voice[-1] + 6))
        t = np.load(dest / f"{k}.npz")["timing"]
        metrics = dict(
            jawMAE=abs(a - b).mean(0)[17],
            pre=[u[pre, 17].mean() for u in (a, b)],
            post=[u[post, 17].mean() for u in (a, b)],
            smile=[u[:, 8].mean() for u in (a, b)],
            brow=[u[:, 0].mean() for u in (a, b)],
            speed=[abs(np.diff(u[:, 14:17], axis=0)).max() * 25 for u in (a, b)],
            ms=np.percentile(t * 1000, [50, 95, 100]).tolist(),
            late=int(sum(t > 0.16)),
            serialSeconds=t.sum() + jobs[1]["elapsed"],
        )
        print(k, json.dumps(metrics, default=float))
        trials.append(
            dict(
                id=k,
                condition="paired",
                metric="25 Hz facial proxies",
                result=metrics,
                evidence=k + "-fit.npy",
            )
        )
        if k in short[:2]:
            orig = np.load(dest / f"{k}-original.npy")
            trials.append(
                dict(
                    id=k + "-source",
                    condition="portrait",
                    metric="smile",
                    result=[orig[:, 8].mean(), a[:, 8].mean()],
                    evidence=k + "-original.npy",
                )
            )
    record = dict(
        project="genava-video",
        cycle=4,
        question="Does bounded streaming control preserve speech timing on K04?",
        baseline="Ditto SERA neutral K04",
        failure="jaw MAE > .03 or worse quiet boundaries or discontinuity",
        split="12 projection inputs, 4 short and 10 continuous utterances",
        criteria="paired proxy and 1x browser review",
        alternatives=["original", "control", "fit"],
        controls="same PCM, seeds, no STEER jaw",
        trials=trials,
        corrected="neutralized source smile, capped additive rotation",
        lost="weak cheek and iris change",
        unverified="human fidelity, end-to-end live latency",
        decision="hold",
        papers=["2607.23840", "10.1109/CVPRW.2010.5543262", "10.1109/T-AFFC.2013.4"],
        wiki="GenAva-Video face04",
        next="validate gaze targets and joint streaming with live PCM",
    )
    (dest / "verdict.json").write_text(json.dumps(record))


if __name__ == "__main__":
    report()
