"""DEMO only. Read private discovery locally, submit curated public facts only."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

hub = Path("../ResearchHub").resolve()
root = Path("artifacts/gv12").resolve()
root.mkdir(exist_ok=True, parents=True)
evidence = [
    (
        "2205.09812",
        "Voice Activity Projection: Self-supervised Learning of Turn-taking Events",
        "맞장구 유지와 교대 시 중단을 서로 다른 시험 조건으로 분리",
    ),
    (
        "2510.04637",
        "Social Agent: Mastering Dyadic Nonverbal Behavior Generation via Conversational LLM Agents",
        "상위 발화 의도와 저수준 제스처 궤적을 분리해 정정 시 남은 강조 취소 실험",
    ),
]


def call(module, *args):
    return json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-S",
                "-X",
                "utf8",
                "-m",
                "research_ops." + module,
                *args,
            ],
            cwd=hub,
        )
    )


def discover():
    import xml.etree.ElementTree as ET

    import requests

    local = call("wiki_search", "genava-video", "gesture turn taking")
    (root / "local.json").write_text(json.dumps(local))
    # Only the fixed public query leaves the PC. Never auto-cite a search result.
    res = requests.get(
        "https://export.arxiv.org/api/query",
        params={
            "search_query": 'all:"dyadic" AND all:"gesture"',
            "sortBy": "submittedDate",
            "max_results": 8,
        },
        timeout=20,
    )
    res.raise_for_status()
    rows = [
        (e.findtext("{*}title"), e.findtext("{*}id"))
        for e in ET.fromstring(res.content).findall("{*}entry")
    ]
    (root / "candidates.json").write_text(json.dumps(rows))
    print(len(rows), "candidates")


def sync():
    for key, title, reason in evidence:
        path = root / (key + ".json")
        path.write_text(
            json.dumps(
                {
                    "project": "genava-video",
                    "run": "gv12",
                    "role": "design",
                    "title": title,
                    "url": "https://arxiv.org/abs/" + key,
                    "reason": reason,
                }
            )
        )
        request = call("paper_sync", "--record", path)
        print(call("handoff_sync", "receipt", "--id", request["id"]))


def feedback(rows):
    base, _joined, release, final, oracle = rows
    flags = []
    if max(final["early"]) > 20:
        flags.append("교대 직후 800ms 안에 손 재상승")
    if max(oracle["shoeRange"]) > max(final["shoeRange"]):
        flags.append("시점 선지정 후 구두 윤곽 악화")
    if min(final["boundary"]) < 20:
        flags.append("설명 중 손 복귀")
    if max(final["late"]) > 20:
        flags.append("경청 중 손 재강조")
    if final["peak"] > base["peak"]:
        flags.append("몸통 급변 프레임 재검사")
    if max(final["shoeRange"]) > max(base["shoeRange"]):
        flags.append("구두 이동 재검사")
    if release["late"][0] < final["late"][0]:
        flags.append("손 높이만으로 잔상 후보가 우세하므로 팔 윤곽 검사 필수")
    return {
        "flags": flags,
        "decision": "hold",
        "next": "⑬ 교대 감지 지연과 상대 발화 직후 0~800ms 잔여 강조",
    }


def review():
    modes = ["base", "joined", "release", "final", "oracle"]
    rows = []
    for k in modes:
        row = json.loads((root / (k + "-report.json")).read_bytes())
        if hashlib.sha256((root / (k + ".mp4")).read_bytes()).hexdigest() != row["sha"]:
            raise ValueError(k)
        rows.append(row)
    result = feedback(rows)
    print(result)
    (root / "feedback.json").write_text(json.dumps(result))
    return rows


def replay():
    modes = ["base", "joined", "release", "final", "oracle"]
    for stage in ("run", "compare"):
        with (root / (stage + ".log")).open("w") as log:
            subprocess.run(
                [sys.executable, "scripts/gv12/" + stage + ".py", *modes],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
    review()


def publish():
    rows = review()
    if [r["sha"] for r in rows] != json.loads(
        Path("scripts/gv12/reviewed.json").read_bytes()
    ):
        raise ValueError("review frames again")
    out = Path("apps/web/public/gv12/media")
    out.mkdir(exist_ok=True, parents=True)
    for k in ["base", "joined", "final"]:
        shutil.copyfile(root / (k + ".mp4"), out / (k + ".mp4"))
    shutil.copyfile(root / "plan.json", out / "index.json")


def note():
    rows = review()
    path = (
        Path(os.environ["LOCALAPPDATA"])
        / "ResearchHub/exchange/PaperNest Wiki/DEMO 노트/GenAva-Video gv12.md"
    )
    if path.exists():
        raise FileExistsError(path)
    path.write_text(
        "# GenAva-Video gv12\n\n"
        + "\n".join(
            f"- [{title}](https://arxiv.org/abs/{key}) · {reason}"
            for key, title, reason in evidence
        )
        + "\n\n"
        + " · ".join(feedback(rows)["flags"])
        + "\n\n"
        + feedback(rows)["next"]
        + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    actions = {f.__name__: f for f in (discover, sync, replay, review, publish, note)}
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=actions)
    actions[parser.parse_args().step]()
