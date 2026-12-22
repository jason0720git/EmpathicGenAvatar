"""Sample the real renderer. No interpolation between measured images."""

import json
import subprocess
from pathlib import Path

root = Path("artifacts/face01")
channels = [
    "brow_inner_up",
    "brow_outer_up_left",
    "brow_outer_up_right",
    "brow_down",
    "brow_compress",
    "eye_wide",
    "eye_squint",
    "cheek_squint",
    "mouth_smile",
    "mouth_frown",
    "mouth_dimple",
    "closure",
    "x",
    "y",
    "yaw_deg",
    "pitch_deg",
    "roll_deg",
]
limits = {"yaw_deg": 12, "pitch_deg": 10, "roll_deg": 6, "x": 1, "y": 1}


def target(k, u):
    if k == "closure":
        return {k: u}
    return {
        "gaze" if k in ("x", "y") else "head" if k in limits else "muscles": {
            k: u * limits.get(k, 1)
        }
    }


def design():
    rows = {}
    for mode in ("classic", "cog"):
        rows[mode + "-zero"] = {"cog": mode == "cog"}
        for k in channels:
            for i in range(-8 if k in limits else 1, 9):
                if mode == "classic" and i % 4:
                    continue
                rows[f"{mode}-{k}_{i}"] = dict(target(k, i / 8), cog=mode == "cog")
        rows[mode + "-return"] = {"cog": mode == "cog"}
    return rows


script = """
from pathlib import Path
import os,httpx
d=Path('/data/test-audio/face01/probe')
d.mkdir(exist_ok=True,parents=True)
with httpx.Client(timeout=200,headers={'X-Worker-Token':os.environ['WORKER_SHARED_TOKEN']}) as c:
 for k,v in rows.items():
  f=d/(k+'.jpg')
  if f.exists():continue
  r=c.post(os.environ['TRT10_AVATAR_RENDERER_URL']+'/v1/avatars/rig',json=dict(avatar_id='gv07-sera',source_path='/data/uploads/default-sera-counselor.png',target=v))
  if r.status_code!=200:raise ValueError(r.status_code,r.text[:180])
  f.write_bytes(r.content)
  if k=='cog-zero':(d/'profile.json').write_text(r.headers.get('X-Sera-Calibration','{}'))
"""
if __name__ == "__main__":
    rows = design()
    (root / "targets.json").write_text(json.dumps(rows))
    api = "empathic-avatar-api-1"
    subprocess.run(
        ["docker", "exec", "-i", api, "python", "-"],
        input=("rows=" + repr(rows) + "\n" + script).encode(),
        check=True,
    )
    (root / "probe").mkdir(exist_ok=True)
    subprocess.run(
        ["docker", "cp", api + ":/data/test-audio/face01/probe/.", str(root / "probe")],
        check=True,
    )
    print(len(rows))
