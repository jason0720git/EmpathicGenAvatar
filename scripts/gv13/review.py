"""Rebuild the local comparison report, without changing ResearchHub or production."""

import hashlib
import json
from pathlib import Path

root = Path("artifacts/gv13")
modes = [
    "base",
    "instant",
    "confirm",
    "wait0",
    "wait3",
    "wait6",
    "wait10",
    "free",
    "flow0",
    "flow6",
    "slow6",
    "align0",
    "pad6",
]


def evaluate(base, row):
    flags = []
    if any(row["lift"][i] >= base["lift"][i] for i in (1, 3)):
        flags.append("정정 재강조")
    if any(row["lift"][i] <= 0 for i in (0, 2)):
        flags.append("맞장구 강조 소실")
    if max(row["shoe"]) > max(base["shoe"]):
        flags.append("구두 윤곽 악화")
    if max(row["peak"]) > max(base["peak"]):
        flags.append("급변 악화")
    return flags


if __name__ == "__main__":
    rows = {}
    for k in modes:
        row = json.loads((root / (k + "-metrics.json")).read_bytes())
        if hashlib.sha256((root / (k + ".mp4")).read_bytes()).hexdigest() != row["sha"]:
            raise ValueError(k)
        rows[k] = row
    audio = json.loads((root / "probe.json").read_bytes())
    failures = [
        r["key"]
        for r in audio
        if r["threshold"] == 15 and not r["lag"] and not r["correct"]
    ]
    result = {
        "audioErrors": failures,
        "review": {k: evaluate(rows["base"], v) for k, v in rows.items()},
        "decision": "hold",
        "next": "동일 지연에서 한국어 부분 단어 제거 대조"
        if failures
        else "별도 화자 검증",
    }
    (root / "feedback.json").write_text(json.dumps(result))
    print(result["decision"], failures, result["review"]["align0"])
