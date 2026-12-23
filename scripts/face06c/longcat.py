import sys, os, time, gc, wave, types
from pathlib import Path
import numpy as np, torch, cv2
from PIL import Image
from transformers import AutoTokenizer, UMT5EncoderModel
from longcat_video.pipeline_longcat_video_avatar import LongCatVideoAvatarPipeline
from longcat_video.modules.scheduling_flow_match_euler_discrete import (
    FlowMatchEulerDiscreteScheduler,
)
from longcat_video.modules.autoencoder_kl_wan import AutoencoderKLWan
from longcat_video.modules.quantization import load_quantized_dit
from longcat_video.context_parallel import context_parallel_util as cp
from longcat_video.audio_process import get_audio_encoder, get_audio_feature_extractor

root = Path("/study")
base = root / "weights/LongCat-Video"
av = root / "weights/LongCat-Video-Avatar-1.6"
kind = "avatar-v1.5"  # same pipeline class as the upstream v1.6 runner
dt = torch.bfloat16
voices = ["joy1", "sad1"]
torch.set_grad_enabled(False)
torch.set_num_threads(6)
pipe = LongCatVideoAvatarPipeline(None, None, None, None, None, model_type=kind)
if sys.argv[1] == "audio":
    path = str(av / "whisper-large-v3")
    pipe.audio_encoder = get_audio_encoder(path, kind).cuda()
    pipe.audio_feature_extractor = get_audio_feature_extractor(path, kind)
    for s in voices:
        with wave.open(str(root / (s + ".wav"))) as w:
            assert w.getframerate() == 16000
            pcm = (
                np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
                / 32768
            )
        emb = pipe.get_audio_embedding(
            np.pad(pcm, (0, 16000)),
            fps=25,
            device="cuda",
            sample_rate=16000,
            model_type=kind,
            use_loudness_norm=False,
        )
        ids = torch.arange(117)[:, None] + torch.arange(-2, 3)
        torch.save(emb[ids.clamp(0, len(emb) - 1)][None].cpu(), root / (s + ".pt"))
        print(s, emb.shape)
    sys.exit()
if sys.argv[1] == "text":
    pipe.tokenizer = AutoTokenizer.from_pretrained(base / "tokenizer")
    pipe.text_encoder = UMT5EncoderModel.from_pretrained(
        base / "text_encoder", torch_dtype=dt
    ).cuda()
    for s, mood in zip(
        voices,
        [
            "delighted, sharing good news with a small smile",
            "quietly sad, relaxing her smile, speaking softly",
        ],
    ):
        prompt = (
            "A steady frontal video call. The woman in a mint cardigan is "
            + mood
            + ". Subtle breathing, one gentle nod, natural blinking, relaxed shoulders, her short bob follows her movements. Foliage outside sways very slightly. Static camera."
        )
        z = pipe.encode_prompt(
            prompt, do_classifier_free_guidance=False, device="cuda", dtype=dt
        )
        torch.save(
            [a.cpu() if a is not None else None for a in z], root / (s + "-text.pt")
        )
    sys.exit()
# Single-GPU adaptation of the upstream ai2v runner. Use PyTorch SDPA.
import torch.nn.functional as F


def attention(q, k, v, dropout_p=0.0, softmax_scale=None, causal=False):
    return (
        F.scaled_dot_product_attention(
            q.transpose(1, 2),
            k.transpose(1, 2),
            v.transpose(1, 2),
            dropout_p=dropout_p,
            scale=softmax_scale,
            is_causal=causal,
        )
        .transpose(1, 2)
        .contiguous()
    )


def varlen(q, k, v, cu_seqlens_q, cu_seqlens_k, max_seqlen_q, max_seqlen_k, **kwargs):
    a, b = cu_seqlens_q.tolist(), cu_seqlens_k.tolist()
    return torch.cat(
        [
            attention(
                q[None, a[i] : a[i + 1]],
                k[None, b[i] : b[i + 1]],
                v[None, b[i] : b[i + 1]],
                **kwargs
            )[0]
            for i in range(len(a) - 1)
        ]
    )


sys.modules["flash_attn"] = types.SimpleNamespace(
    flash_attn_func=attention, flash_attn_varlen_func=varlen
)
torch.distributed.init_process_group(
    "nccl", rank=0, world_size=1, init_method="tcp://127.0.0.1:29873"
)
cp.init_context_parallel(context_parallel_size=1, global_rank=0, world_size=1)
print("loading DiT")
import accelerate
import longcat_video.modules.quantization as quant
from longcat_video.modules.avatar import longcat_video_dit_avatar as impl

original = impl.LongCatVideoAvatarTransformer3DModel


def empty(**kwargs):
    with accelerate.init_empty_weights():
        return original(**kwargs)


impl.LongCatVideoAvatarTransformer3DModel = empty
load_state = original.load_state_dict
original.load_state_dict = lambda self, d, strict=True: load_state(
    self, d, strict=strict, assign=True
)
dit = load_quantized_dit(str(av), cp_split_hw=cp.get_optimal_split(1))
impl.LongCatVideoAvatarTransformer3DModel = original
original.load_state_dict = load_state
print("loading adapters")
for adapter in ["A", "B"]:
    dit.load_lora(str(av / ("lora" + adapter) / "lora.safetensors"), adapter)
    dit.lora_dict[adapter].to(dtype=dt)
dit.enable_lora_mix("A", "B", 1.0, 4)
old = dit.set_lora_mix_step


def swap(i):
    if i in (0, 4):
        on, off = ("A", "B") if i == 0 else ("B", "A")
        dit.lora_dict[off].cpu()
        dit.lora_dict[on].cuda()
    old(i)


dit.set_lora_mix_step = swap
pipe.dit = dit.cuda()
pipe.vae = AutoencoderKLWan.from_pretrained(
    base, subfolder="vae", torch_dtype=dt
).cuda()
pipe.scheduler = FlowMatchEulerDiscreteScheduler.from_pretrained(
    av, subfolder="scheduler", torch_dtype=dt
)
pipe.get_condition_shape = lambda *a, **kw: (400, 320)
for s in voices:
    z = torch.load(root / (s + "-text.pt"), map_location="cuda", weights_only=True)
    pipe.encode_prompt = lambda **kw: z
    print("start", s, torch.cuda.mem_get_info())
    start = time.time()
    swap(0)
    out, _ = pipe.generate_ai2v(
        image=Image.open(root / "H05.png").convert("RGB"),
        prompt="video call",
        negative_prompt="",
        resolution="480p",
        num_frames=117,
        num_inference_steps=8,
        text_guidance_scale=1.0,
        audio_guidance_scale=1.0,
        output_type="both",
        generator=torch.Generator(device="cuda").manual_seed(42),
        audio_emb=torch.load(
            root / (s + ".pt"), map_location="cuda", weights_only=True
        ),
        use_distill=True,
    )
    frames = (out[0] * 255).astype(np.uint8)
    print(s, frames.shape, time.time() - start, torch.cuda.max_memory_allocated())
    assert len(frames) == 117
    video = cv2.VideoWriter(
        str(root / ("Long-" + s + ".mp4")),
        cv2.VideoWriter_fourcc(*"mp4v"),
        25,
        (320, 400),
    )
    for a in frames:
        video.write(cv2.cvtColor(a, cv2.COLOR_RGB2BGR))
    video.release()
torch.distributed.destroy_process_group()
