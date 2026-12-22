"""Paired statistics from decoded playback plus reproducibility controls."""

import hashlib
import json

import numpy as np
from pair import web
from render import cases, dest, guard, make


def stats(rows):
    result = {}
    for feature in ["pitch", "yaw", "speed", "smile", "jaw", "blink", "gaze", "roll"]:
        a = np.array([r[feature] for r in rows])
        summary = {
            "median": np.median(a, axis=0).round(5).tolist(),
            "max": a.max(axis=0).tolist(),
        }
        if a.ndim == 2:
            d = a[:, 1] - a[:, 0]
            boot = np.random.default_rng(7301).choice(d, (5000, len(d)))
            summary.update(
                positive=int((d > 0).sum()),
                paired_ci=np.percentile(np.median(boot, axis=1), [2.5, 97.5])
                .round(4)
                .tolist(),
            )
        result[feature] = summary
    return result


def report():
    guard()
    if (
        hashlib.sha256((dest / "disfa.pdf").read_bytes()).hexdigest()
        != "b07497ed710c0e6efc533dd89ad267c038a5e28d9ccf7b64b30d545bb8bcf387"
    ):
        raise ValueError("DISFA publication mismatch")
    rows = json.loads((web / "index.json").read_bytes())["rows"]
    assert len(rows) == 36 and set(rows) == set(cases)
    trials = []
    for k, row in rows.items():
        for version in ["control", "fit"]:
            job = json.loads((dest / (k + "-" + version) / "ok.json").read_bytes())
            if job != make(k, version):
                raise ValueError(k)
        for v in ["fit", "wide", "repeat"]:
            if v != "fit" and "wide" not in row:
                continue
            if v == "repeat":
                for i in range(167):
                    assert (dest / (k + "-control") / f"{i}.jpg").read_bytes() == (
                        dest / (k + "-repeat") / f"{i}.jpg"
                    ).read_bytes()
            name = k + "-" + v
            metric = json.loads((dest / (name + ".json")).read_bytes())
            x = np.load(dest / (name + ".npy"))
            if x.shape != (167, 2, 18) or not np.isfinite(x).all():
                raise ValueError(k)
            if v != "repeat":
                assert (
                    metric == row[v] and (web / (name + ".mp4")).stat().st_size > 10000
                )
            trials.append(
                {
                    "id": name,
                    "condition": v,
                    "metric": "paired 25fps range and MAE",
                    "result": metric,
                    "evidence": name + ".npy",
                }
            )
    summary = {
        g: stats([r["fit"] for k, r in rows.items() if k[-1] in g])
        for g in ["0", "12", "012"]
    }
    summary["flagged"] = [k for k, r in rows.items() if r["fit"]["jaw"] > 0.03]
    (dest / "summary.json").write_text(json.dumps(summary))
    record = {
        "project": "genava-video",
        "cycle": 3,
        "question": "Does a bounded STEER layer preserve articulation and improve conversational head movement?",
        "baseline": "Ditto SERA policy, same PCM, same blink and motion seeds",
        "failure": "jaw MAE > .03, discontinuity, double hair edges, missing PTS",
        "split": "12 development, 24 held out, one face and voice",
        "criteria": "paired visual review and measured motion ranges, no synthetic GT",
        "alternatives": ["unmodified", "wide", "fit"],
        "controls": "same inputs, repeat control, no STEER jaw",
        "trials": trials,
        "corrected": "reduced over-rotation and paired blink timing",
        "lost": "reduced yaw and gaze amplitude",
        "unverified": "independent human AU timing, gaze accuracy, live latency",
        "decision": "hold",
        "papers": ["2607.23840", "10.1109/CVPRW.2010.5543262", "10.1109/T-AFFC.2013.4"],
        "wiki": "GenAva-Video face03",
        "next": "test onset, turn boundaries and gaze targets across speakers",
    }
    (dest / "verdict.json").write_text(json.dumps(record))
    print(summary["12"], summary["flagged"])


if __name__ == "__main__":
    report()
