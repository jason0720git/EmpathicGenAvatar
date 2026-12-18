import os
import subprocess
import sys
import time
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
lab = repo.parent / "tmp/sera-video-probe"
sys.path.insert(0, str(repo.parent / "ResearchHub"))
from research_ops import hub
from research_ops.store import exclusive

assert (lab / "sera.png").read_bytes() == (
    repo / "apps/web/public/sera-body/sera.png"
).read_bytes()
env = dict(
    os.environ,
    PYTHONPATH=str(lab / "local") + ";" + str(lab / "deps"),
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    CUDA_MODULE_LOADING="LAZY",
)
env["GENAVA_WAN_KEY"] = "gv06talk"
env["GENAVA_WAN_TEXT"] = (
    "固定镜头，真实摄影，全身始终完整。穿白衬衫黑裙的韩国咨询师正面温和说话，右手从裙边抬到腰前，手掌向上轻轻解释，停顿后自然放下，左手放松，双脚不动，面部自然，光线不变。"
)
hub.check_pause()
with exclusive(hub.BASE / "genava-study.lock"):
    start = time.perf_counter()
    if not (lab / "gv06talk-6611-576-113-18.mp4").exists():
        subprocess.run(
            [
                sys.executable,
                "-u",
                str(repo / "scripts/wan_body.py"),
                "576",
                "1024",
                "113",
                "18",
                "4.8",
                "gv06talk/6611/1",
            ],
            env=env,
            cwd=lab,
            check=True,
        )
        print("elapsed", time.perf_counter() - start)
