"""Keep study media local. Reject stale pairings and changed reviews."""

import hashlib
import json
import shutil

from mine import Path, cases, here, root
from policy import route


def verify():
    plan = json.loads((root / "plan.json").read_bytes())
    bank = json.loads((here / "bank.json").read_bytes())
    pins = json.loads((here / "review.json").read_bytes())
    if len(plan) != len(cases):
        raise ValueError("Missing chapter")
    for i, (p, key) in enumerate(zip(plan, cases, strict=True)):
        row = route(cases[key][0], bank, plan[:i])
        if p["key"] != key or any(p[k] != v for k, v in row.items()):
            raise ValueError("Stale plan")
        p["text"] = cases[key][0]
    audio = set()
    summaries = {}
    for name, digest in pins.items():
        if hashlib.sha256((root / (name + ".mp4")).read_bytes()).hexdigest() != digest:
            raise ValueError("New media requires direct review")
        if name == "step":
            continue
        stats = json.loads((root / (name + ".json")).read_bytes())
        if stats["sha"] != digest or stats["frames"] != sum(x["count"] for x in plan):
            raise ValueError("Unverified comparison")
        audio.add(stats["audio"])
        summaries[name] = {k: stats[k] for k in ("all", "dev", "check")}
    if len(audio) != 1 or len(summaries) != 7:
        raise ValueError("Incomplete comparison")
    (root / "summary.json").write_text(json.dumps(summaries, indent=2))
    return plan


if __name__ == "__main__":
    plan = verify()
    web = Path("apps/web/public/gv11/media")
    web.mkdir(exist_ok=True, parents=True)
    for k in ("old", "raw", "fixed", "final", "step"):
        shutil.copyfile(root / (k + ".mp4"), web / (k + ".mp4"))
    (web / "index.json").write_text(json.dumps(plan))
