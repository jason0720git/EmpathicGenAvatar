"""Experimental MegaAvatar adapter for the existing local Diffusers Wan runtime."""

import json
import os
import sys
import time
import wave
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
out = repo / "artifacts/gv06"
case = os.getenv("GV07_CASE")
if case and case not in json.loads((repo / "scripts/gv07/cases.json").read_bytes()):
    raise ValueError("unknown case")
take = repo / "artifacts/gv07" / case if case else out
capture = os.getenv("GV09_RUN")
if capture:
    if capture not in {
        "shift-fixed",
        "shift-real",
        "step-fixed",
        "step-real",
        "shift-corrected",
        "step-corrected",
    }:
        raise ValueError("unknown capture")
    take = repo / "artifacts/gv09" / capture
study11 = os.getenv("GV11_CLIP")
if study11:
    folder = repo / "scripts/gv11"
    if (
        study11 not in json.loads((folder / "motions.json").read_bytes())
        or capture
        or case
    ):
        raise ValueError("invalid GV11 request")
    take = repo / "artifacts/gv11/bank" / study11
lab = repo.parent / "tmp/sera-video-probe"
sys.path[:0] = [
    str(lab / "local"),
    str(lab / "deps"),
    str(repo / "scripts"),
    str(out / "mega/megaavatar/models"),
]
os.chdir(lab)
os.environ.update(
    GENAVA_WAN_KEY="gv06talk",
    GENAVA_WAN_TEXT="固定镜头全身实拍。白衬衫黑裙的韩国咨询师温和地说话，双手在腰前自然解释，双脚不动。",
    HF_HUB_OFFLINE="1",
)
if capture or study11:
    os.environ["GENAVA_WAN_TEXT"] = (
        "固定镜头全身实拍。白衬衫黑裙黑色高跟鞋的韩国咨询师自然地说话，双手自然做手势，身体重心轻轻变化，双腿完整可见，地面不动。"
    )
import numpy as np
import torch
import wan_body as w
from audio_adapter import WanAudioAdapterTI2V, split_tensor_with_padding
from motion_encoder import MotionEncoder
from safetensors import safe_open
from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2Model


def translate(key):
    for a, b in [
        ("head.head", "proj_out"),
        ("head.modulation", "scale_shift_table"),
        ("text_embedding.0", "condition_embedder.text_embedder.linear_1"),
        ("text_embedding.2", "condition_embedder.text_embedder.linear_2"),
        ("time_embedding.0", "condition_embedder.time_embedder.linear_1"),
        ("time_embedding.2", "condition_embedder.time_embedder.linear_2"),
        ("time_projection.1", "condition_embedder.time_proj"),
        (".modulation", ".scale_shift_table"),
        (".norm3.", ".norm2."),
        (".self_attn.", ".attn1."),
        (".cross_attn.", ".attn2."),
        (".ffn.0.", ".ffn.net.0.proj."),
        (".ffn.2.", ".ffn.net.2."),
        (".q.", ".to_q."),
        (".k.", ".to_k."),
        (".v.", ".to_v."),
        (".o.", ".to_out.0."),
    ]:
        key = key.replace(a, b)
    return key


def modules():
    with torch.device("meta"):
        net = w.WanTransformer3DModel.from_config(
            w.WanTransformer3DModel.load_config("wan/transformer")
        )
        return {
            "dit": net,
            "unianimate_adapter": MotionEncoder(),
            "audio_adapter": WanAudioAdapterTI2V(),
        }


def header():
    with (out / "mega.safetensors").open("rb") as f:
        spec = json.loads(f.read(int.from_bytes(f.read(8), "little")))
    for prefix, mod in modules().items():
        shapes = {
            translate(k.split(".", 1)[1])
            if prefix == "dit"
            else k.split(".", 1)[1]: tuple(v["shape"])
            for k, v in spec.items()
            if k.startswith(prefix + ".")
        }
        stock = {k: tuple(v.shape) for k, v in mod.state_dict().items()}
        stock.pop("audio_scale", None)
        print(
            prefix,
            len(stock),
            len(shapes),
            list(set(shapes.items()) ^ set(stock.items()))[:6],
        )
        assert stock == shapes


def load():
    models = modules()
    with safe_open(out / "mega.safetensors", framework="pt", device="cpu") as f:
        for prefix, mod in models.items():
            state = {}
            for key in f.keys():  # noqa: SIM118 - safetensors reader
                if key.startswith(prefix + "."):
                    k = key.split(".", 1)[1]
                    state[translate(k) if prefix == "dit" else k] = f.get_tensor(key)
            if prefix == "audio_adapter":
                state["audio_scale"] = torch.tensor(1.0)
            mod.load_state_dict(state, strict=True, assign=True)
            mod.eval().requires_grad_(False)
    return models.values()


def audio():
    path = out / "wav2vec"
    with wave.open(
        str(
            take / "voice.wav"
            if case or capture or study11
            else repo / "artifacts/gv04/exact.wav"
        )
    ) as f:
        raw = (
            np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32)
            / 32768
        )
    x = np.pad(raw, (0, round(113 * 16000 / 24) - len(raw)))
    inp = Wav2Vec2FeatureExtractor.from_pretrained(path)(
        x, sampling_rate=16000, return_tensors="pt"
    ).input_values
    return Wav2Vec2Model.from_pretrained(path).eval()(inp).last_hidden_state


if __name__ == "__main__":
    header()
    if "--check" in sys.argv:
        print(audio().shape)


def infer():
    start = time.perf_counter()
    if "--front" in sys.argv:
        w.prompts["gv06talk"] += (
            " 她双臂弯曲，双手在身体前方肚脐高度轻松做出讲解手势，两只手掌始终清楚可见。"
        )
    text = w.textcache()
    vae = w.locked(
        w.AutoencoderKLWan.from_pretrained(
            w.root / "vae", torch_dtype=w.dtype, local_files_only=True
        )
    )
    z = w.encode(vae, 672, 384)[:, :, :1]
    if "--matched" in sys.argv:
        img = (
            w.Image.open(take / "matched.png")
            .convert("RGB")
            .resize((384, 672), w.Image.Resampling.LANCZOS)
        )
        px = (
            torch.tensor(np.asarray(img).copy(), device="cuda").float().permute(2, 0, 1)
            / 127.5
            - 1
        )
        vae.cuda()
        mean, std = w.stats(vae)
        z = (
            vae.encode(
                px[None, :, None].expand(-1, -1, 13, -1, -1).contiguous().to(w.dtype)
            )
            .latent_dist.mode()
            .float()[:, :, :1]
            - mean
        ) / std
        vae.cpu()
        w.clean()
    features = audio()
    net, pose, adapter = load()
    guide = (
        torch.from_numpy(
            np.load(
                take
                / (
                    "matched-guide.npy"
                    if "--matched" in sys.argv
                    else "front-guide.npy"
                    if "--front" in sys.argv
                    else "dense-guide.npy"
                    if "--volume" in sys.argv
                    else "guide.npy"
                )
            )
        )
        .permute(0, 3, 1, 2)
        .to("cuda", w.dtype)
        / 255
    )
    if "--fixed" in sys.argv:
        guide = guide[:1].expand_as(guide)
    pose.to("cuda", w.dtype)
    ref = pose.encode_reference_pose(guide[:1])
    z = z + ref
    tok = pose.encode_dwpose_video(guide[1:].transpose(0, 1).unsqueeze(0))
    tok = torch.cat([torch.zeros_like(tok[:, :252]), tok], dim=1)
    assert tok.shape == (1, 30 * 252, 3072)
    pose.cpu()
    del pose, guide
    w.clean()
    net.rope = type(net.rope)(128, (1, 2, 2), net.config.rope_max_seq_len)
    net.cuda()
    adapter.to("cuda", w.dtype)
    f = adapter.encode_audio(features.to("cuda", w.dtype))
    ratio = f.size(1) / 113
    half = round(ratio * 2)
    centers = [round((0 if c == 0 else (c - 1) * 4 + 2.5) * ratio) for c in range(29)]
    win, _ = split_tensor_with_padding(
        f, [[c - half, c + half] for c in centers], expand_length=4
    )
    win = torch.cat([torch.zeros_like(win[:, :1]), win], dim=1)
    if "--muted" in sys.argv:
        win.zero_()

    def add_pose(module, args, y):
        return y + tok.transpose(1, 2).reshape_as(y)

    net.patch_embedding.register_forward_hook(add_pose)

    # Audio uses the normalized text cross-attention query before output projection.
    def attach(attn, block):
        def query(module, args, y):
            attn.residual6 = block(y, win, latents_num_frames=30)

        def combine(module, args):
            return (args[0] + attn.residual6,)

        attn.norm_q.register_forward_hook(query)
        attn.to_out[0].register_forward_pre_hook(combine)

    for layer, block in zip(net.blocks, adapter.audio_blocks, strict=True):
        attach(layer.attn2, block)
    print("ready", w.mem(), flush=True)
    # 117 slots at input length = one prepended VAE reference + 113 driven frames.
    latent = w.sample(
        net, 672, 384, 117, "gv06talk", 6611, z, text, 14 if study11 else 18, 4.8, False
    )
    net.cpu()
    adapter.cpu()
    w.clean()
    tag = (
        "muted"
        if "--muted" in sys.argv
        else "fixed"
        if "--fixed" in sys.argv
        else "direct"
    )
    if "--volume" in sys.argv:
        tag = "volume"
    if "--front" in sys.argv:
        tag = "front"
    if "--matched" in sys.argv:
        tag = "matched"
    w.render(vae, latent[:, :, 1:], str(take / tag), 24)
    print("total seconds", time.perf_counter() - start, flush=True)


if __name__ == "__main__" and "--check" not in sys.argv:
    sys.path.insert(0, str(repo.parent / "ResearchHub"))
    from research_ops import hub
    from research_ops.store import exclusive

    hub.check_pause()
    with exclusive(hub.BASE / "genava-study.lock"):
        infer()
