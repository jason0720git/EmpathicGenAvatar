"""Run the local, finite GenAva body-v1 candidate queue, with no deployment."""

from pathlib import Path
import json
import os
import sys
import subprocess
import time
import hashlib
import urllib.request
import shutil
import numpy as np
import cv2

root = Path(__file__).resolve().parents[1]
lab = root.parent / "tmp/sera-video-probe"
out = root / "artifacts/body-v1"
sys.path.insert(0, str(root.parent / "ResearchHub"))
from research_ops import hub
from research_ops.store import exclusive

tasks = {
    "soft1": "右手在腰旁小幅度自然抬起，手指放松，随语气轻轻动一下",
    "soft2": "左手在腰间放松地轻轻向前移动一点，像自然聊天，手腕柔和",
    "soft3": "两只手在腰间小幅度交替轻轻摆动，动作含蓄缓慢",
    "agree": "微微点头，右手掌心向下轻轻落一下表示同意",
    "contrast": "先左手后右手掌心向上，轻柔地比较两个选择",
    "comfort": "右手在腰前缓慢掌心朝下轻轻安抚",
    "ask": "左手掌心向上微微伸出，像是在温柔地询问",
    "greet": "抬起右手在肩膀旁轻轻挥手一次欢迎",
    "finish": "双手自然靠拢到腰前，像总结谈话",
    "sorry": "双手轻放身前，小幅度鞠躬表示歉意",
    "explain": "右手掌心朝上向身旁伸出一点解释方向",
}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def speech():
    import wave
    import io

    with wave.open(
        io.BytesIO(
            urllib.request.urlopen(
                "http://127.0.0.1:4173/api/test-audio", timeout=10
            ).read()
        )
    ) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        raw = w.readframes(w.getnframes())
    arrays = []
    times = []
    for data in (raw, bytes(len(raw)), np.frombuffer(raw, "<i2")[::-1].tobytes(), raw):
        req = urllib.request.Request(
            "http://127.0.0.1:8766/motion",
            data,
            {
                "Origin": "http://localhost:4173",
                "Content-Type": "application/octet-stream",
            },
        )
        t = time.monotonic()
        res = json.load(urllib.request.urlopen(req, timeout=15))
        times.append(round(time.monotonic() - t, 4))
        a = np.array(res["poses"])
        assert (
            res["fps"] == 25
            and a.shape == ((len(raw) + 1279) // 1280, 66)
            and np.isfinite(a).all()
        )
        arrays.append(a)
    np.save(out / "motion.npy", arrays)
    return dict(
        frames=len(a),
        seconds=times,
        pcm=hashlib.sha256(raw).hexdigest(),
        arm_rms=[
            float(np.sqrt(np.mean((arrays[0][:, 48:] - b[:, 48:]) ** 2)))
            for b in arrays[1:]
        ],
    )


retries = {
    "beat1": "右臂从身体右侧抬起，右手清晰移动到白衬衫下摆前，掌心侧向，手腕轻轻向下打一个节拍，再缓慢放下",
    "beat2": "她的左手从大腿外侧抬起到腰带前方，左肘弯曲九十度，手指自然并拢，轻轻向前推一下，然后缓缓收回",
    "beat3": "说话时两只手离开两侧移动到肚脐前，双肘自然弯曲，双手一前一后轻微起伏，再轻轻放下",
    "beat4": "说话时右手从裙侧抬起到腰部，手腕转动，掌心半向上，右手轻轻向外移十厘米再收回",
}


def run(refine=False):
    global out
    if refine:
        out = root / "artifacts/body-v1-refine"
    queue = retries if refine else tasks
    out.mkdir(parents=True, exist_ok=True)
    assert digest(lab / "sera.png") == digest(
        root / "apps/web/public/sera-body/sera.png"
    )
    state = dict(
        project="genava-video",
        protocol="body-v1",
        started=time.time(),
        queue=list(queue),
        clips={},
        decision="hold",
    )

    def save():
        temp = out / "status.tmp"
        temp.write_text(json.dumps(state), encoding="utf8")
        temp.replace(out / "status.json")

    hub.check_pause()
    with exclusive(hub.BASE / "genava-study.lock"):
        if (out / "status.json").exists() and json.loads(
            (out / "status.json").read_text()
        ).get("ended"):
            raise RuntimeError(
                "Completed queue. Review its evidence instead of retiming it."
            )
        save()
        state["speech"] = speech()
        save()
        env = dict(
            os.environ,
            PYTHONPATH=str(lab / "local") + ";" + str(lab / "deps"),
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            CUDA_MODULE_LOADING="LAZY",
        )
        python = shutil.which("python")
        for i, (key, prompt) in enumerate(queue.items()):
            hub.check_pause()
            state["active"] = key
            save()
            seed = (5400 if refine else 4300) + i
            name = "study" + key
            text = (
                "固定机位全身实拍，白衬衫黑色及膝裙职业女性正面温柔自然交谈。"
                + prompt
                + "。然后双手自然垂回两侧。双脚始终不动，全身完整入镜，光线恒定，真实摄影。"
            )
            driver = root / "scripts/wan_body.py"
            env["GENAVA_WAN_KEY"] = name
            env["GENAVA_WAN_TEXT"] = text
            p = lab / f"{name}-{seed}-576-81-18.mp4"
            if not p.exists():
                subprocess.run(
                    [
                        python,
                        "-u",
                        str(driver),
                        "576",
                        "1024",
                        "81",
                        "18",
                        "4.8",
                        f"{name}/{seed}/1",
                    ],
                    env=env,
                    cwd=lab,
                    check=True,
                )
            cap = cv2.VideoCapture(str(p))
            frames = []
            while True:
                ok, b = cap.read()
                if not ok:
                    break
                assert b.shape == (1024, 576, 3)
                frames.append(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY))
            cap.release()
            assert len(frames) == 81
            delta = np.abs(np.array(frames, dtype=np.float32) - frames[0])
            state["clips"][key] = dict(
                sha=digest(p),
                frames=len(frames),
                arms=float(delta[:, 200:600].mean((1, 2)).max()),
                feet=float(delta[:, 900:].mean((1, 2)).max()),
            )
            save()
        state.update(active=None, ended=time.time())
        save()


if __name__ == "__main__":
    run("--refine" in sys.argv)
