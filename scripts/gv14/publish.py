"""Local reviewed media only."""

import hashlib
import json
import shutil
from pathlib import Path

root = Path("artifacts/gv14")
dest = Path("apps/web/public/gv14/media")
reviewed = json.loads(Path("scripts/gv14/reviewed.json").read_bytes())
for k, sha in reviewed.items():
    if hashlib.sha256((root / (k + ".mp4")).read_bytes()).hexdigest() != sha:
        raise ValueError(k)
dest.mkdir(exist_ok=True, parents=True)
for k in reviewed:
    shutil.copyfile(root / (k + ".mp4"), dest / (k + ".mp4"))
shutil.copyfile(root / "plan.json", dest / "index.json")
