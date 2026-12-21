"""Run after measurements. Regenerate a conservative local decision from paired evidence."""

import hashlib
import json
import sys
from math import comb
from pathlib import Path

import numpy as np

root = Path("artifacts/gv14")


def read(p):
    return json.loads((root / p).read_bytes())


def paired(variants):
    out = {}
    for key, (name, source) in variants.items():
        counts = []
        for v in ["coral", "onyx"]:
            for i in range(12):
                row = next(
                    r
                    for r in read(f"guest_{v}_{i}/{name}.json")
                    if r["size"] == 15 and r["snr"] is None
                )
                gold = "cancel" if i % 2 else "keep"
                correct = int(row[source] == gold)
                delay = (
                    (row["stop"] - row["start"] + 1) * 40
                    if source == "raw"
                    else row.get("wait", 600) + row["ms"]
                )
                counts.append(
                    (
                        correct,
                        delay,
                        correct * int(delay <= 1000),
                        correct - int(row["raw"] == gold),
                    )
                )
        a = np.array(counts)
        d = a[:, 3].reshape(2, 12).sum(axis=0)
        wins = int((d > 0).sum())
        losses = int((d < 0).sum())
        n = wins + losses
        prob = min(
            1.0, 2 * sum(comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n
        )
        out[key] = {
            "correct": int(a[:, 0].sum()),
            "timely": int(a[:, 2].sum()),
            "delay": np.percentile(a[:, 1], [50, 95]).round(1).tolist(),
            "promptWin": wins,
            "promptLoss": losses,
            "p": round(prob, 5),
        }
    return out


def assessment(b, v):
    return [
        i + 1
        for i, (old, new) in enumerate(zip(b["lift"], v["lift"], strict=True))
        if (i % 2 == 0 and old - new > 10)
        or (i % 2 == 1 and (new - old > 10 or v["delayed"][i] - b["delayed"][i] > 10))
    ]


def main():
    variants = {
        "raw": ("asr", "raw"),
        "fusion": ("asr", "fusion"),
        "whisper": ("whisper", "fusion"),
    }
    if (root / "accelerated.json").is_file():
        variants["gpu"] = ("gpu", "fusion")
    if (root / "guest_onyx_9/recheck.json").exists():
        variants["recheck"] = ("recheck", "fusion")
    results = paired(variants)
    print(results)
    if "--audio" in sys.argv:
        return
    movies = {}
    for k in [*variants, "react"]:
        row = read(k + "-metrics.json")
        assert (
            row["sha"] == hashlib.sha256((root / (k + ".mp4")).read_bytes()).hexdigest()
        )
        movies[k] = row
    trials = []
    for k, name in [
        ("xlsr", "evaluation"),
        ("whisper", "second"),
        ("gpu", "accelerated"),
    ]:
        if not (root / (name + ".json")).exists():
            continue
        for group, d in read(name + ".json").items():
            if not group.startswith("all-"):
                continue
            trials.append(
                {
                    "id": k + "-" + group,
                    "condition": k + " " + group,
                    "metric": "correct by intent /12",
                    "result": d,
                    "evidence": name + ".json",
                }
            )
    trials.append(
        {
            "id": "paired",
            "condition": "deadlines",
            "metric": "correct and timely /24",
            "result": results,
            "evidence": "aggregate.json",
        }
    )
    for k, d in movies.items():
        trials.append(
            {
                "id": "movie-" + k,
                "condition": k,
                "metric": "wrist and shoe px, image difference",
                "result": d,
                "evidence": d["sha"],
            }
        )
    flags = {k: assessment(movies["raw"], v) for k, v in movies.items()}
    (root / "aggregate.json").write_text(
        json.dumps({"audio": results, "movies": movies, "flags": flags})
    )
    report = {
        "project": "genava-video",
        "cycle": 14,
        "question": "부분 인식의 이득이 최종 동작까지 남는가",
        "baseline": "gv13 duration",
        "failure": "긴 맞장구와 짧은 정정 혼동",
        "split": "8 development, 24 test, 12 prompt clusters",
        "criteria": "의도별 비악화와 순증, 교환 우세, 영상 손실 없음",
        "alternatives": "XLSR, Whisper, listening",
        "controls": "cyclic swap, noise, prefix",
        "trials": trials,
        "corrected": "XLSR 1/24",
        "lost": "새 문구 개선 없음, CPU 반응 시한 손실",
        "unverified": "실제 참여자와 마이크, 독립 판정",
        "decision": "hold",
        "papers": ["2401.14717v1 p2", "2604.01897v7 p3"],
        "wiki": "DEMO 노트 GenAva-Video gv14",
        "next": "정해진 시간 안에 인식하지 못할 때의 경청 행동과 연속 대화",
    }
    (root / "verdict.json").write_text(json.dumps(report))
    print(flags)


if __name__ == "__main__":
    main()
