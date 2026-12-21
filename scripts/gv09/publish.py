"""DEMO research page. No recordings or generated media are checked in."""

import hashlib
import json
import shutil
from pathlib import Path

from capture import root

web = Path("apps/web/public/gv09/media")
pins = json.loads(Path(__file__).with_name("review.json").read_bytes())
for k, count in (("step", 4), ("shift", 3)):
    d = root / k
    receipt = json.loads((d / "receipt.json").read_bytes())
    if (
        len(receipt["order"]) != count
        or pins[k] != hashlib.sha256((d / "review.mp4").read_bytes()).hexdigest()
    ):
        raise ValueError("Review the new comparison before publication")
web.mkdir(exist_ok=True, parents=True)
for k in pins:
    shutil.copyfile(root / k / "review.mp4", web / (k + ".mp4"))
