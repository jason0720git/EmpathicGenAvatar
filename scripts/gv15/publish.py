"""Local calibration assets, separate from archived studies."""

import json
import shutil
from pathlib import Path

dest = Path("apps/web/public/gv15/media")
dest.mkdir(parents=True, exist_ok=True)
for key in json.loads(Path("scripts/gv15/cases.json").read_bytes()):
    p = Path("artifacts/gv15") / key
    shutil.copyfile(p / "locked.mp4", dest / (key + ".mp4"))
    shutil.copyfile(p / "source.wav", dest / (key + ".wav"))
