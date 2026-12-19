"""Build the finite 7-2 candidate bank. One process, one GPU, resumable takes."""

import json
import os
import sys
import time
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
lab = repo.parent / "tmp/sera-video-probe"
out = repo / "artifacts/gv07/bank"
out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [
    str(lab / "local"),
    str(lab / "deps"),
    str(repo / "scripts"),
    str(repo.parent / "ResearchHub"),
]
os.chdir(lab)
os.environ.update(GENAVA_WAN_KEY="temp", GENAVA_WAN_TEXT="", HF_HUB_OFFLINE="1")
import wan_body as w
from research_ops import hub
from research_ops.store import exclusive

tasks = {
    "small": [
        "右手从裙侧抬到腰部，手腕转动，掌心半向上，右手轻轻向外移十厘米再收回",
        "左肘弯曲，左手轻抬到腰下，手心向内，放下",
        "右手指尖在身前腰部轻轻向前打一个小节拍",
        "双肘靠近身体，双手在腰部前方简短地打开",
        "右手抬至肚脐下方轻轻转动一次手掌",
        "左手向前轻轻划一小段弧，肘部贴近腰侧",
        "右手自然弯曲，手心向下轻轻压一次",
        "双臂稍稍弯曲，双手在裙子前短暂靠近再分开",
    ],
    "joy": [
        "温柔地微笑，双手抬到胸下轻轻拍一次手表示祝贺",
        "微笑着在腰部向对方打开双手表示祝贺",
        "双手轻轻抬起手心向上，开心地点头",
        "微笑着右手在腰侧轻握小拳为人加油",
    ],
    "comfort": [
        "右手抬到腰部掌心向下缓慢轻压，安慰对方",
        "身体微微前倾，双手在腹前轻叠，温柔点头",
        "右手放在自己的心口片刻表达理解",
        "左手在腰前柔和地向对方伸出表示关心",
    ],
    "ask": [
        "右手弯曲，掌心朝上向对方轻轻伸出，等待回答",
        "左肘弯曲，手心向上抬至腰间，头微侧提问",
        "双手手心向上在腰前轻轻打开询问",
        "右手掌向上抬到腰部轻停，示意对方说话",
    ],
    "sorry": [
        "双手在小腹前交叠，低头微微鞠躬道歉",
        "双手在身体前方放松地合拢，诚恳点头",
        "低头，右手放在胸前表达歉意",
        "双手保持下垂，肩膀稍向前，低头道歉",
    ],
    "compare": [
        "双手弯曲到腰部，先右后左打开手掌比较两个选项",
        "右手在腰部示意一侧，再向另一侧移动",
        "两只手掌朝上平摊在腰部两侧，表示两种选择",
        "左手举到腰侧，随后右手举到腰侧比较",
    ],
    "surprise": [
        "惊喜地轻轻抬起双手到胸前",
        "微微睁大眼睛，右手抬到胸前表示惊讶",
        "高兴地双肘微弯，双手在腰际摊开",
        "左手轻轻放在胸口，肩膀微微上提，惊喜微笑",
    ],
}
queue = {
    f"{k}{i}": s
    for i in range(8)
    for k, v in tasks.items()
    if i < len(v)
    for s in [v[i]]
}


def main():
    assert (lab / "sera.png").read_bytes() == (
        repo / "apps/web/public/sera-body/sera.png"
    ).read_bytes()
    w.prompts = {
        "negative": w.prompts["negative"],
        **{
            k: "固定镜头全身实拍，穿白衬衫黑裙的韩国女咨询师正面温和交谈，"
            + s
            + "。动作克制，然后双臂自然垂回两侧，双脚不移动，全身完整入镜。"
            for k, s in queue.items()
        },
    }
    (out / "spec.json").write_text(
        json.dumps(queue, ensure_ascii=False), encoding="utf8"
    )
    text = w.textcache()
    vae = w.locked(
        w.AutoencoderKLWan.from_pretrained(
            w.root / "vae", torch_dtype=w.dtype, local_files_only=True
        )
    )
    z = w.encode(vae, 512, 288)
    net = w.locked(
        w.WanTransformer3DModel.from_pretrained(
            w.root / "transformer", torch_dtype=w.dtype, local_files_only=True
        )
    ).cuda()
    for i, key in enumerate(queue):
        hub.check_pause()
        dest = out / key
        if (
            dest.with_suffix(".mp4").is_file()
            and (out / (key + "-contact.jpg")).is_file()
        ):
            continue
        start = time.time()
        print("START", i, key, start, flush=True)
        latent = w.sample(net, 512, 288, 65, key, 7710 + i, z, text, 12, 4.8, True)
        w.render(vae, latent, str(dest), 24)
        print("DONE", key, time.time() - start, flush=True)


if __name__ == "__main__":
    hub.check_pause()
    with exclusive(hub.BASE / "genava-study.lock"):
        main()
