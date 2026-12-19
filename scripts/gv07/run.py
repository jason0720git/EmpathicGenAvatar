"""DEMO replay. Never promote, never advance to a new study."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

here = Path("scripts/gv07")
root = Path("artifacts/gv07")
root.mkdir(exist_ok=True, parents=True)
p = argparse.ArgumentParser()
p.add_argument(
    "--generate",
    action="store_true",
    help="Allow missing paid TTS and sequential model jobs in the DEMO environment",
)
p.add_argument("--render", action="store_true")
args = p.parse_args()


def run(name):
    with (root / "run.log").open("a", encoding="utf8") as log:
        print(datetime.now(), name, flush=True, file=log)
        subprocess.run(
            [sys.executable, "-u", str(here / (name + ".py"))],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


if args.generate:
    for name in ("voices", "faces", "mouth", "emage", "generate", "bank", "refine"):
        run(name)
run("measure")
clips = {
    p.stem: hashlib.sha256(p.read_bytes()).hexdigest()
    for p in (root / "bank").glob("*.mp4")
}
if len(clips) != 44 or clips != json.loads((here / "bank-sha.json").read_bytes()):
    sys.exit(
        "Changed candidates. Review contact sheets and revise the bank before rendering."
    )
if args.render:
    run("render")
run("verify")
