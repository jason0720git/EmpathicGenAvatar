"""Bind each self-review to its exact video before local playback."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import cv2
from render import cases, ff, order_map, root, selection, source, web

here = Path("scripts/gv07")


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify():
    reviews = read(here / "review.json")
    plan = selection(read(here / "accepted.json"))
    assert plan == read(root / "selected.json")
    rows = []
    results = {}
    for k, label in zip(
        cases, ["축하", "위로", "질문", "사과", "비교", "놀람"], strict=True
    ):
        d = root / k / "paired"
        r = read(d / "receipt.json")
        digest, vote, note = reviews[k]
        assert digest == r["review"] == sha(d / "review.mp4")
        assert tuple(r["order"]) == order_map()[k]
        assert plan[k]["intent"] == k
        sources = {}
        for m in "ABC":
            clip = plan[k][m]
            assert clip == r[m]["clip"] and sha(source(k, clip)) == r[m]["sha"]
            sources[m] = clip
        for m in ["A", "B", "C", "review"]:
            video = d / (m + ".mp4")
            pcm = subprocess.check_output(
                [ff, "-v", "error", "-i", str(video), "-map", "0:a", "-f", "s16le", "-"]
            )
            assert hashlib.sha256(pcm).hexdigest() == r["pcm"]
            cap = cv2.VideoCapture(str(video))
            assert cap.get(5) == 25 and sum(1 for _ in iter(cap.grab, False)) == 167
            cap.release()
        results[k] = r["order"][vote - 1] if vote else "X"
        rows.append(
            {
                "key": k,
                "label": label,
                "text": cases[k][0],
                "order": r["order"],
                "hash": digest,
                "note": note,
                "sources": sources,
            }
        )
    web.mkdir(exist_ok=True, parents=True)
    for k in cases:
        shutil.copyfile(root / k / "paired/review.mp4", web / (k + ".mp4"))
    (web / "index.json").write_text(json.dumps(rows))
    print(results)


if __name__ == "__main__":
    verify()
