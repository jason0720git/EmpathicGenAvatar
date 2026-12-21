"""GV08 neutral endpoints and sampled intermediate poses."""

import sys
from pathlib import Path

import cv2
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gv07"))
from bank import exclusive, hub, lab, repo, time, w

src = {
    "both": repo / "apps/web/public/sera-body/both.mp4",
    "one": next(lab.glob("studybeat4-*.mp4")),
    "open": next(lab.glob("studyexplain-*.mp4")),
}
src.update(
    {
        k: repo / "apps/web/public/sera-body" / (k + ".mp4")
        for k in ("idle", "heart", "welcome")
    }
)
src.update(
    {
        k: repo / "artifacts/gv07/bank" / (k + ".mp4")
        for k in ("beatB", "empathy", "beatA")
    }
)
out = repo / "artifacts/gv08/bank"
out.mkdir(parents=True, exist_ok=True)
retry = {
    "low": ("one", 23, "右手轻轻抬起一次又放下"),
    "fold": ("beatB", 20, "双手在腰前自然合拢再放下"),
    "offer": ("open", 30, "右手手掌朝上邀请对方说话"),
    "care": ("heart", 39, "右手轻轻放在胸口表示理解再放下"),
    "glad": ("welcome", 36, "双手温和地向外打开然后放下"),
    "turn": ("beatA", 15, "右手向前伸出一点然后放下"),
    "pause": ("both", 7, "双手在腰前小幅摆动然后放下"),
    "warm": ("empathy", 23, "右手温柔地抚胸然后放下"),
    "openlow": ("welcome", 20, "双手轻轻打开一下然后放下"),
    "explain": ("open", 23, "伸出右手做简短的解释手势然后放下"),
}
motion = "--motion" in sys.argv
if motion:
    retry = {
        "drift": ("one", 23, "轻轻抬起右手说话再放下"),
        "rest": ("beatB", 19, "双手在腰前自然相合然后放下"),
        "soft": ("one", 18, "右手在腰边小幅度摆动"),
        "listen": ("heart", 27, "右手缓慢移动到胸前然后放下"),
        "beat": ("beatA", 13, "轻柔地伸出右手表达重点再放下"),
    }


def encode(vae, key, i):
    cap = cv2.VideoCapture(str(src[key]))
    cap.set(1, max(0, i - 12) if motion else i)
    refs = []
    for _ in range(13 if motion and i else 1):
        ok, img = cap.read()
        assert ok
        ref = cv2.resize(img, (384, 672), interpolation=cv2.INTER_AREA)
        refs.append(torch.from_numpy(cv2.cvtColor(ref, cv2.COLOR_BGR2RGB)))
    cap.release()
    x = torch.stack(refs).permute(3, 0, 1, 2).cuda().float() / 127.5 - 1
    mean, std = w.stats(vae)
    return (
        vae.encode(x[None].expand(-1, -1, 13, -1, -1).contiguous().to(vae.dtype))
        .latent_dist.mode()
        .float()
        - mean
    ) / std


def main():
    w.prompts = {
        "negative": w.prompts["negative"],
        **{
            k: "固定镜头全身真实摄影，穿白衬衫黑色半裙的韩国咨询师自然说话，"
            + v[2]
            + "。手指放松，双脚始终不动，背景光线固定。"
            for k, v in retry.items()
        },
    }
    text = w.textcache()
    vae = w.locked(
        w.AutoencoderKLWan.from_pretrained(
            w.root / "vae", torch_dtype=w.dtype, local_files_only=True
        )
    ).cuda()
    refs = {k: encode(vae, *v[:2]) for k, v in retry.items()}
    neutral = encode(vae, "idle", 0)
    vae.cpu()
    w.clean()
    net = w.locked(
        w.WanTransformer3DModel.from_pretrained(
            w.root / "transformer", torch_dtype=w.dtype, local_files_only=True
        )
    ).cuda()
    for i, key in enumerate(retry):
        hub.check_pause()
        if (out / (key + "-contact.jpg")).is_file():
            continue
        start = time.time()
        print("START", i, key, start, flush=True)
        latent = w.sample(
            net,
            672,
            384,
            65,
            key,
            (8900 if motion else 8800) + i,
            neutral,
            text,
            16,
            4.5,
            True,
            poses=(
                {6: refs[key][:, :, :3], 7: refs[key]}
                if motion
                else {7 + i % 3: refs[key]}
            ),
        )
        w.render(vae, latent, str(out / key), 24)
        print("DONE", key, time.time() - start, flush=True)


if __name__ == "__main__":
    hub.check_pause()
    with exclusive(hub.BASE / "genava-study.lock"):
        main()
