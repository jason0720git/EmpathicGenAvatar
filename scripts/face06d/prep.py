import sys, json, shutil
from pathlib import Path

sys.path.insert(0, "scripts/face05")
from tune import correct

p = Path("artifacts/face06d")
p.mkdir(exist_ok=True)
for s in ["sad1", "joy1", "doubt1"]:
    shutil.copy(Path("artifacts/face06") / (s + ".wav"), p)
    x = json.loads(Path(f"artifacts/face04/{s}-fit/ok.json").read_bytes())["track"]
    (p / (s + ".json")).write_text(
        json.dumps(correct(x, "H05", s, depth=0.24).tolist())
    )
for s in ["sad1", "joy1"]:
    shutil.copy(Path(f"artifacts/face06c/Long-{s}.mp4"), p)
