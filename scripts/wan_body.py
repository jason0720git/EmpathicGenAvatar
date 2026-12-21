from pathlib import Path
from time import perf_counter as now
import os
import sys
import time
import json
import gc
import hashlib
import subprocess
import numpy as np
from PIL import Image
import torch
import imageio_ffmpeg
from safetensors.torch import save_file, load_file
from transformers import UMT5EncoderModel, T5TokenizerFast
from diffusers import WanTransformer3DModel, AutoencoderKLWan, UniPCMultistepScheduler

torch.set_grad_enabled(False)
torch.cuda.set_per_process_memory_fraction(
    14.65 * 2**30 / torch.cuda.get_device_properties(0).total_memory
)
torch.set_num_threads(8)
device = "cuda"
dtype = torch.bfloat16
root = Path("wan")
manifest = json.load(open("manifest.json"))


def waitmodel(name):
    files = [
        root / item["rfilename"]
        for item in manifest["siblings"]
        if item["rfilename"].startswith(name + "/")
        and item["rfilename"].endswith(".safetensors")
    ]
    assert files
    print("Checking", name, time.ctime())
    if not all(x.exists() for x in files):
        raise FileNotFoundError(name)
    print("Verified files available", name, time.ctime())


def mem():
    torch.cuda.synchronize()
    return tuple(
        round(get() / 2**30, 2)
        for get in (
            torch.cuda.memory_allocated,
            torch.cuda.max_memory_allocated,
            torch.cuda.max_memory_reserved,
        )
    )


def clean():
    gc.collect()
    torch.cuda.empty_cache()
    print("GPU used, peak, reserved GiB", mem())


prompts = {
    os.environ["GENAVA_WAN_KEY"]: os.environ["GENAVA_WAN_TEXT"],
    "negative": "伸出一根手指，手指指向，捏手指，握拳，手部畸形，多余的手指，融合的手指，超现实，闪烁，镜头移动，裁剪，水印，文字，字幕，pointing finger, pinched fingers, waving, fists, camera movement, zoom, cropped feet, out of frame, panning, dolly, scene cut, dancing, spinning, walking, bowing, big exaggerated motions, waving, clapping, moving feet, background shifting, flicker, change of exposure, text, subtitles, graphics, distorted face, face change, fingers fused, extra fingers, extra limbs, deformed hands, blurry, motion blur, artificial, plastic, CGI, still photograph, noise, watermark, sudden twitch, jitter, low quality",
}


def textcache():
    key = hashlib.sha256(json.dumps(prompts).encode()).hexdigest()[:10]
    f = Path("text-" + key + ".safetensors")
    if not f.exists():
        waitmodel("text_encoder")
        t = now()
        tok = T5TokenizerFast.from_pretrained(root / "tokenizer", local_files_only=True)
        text = (
            UMT5EncoderModel.from_pretrained(
                root / "text_encoder", dtype=dtype, local_files_only=True
            )
            .eval()
            .cuda()
        )
        print("T5 loaded", now() - t, mem())
        features = {}
        for name, p in prompts.items():
            inp = tok(
                [p],
                padding="max_length",
                max_length=512,
                truncation=True,
                add_special_tokens=True,
                return_attention_mask=True,
                return_tensors="pt",
            )
            emb = text(
                inp.input_ids.cuda(), inp.attention_mask.cuda()
            ).last_hidden_state
            emb[:, int(inp.attention_mask.sum()) :] = 0
            assert torch.isfinite(emb).all()
            features[name] = emb.cpu().contiguous()
        save_file(features, f)
        del text, tok, emb
        clean()
        print("T5 finished", now() - t)
    return load_file(f)


def locked(model):
    for p in model.parameters():
        p.requires_grad_(False)
    return model.eval()


def stats(vae):
    return [
        torch.tensor(values, device=device, dtype=torch.float32).reshape(1, 48, 1, 1, 1)
        for values in [vae.config.latents_mean, vae.config.latents_std]
    ]


def encode(vae, h, w):
    src = Path("sera.png")
    key = hashlib.sha256(src.read_bytes()).hexdigest()[:10]
    f = Path(f"image-{w}-{h}-{key}.safetensors")
    if not f.exists():
        t = now()
        vae.cuda()
        mean, std = stats(vae)
        img = Image.open(src).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        x = (
            torch.from_numpy(np.array(img))
            .permute(2, 0, 1)
            .to(device=device, dtype=torch.float32)
            / 127.5
            - 1
        )
        video = x[None, :, None].expand(-1, -1, 13, -1, -1).contiguous()
        z = vae.encode(video.to(vae.dtype)).latent_dist.mode().float()
        z = (z - mean) / std
        assert torch.isfinite(z).all()
        save_file({"source": z.cpu().contiguous()}, f)
        vae.cpu()
        del z, video, x
        clean()
        print("VAE encoded", now() - t)
    return load_file(f)["source"].cuda()


def sample(net, h, w, n, key, seed, z, text, steps, cfg, keep_ends, *, poses=None):
    size = (1, 48, (n - 1) // 4 + 1, h // 16, w // 16)
    scheduler = UniPCMultistepScheduler.from_pretrained(
        root / "scheduler", local_files_only=True, flow_shift=5.0
    )
    scheduler.set_timesteps(steps, device=device)
    g = torch.Generator("cpu").manual_seed(seed)
    lat = torch.randn(size, dtype=torch.float32, generator=g).cuda()
    mask = torch.ones_like(lat[:, :1])
    anchor = torch.zeros_like(lat)
    mask[:, :, 0] = 0
    anchor[:, :, 0] = z[:, :, 0]
    if keep_ends:
        mask[:, :, -1] = 0
        anchor[:, :, -1] = z[:, :, -1]
    for index, pose in (poses or {}).items():
        if not 0 < index < size[2] - 1:
            raise ValueError("interior pose required")
        mask[:, :, index] = 0
        anchor[:, :, index] = pose[:, :, -1]
    pos, neg = text[key].cuda(), text["negative"].cuda()
    start = now()
    for i, t in enumerate(scheduler.timesteps):
        inp = (lat * mask + anchor).to(dtype)
        ts = (mask[0, 0, :, ::2, ::2] * t).reshape(1, -1)

        def estimate(embed):
            return net(
                hidden_states=inp,
                timestep=ts,
                encoder_hidden_states=embed,
                return_dict=False,
            )[0].float()

        pred = estimate(pos)
        if cfg != 1:
            uncond = estimate(neg)
            pred = uncond + cfg * (pred - uncond)
        lat = scheduler.step(pred, t, lat, return_dict=False)[0]
        if (i + 1) % 3 == 0 or i == 0 or i + 1 == steps:
            print(
                "step",
                i + 1,
                steps,
                mem(),
                "elapsed",
                round(now() - start, 2),
                flush=True,
            )
    final = lat * mask + anchor
    assert torch.isfinite(final).all()
    return final


def render(vae, final, dest, fps):
    t = now()
    vae.cuda()
    mean, std = stats(vae)
    video = vae.decode((final * std + mean).to(vae.dtype), return_dict=False)[0]
    frames = (
        ((video[0].float().permute(1, 2, 3, 0) + 1) * 127.5)
        .round()
        .clamp(0, 255)
        .byte()
        .cpu()
        .contiguous()
        .numpy()
    )
    print("VAE decoded", frames.shape, mem(), "elapsed", now() - t)
    vae.cpu()
    del video
    clean()
    h, w = frames.shape[1:3]
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    args = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-s",
        f"{w}x{h}",
        "-pix_fmt",
        "rgb24",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "6",
        "-crf",
        "13",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        dest + ".mp4",
    ]
    subprocess.run(args, input=frames.tobytes(), check=True)
    print("WROTE", dest + ".mp4", time.ctime(), flush=True)
    step = max(1, (len(frames) - 1) // 8)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            dest + ".mp4",
            "-vf",
            f"select=not(mod(n\\,{step})),scale=216:-2,tile=3x3",
            "-frames:v",
            "1",
            dest + "-contact.jpg",
        ],
        check=True,
    )


def main():
    w, h, n, steps, cfg = map(float, sys.argv[1:6])
    h, w, n, steps = map(int, (h, w, n, steps))
    assert (n - 1) % 4 == 0 and h % 32 == 0 and w % 32 == 0
    text = textcache()
    waitmodel("vae")
    vae = locked(
        AutoencoderKLWan.from_pretrained(
            root / "vae", torch_dtype=dtype, local_files_only=True
        )
    )
    z = encode(vae, h, w)
    waitmodel("transformer")
    t = now()
    net = locked(
        WanTransformer3DModel.from_pretrained(
            root / "transformer", torch_dtype=dtype, local_files_only=True
        )
    )
    print("Loaded transformer", now() - t)
    for req in sys.argv[6:]:
        key, seed, keep = req.split("/")
        dest = f"{key}-{seed}-{w}-{n}-{steps}"
        f = Path(dest + ".safetensors")
        t0 = now()
        if not f.exists():
            net.cuda()
            print("sample", req, mem(), time.ctime())
            final = sample(
                net, h, w, n, key, int(seed), z, text, steps, cfg, keep == "1"
            )
            save_file({"latent": final.cpu().contiguous()}, f)
            net.cpu()
            clean()
        else:
            final = load_file(f)["latent"].cuda()
        render(vae, final, dest, 24)
        print("Generation time seconds", now() - t0)


if __name__ == "__main__":
    main()
