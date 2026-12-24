from pathlib import Path
import json, shutil, sys

sys.path.insert(0, "scripts/face05")
from tune import correct

p = Path("artifacts/face06e")
p.mkdir(exist_ok=True)
for s in ("sad1", "joy1", "doubt1", "long"):
    d = Path("artifacts/face04" if s == "long" else "artifacts/face06d")
    shutil.copy(d / (s + ".wav"), p)
    if s == "long":
        x = json.loads((d / "long-fit/ok.json").read_bytes())["track"]
        (p / "long.json").write_text(
            json.dumps(correct(x, "H05", s, depth=0.24).tolist())
        )
        shutil.copy(d / "long.json", p / "plan.json")
    else:
        shutil.copy(d / (s + ".json"), p)
