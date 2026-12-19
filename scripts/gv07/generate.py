import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2

root = Path("artifacts/gv07")
for k in json.loads(Path("scripts/gv07/cases.json").read_bytes()):
    dest = root / k
    env = dict(os.environ, GV07_CASE=k)
    if (dest / "verified-c.json").is_file():
        continue
    start = time.time()
    print(k, start, flush=True)
    for cmd in [["guide.py"], ["mega_probe.py", "--front", "--matched"]]:
        subprocess.run(
            [sys.executable, "-u", "scripts/gesture_lab/" + cmd[0], *cmd[1:]],
            env=env,
            check=True,
        )
    cap = cv2.VideoCapture(str(dest / "matched.mp4"))
    assert sum(1 for _ in iter(cap.grab, False)) == 113
    cap.release()
    (dest / "verified-c.json").write_text(
        json.dumps({"case": k, "frames": 113, "elapsed": time.time() - start})
    )
