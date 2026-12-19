"""7-2b. Regenerate using intermediate arm positions from verified earlier takes."""

import cv2
import torch
from bank import exclusive, hub, lab, out, repo, time, w

src = {
    "both": repo / "apps/web/public/sera-body/both.mp4",
    "one": next(lab.glob("studybeat4-*.mp4")),
    "open": next(lab.glob("studyexplain-*.mp4")),
}
retry = {
    "beatA": ("one", 23, "右手在腰部前方轻轻抬起又放下，动作很小"),
    "beatB": ("both", 8, "双手在肚脐前方自然说话，双手轻轻向外打开一点"),
    "beatC": ("open", 17, "右手从腰际轻轻靠近身体再伸出一点，动作自然"),
    "beatD": ("both", 55, "两只手轻微交替打一次节拍，手肘靠近身体"),
    "beatE": ("one", 28, "手腕自然转动一下，右手在腰前轻轻上下移动"),
    "beatF": ("both", 10, "双掌轻轻向下，一次小幅度自然的说话手势"),
    "congrats": ("both", 12, "微笑点头，双手在胸前轻轻打开表示祝贺"),
    "empathy": ("one", 24, "右手缓慢移近自己的胸前，温柔地点头"),
    "invite": ("open", 19, "右手弯曲，掌心朝上向对方轻轻伸出，等待回应"),
    "apology": ("both", 7, "双手轻轻合在身前，低头表达歉意"),
    "either": ("both", 15, "肘部靠近腰侧，两只手掌先后向两侧平摊，比较两个选择"),
    "amazed": ("both", 13, "双掌在胸前略抬起，惊喜地微笑"),
}


def encode(vae, key, i):
    cap = cv2.VideoCapture(str(src[key]))
    cap.set(1, i)
    ok, img = cap.read()
    cap.release()
    assert ok
    ref = cv2.resize(img, (384, 672), interpolation=cv2.INTER_AREA)
    x = (
        torch.from_numpy(cv2.cvtColor(ref, cv2.COLOR_BGR2RGB))
        .permute(2, 0, 1)
        .cuda()
        .float()
        / 127.5
        - 1
    )
    mean, std = w.stats(vae)
    return (
        vae.encode(
            x[None, :, None].expand(-1, -1, 13, -1, -1).contiguous().to(vae.dtype)
        )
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
            net, 672, 384, 65, key, 7900 + i, refs[key], text, 16, 4.5, True
        )
        w.render(vae, latent, str(out / key), 24)
        print("DONE", key, time.time() - start, flush=True)


if __name__ == "__main__":
    hub.check_pause()
    with exclusive(hub.BASE / "genava-study.lock"):
        main()
