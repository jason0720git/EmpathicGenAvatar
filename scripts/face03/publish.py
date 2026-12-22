"""Encode only complete pairs and build the local playback catalogue."""

import json
import os
import sys
import time

from pair import measure, web
from render import cases, dest, guard, root

os.chdir(root)
sys.path.insert(0, str(root / "scripts/face01"))
from measure import detector


def publish(keys):
    guard()
    rows = {}
    labels = json.loads((root / "scripts/face01/labels.json").read_bytes())
    with detector() as model:
        for key in keys:
            folder = dest / (key + "-fit")
            deadline = time.monotonic() + 240
            while (
                not (folder / "ok.json").exists()
                or len(list(folder.glob("*.jpg"))) != 167
            ):
                if time.monotonic() > deadline:
                    raise TimeoutError(key)
                time.sleep(2)
            rows[key] = {
                "text": cases[key][0],
                "exp": json.loads((folder / "ok.json").read_bytes())["exp"],
            }
            for variant in (
                ["fit", "wide"] if key in ("joy0", "sad0", "shock0") else ["fit"]
            ):
                name = key + "-" + variant
                metric = dest / (name + ".json")
                if not metric.exists() or not (web / (name + ".mp4")).exists():
                    measure(key, variant, model)
                rows[key][variant] = json.loads(metric.read_bytes())
            temp = web / "index.tmp"
            temp.write_text(json.dumps({"rows": rows, "labels": labels}))
            temp.replace(web / "index.json")
            print("ready", key, flush=True)


if __name__ == "__main__":
    publish(sorted(cases, key=lambda x: x[-1]))
