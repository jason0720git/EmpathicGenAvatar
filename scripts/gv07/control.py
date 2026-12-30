"""Control adapter running inside the private GPU worker."""

import sys
from pathlib import Path

import numpy as np
from gestures import motion


def render(name, seed):
    import live
    import pilot
    from live import Live, Muscles, direct_gaze, face_delta

    setup = Live.setup
    if name in ("variable", "combined1", "combined2", "combined3"):

        def variable_setup(self, *args, **kwargs):
            kwargs["delta_eye_open_n"] = (
                np.random.default_rng(seed).integers(56, 135, 20).tolist()
            )
            return setup(self, *args, **kwargs)

        Live.setup = variable_setup
    orig = Live.setup_Nd
    seed_fn = live.seed_everything
    live.seed_everything = lambda _: seed_fn(seed)

    def apply(self, *args, **kwargs):
        rows = kwargs.get("ctrl_info")
        if rows:
            n = len(rows)
            x = motion(n, "bank")
            t = np.arange(n)
            if name.startswith("idle"):
                rng = np.random.default_rng(seed)
                x[:] = 0
                for j, a in enumerate([1.1, 6.0, 1.6]):
                    x[:, j] = a * np.sin(
                        t / (37 + 12 * j) + rng.uniform(0, 6.28) + 0.6 * np.sin(t / 73)
                    )
                x[:, 3] = -0.23 * np.sin(t / 49)
                for peak in np.arange(75, n, 139) + rng.integers(
                    -35, 36, len(np.arange(75, n, 139))
                ):
                    x[:, 0] += 2.1 * np.exp(-0.5 * ((t - peak) / 8) ** 2)
                if name == "idleLoop":
                    x = x[t % 1170]
            else:
                x = np.load(Path(__file__).with_name("motion.npy"))
            if name in (
                "round1",
                "round2",
                "combined1",
                "combined2",
                "round3",
                "combined3",
            ):
                import json

                beats = json.loads(Path(__file__).with_name("beats.json").read_bytes())
                gain = (
                    0.008
                    if name in ("round1", "combined1")
                    else (0.012 if name.endswith("3") else 0.016)
                )
                for b, beat in enumerate(beats):
                    for ch, sec, q in beat["anchors"]:
                        initial, vowel = divmod((ord(ch) - 44032) // 28, 21)
                        if initial not in (6, 7, 8, 17) or vowel != 8 or q < 0.001:
                            continue
                        k = b * 117 + round(sec * 25)
                        for i in range(k, min(k + 6, n)):
                            offset = gain * np.exp(-0.5 * ((i - k - 2) / 1.15) ** 2)
                            exp = rows[i]["delta_exp"].reshape(21, 3)
                            exp[19, 1] += offset
                            exp[20, 1] -= 0.35 * offset
            np.savetxt(Path(__file__).with_name("ctrl.txt"), x)
            for i, (p, y, r, gx, gy, s, b, w) in enumerate(x):
                rows[i].update(
                    delta_pitch=float(p), delta_yaw=float(y), delta_roll=float(r)
                )
                m = Muscles(
                    mouth_smile=s, brow_inner_up=b, eye_wide=w, cheek_squint=0.3 * s
                )
                rows[i]["delta_exp"] += (face_delta(m) + direct_gaze(gx, gy)).reshape(
                    1, 63
                )
        return orig(self, *args, **kwargs)

    Live.setup_Nd = apply
    try:
        pilot.render("E")
    finally:
        Live.setup = setup
        Live.setup_Nd = orig
        live.seed_everything = seed_fn


def hand():
    import time

    import cv2
    import torch
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
    from PIL import Image

    vae = AutoencoderKLWan.from_pretrained(
        "wan", subfolder="vae", torch_dtype=torch.float32
    )
    pipe = WanImageToVideoPipeline.from_pretrained(
        "wan", vae=vae, torch_dtype=torch.bfloat16, expand_timesteps=True
    )
    pipe.enable_model_cpu_offload()
    source = Image.open("07.png").convert("RGB")
    prompts = {
        "wave": "She raises her right hand beside her shoulder, palm toward the camera, waves hello gently once and lowers her hand out of view.",
        "heart": "She rests one open hand briefly against her chest below her white shirt collar in sincere appreciation and lowers it back out of view.",
        "listen": "She listens attentively and nods once, slightly turning her head to her left, subtle breathing lifts her shoulders, then faces the camera again.",
    }
    still = "A slow formal greeting. She slowly raises a single open palm just above the outer edge of her right shoulder, far to the side of her face. Her five fingers are clearly separated and held still for a moment. She smoothly lowers her hand out of view, returning to her original relaxed pose. Her head remains centered."
    prompts.update(slowA=still, slowB=still)
    seeds = [307, 308, 309, 307, 310]
    for i, (name, action) in enumerate(prompts.items()):
        if Path(name + ".mp4").exists():
            continue
        now = time.perf_counter()
        frames = pipe(
            image=source,
            prompt="A realistic locked camera portrait, soft daylight. "
            + action
            + " She maintains a relaxed closed mouth smile, wearing a navy sweater and white collar. One continuous shot, fixed framing and still background.",
            negative_prompt="speaking, talking, open mouth, teeth, distorted fingers, extra arms, camera motion, zoom, cuts, blur, subtitles",
            width=384,
            height=480,
            num_frames=81,
            num_inference_steps=24,
            guidance_scale=5,
            generator=torch.Generator(device="cpu").manual_seed(seeds[i]),
            output_type="np",
        ).frames[0]
        writer = cv2.VideoWriter(
            name + ".tmp.mp4", cv2.VideoWriter_fourcc(*"mp4v"), 24, (384, 480)
        )
        assert writer.isOpened() and len(frames) == 81
        for frame in frames:
            writer.write((frame[:, :, ::-1] * 255).round().astype(np.uint8))
        writer.release()
        Path(name + ".tmp.mp4").rename(name + ".mp4")
        print(name, time.perf_counter() - now, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "wan":
        hand()
    else:
        render(sys.argv[1], int(sys.argv[2]))
