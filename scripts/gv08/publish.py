"""Publish only locally reviewed video bytes to the experimental page."""

import hashlib
import json
import shutil
from pathlib import Path

from compose import here, path_for, plan, r, root

web = Path("apps/web/public/gv08/media")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish():
    selected = plan(r.cases, json.loads((here / "bank.json").read_bytes()))
    reviews = json.loads((here / "review.json").read_bytes())
    rows = []
    for k, label in zip(
        r.cases, ["축하", "위로", "질문", "사과", "비교", "놀람"], strict=True
    ):
        d = root / k
        rec = json.loads((d / "receipt.json").read_bytes())
        digest, note = reviews[k]
        ctrl = json.loads((r.root / k / "paired/receipt.json").read_bytes())
        if (
            digest != sha(d / "review.mp4")
            or digest != rec["review"]
            or rec["pcm"] != ctrl["pcm"]
        ):
            raise ValueError("Changed video or audio. Review again.")
        if rec["route"] != selected[k] or rec["C"]["sha"] != sha(
            path_for(selected[k]["clip"])
        ):
            raise ValueError("Changed selection")
        sources = {m: rec[m]["clip"] for m in "ABC"}
        sources["C"] = selected[k]["method"] + " · " + sources["C"]
        rows.append(
            {
                "key": k,
                "label": label,
                "order": rec["order"],
                "text": r.cases[k][0],
                "hash": digest,
                "note": note,
                "sources": sources,
            }
        )
    web.mkdir(exist_ok=True, parents=True)
    for k in selected:
        shutil.copyfile(root / k / "review.mp4", web / (k + ".mp4"))
    (web / "index.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    publish()
