"""Bounded GV11 replay. Start at repository root. No automatic promotion or extra study."""

import argparse
import subprocess
import sys
from datetime import datetime

from mine import Path, here, root
from publish import verify


def job(file, *args):
    path = here / (file + ".py") if "/" not in file else file
    with (root / (Path(path).stem + ".log")).open("a", encoding="utf8") as out:
        print(datetime.now(), args, file=out, flush=True)
        subprocess.run(
            [sys.executable, "-u", str(path), *args],
            check=True,
            stdout=out,
            stderr=subprocess.STDOUT,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Allow paid missing TTS, worker and sequential GPU generation",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="Regenerate comparisons after manual review of motions",
    )
    args = parser.parse_args()
    root.mkdir(parents=True, exist_ok=True)
    if args.generate:
        job("mine")
        job("scripts/gv07/voices.py", "--gv11")
        job("scripts/gv07/faces.py", "--gv11")
        job("common")
        job("generate")
        job("audit_bank")
        print("Inspect the contact sheets before using --render.")
        sys.exit(0)
    if args.render:
        job("contact")
        job("compose", "old", "raw", "fixed", "firstpass", "flow", "wide", "final")
    job("compare")
    verify()
    print(
        "Verified local measurements. Publication still requires the recorded decision."
    )
