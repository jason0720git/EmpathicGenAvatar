"""STEER streaming adapter. Only the current four PCM frames enter the model."""

import json, sys, time, wave
from pathlib import Path
import numpy as np

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(base / "scripts/face02"))
from policy import guard, repo

dest = base / "artifacts/face04"
src = base / "artifacts/face01"
short = ["joy1", "sad1", "shock1", "doubt1"]
long = [
    "neutral2",
    "care2",
    "sad2",
    "doubt2",
    "relief2",
    "joy2",
    "shock2",
    "fear2",
    "sorry2",
    "pride2",
]


def prepare(key):
    seq = []
    pcm = []
    for k in long if key == "long" else [key]:
        f = src / k
        with wave.open(str(f / "voice.wav")) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
        n = 117  # fixed 4.68s turns include a listening gap
        plan = json.loads((f / "ok.json").read_bytes())
        seq.append([k, n, plan])
        pcm.append(np.pad(x, (0, 480))[: n * 640])
    x = np.concatenate(pcm)
    with wave.open(str(dest / (key + ".wav")), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(x.tobytes())
    (dest / (key + ".json")).write_text(json.dumps(seq))
    return x, [s[2]["expression"] for s in seq for _ in range(s[1])]


def run(keys=None, on_chunk=None, output=dest):
    guard()
    sys.path.insert(0, str(repo))
    import run_inference as m
    import torch

    model, ae, _ = m.load_steer(str(m.PRIOR_CKPT), str(m.AE_CKPT), device="cuda")
    stats = np.load(m.STATS)
    N = model.n_latents
    print(N, model.n_prev_latents, flush=True)
    with torch.inference_mode():
        for key in keys or short + ["long"]:
            if on_chunk is None:
                audio, emotions = prepare(key)
            else:
                with wave.open(str(dest / (key + ".wav"))) as w:
                    audio = np.frombuffer(w.readframes(w.getnframes()), "<i2")
                seq = json.loads((dest / (key + ".json")).read_bytes())
                emotions = [p["expression"] for _, n, p in seq for _ in range(n)]
                on_chunk(0, None)
            g = torch.Generator().manual_seed(2026)
            prev = model.start_latent
            data = []
            timing = []
            for i in range(0, len(emotions), 4):
                start = time.perf_counter()
                x = audio[i * 640 : (i + 4) * 640].astype("f") / 32768
                raw = torch.from_numpy(np.pad(x, (0, N * 2560 - len(x)))).cuda()[None]
                emo = emotions[i]
                if emo not in m.EMO_NAMES:
                    emo = "neutral"
                model.set_emotion_control(
                    m.emo_one_hot(emo, m.RECIPE["emotion_strength"], "cuda")
                )
                z, _ = model.sample(
                    z_prev=prev,
                    z_partner=torch.zeros(1, N, model.latent_dim, device="cuda"),
                    self_audio_raw=raw,
                    other_audio_raw=torch.zeros_like(raw),
                    partner_gaze_feat=torch.zeros(1, N * 4, 3, device="cuda"),
                    behavior_control=None,
                    behavior_mask=None,
                    cfg_scale=1.5,
                    behavior_cfg_scale=2.0,
                    sample_steps=4,
                    z_at_T=torch.randn(1, N, model.latent_dim, generator=g).cuda(),
                )
                context = torch.cat([prev, z[:, :1]], 1)
                decoded = ae.decode(context)[0, -4:].cpu().numpy()
                data.append(decoded * stats["motion_std"] + stats["motion_mean"])
                prev = context[:, -model.n_prev_latents :]
                timing.append(time.perf_counter() - start)
                if on_chunk is not None:
                    on_chunk(i, data[-1][: len(emotions) - i])
            y = np.concatenate(data)[: len(emotions)]
            assert y.shape == (len(emotions), 61) and np.isfinite(y).all()
            np.savez(output / (key + ".npz"), motion=y, timing=timing)
            print(key, y.shape, np.percentile(timing, [50, 95]), flush=True)


if __name__ == "__main__":
    run()
