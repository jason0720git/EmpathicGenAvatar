"""Local-only one-shot GestureLSM inference. Do not persist request data."""

import ctypes as C
import errno
import socket


def block_outbound():
    # Stack an extra policy on the container's existing Docker seccomp filter.
    lib = C.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_init.argtypes = [C.c_uint32]
    lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    lib.seccomp_load.argtypes = [C.c_void_p]
    lib.seccomp_release.argtypes = [C.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("seccomp unavailable")
    try:
        syscall = lib.seccomp_syscall_resolve_name(b"connect")
        if (
            syscall < 0
            or lib.seccomp_rule_add(context, 0x50000 | errno.EPERM, syscall, 0)
            or lib.seccomp_load(context)
        ):
            raise RuntimeError("could not disable outbound connections")
    finally:
        lib.seccomp_release(context)
    with socket.socket() as test:
        if test.connect_ex(("127.0.0.1", 1)) != errno.EPERM:
            raise RuntimeError("outbound filter failed")


block_outbound()

# Upstream trainer imports optional training, rendering and evaluation packages.
# Empty import stubs skip these unused paths, including the SMPL-X mesh evaluator.
from time import perf_counter as now

t0 = now()
from transformers import WavLMModel, Wav2Vec2FeatureExtractor
import torch._dynamo
import sys
import types
import os
import random
import math

for m in [
    "utils.fast_render",
    "utils.media",
    "torch.utils.tensorboard",
    "fasttext",
    "IPython",
    "peakutils",
    "pandas",
    "matplotlib",
    "matplotlib.pyplot",
    "librosa.display",
    "h5py",
    "dataloaders.pymo.viz_tools",
    "dataloaders.pymo.preprocessing",
    "dataloaders.pymo.parsers",
]:
    mod = types.ModuleType(m)
    sys.modules[m] = mod
sys.modules["torch.utils.tensorboard"].SummaryWriter = None
sys.modules["matplotlib.pyplot"].figure = None
sys.modules["dataloaders.pymo.parsers"].BVHParser = None
import torch
import numpy as np
from scripts import audio_to_smplx as a
from omegaconf import OmegaConf

cfg = OmegaConf.load(a._DEFAULT_CONFIG)
a._apply_seed_mode_override(cfg, "first_frame")
import smplx

smplx.create = lambda *args, **kwargs: torch.nn.Module()
torch.utils.data.Dataset.avg_vel = 0.0
# Inference uses a single local sampler. No distributed backend or network sockets.
from functools import partial

a._ensure_dist_init = lambda: None
torch.utils.data.distributed.DistributedSampler = partial(
    torch.utils.data.distributed.DistributedSampler, num_replicas=1, rank=0
)
tr = a.build_trainer(cfg, a._VQ_CKPT_ROOT)
import typing
import collections
from omegaconf import ListConfig, DictConfig
from omegaconf.nodes import AnyNode
from omegaconf.base import Metadata, ContainerMetadata

torch.serialization.add_safe_globals(
    [
        ListConfig,
        DictConfig,
        AnyNode,
        Metadata,
        ContainerMetadata,
        typing.Any,
        list,
        dict,
        int,
        collections.defaultdict,
    ]
)
a.load_ckpt_into_trainer(tr, a._GESTURELSM_CKPT)
proc = Wav2Vec2FeatureExtractor.from_pretrained(a._WAVLM_MODEL_PATH)
from transformers import WavLMConfig

model = WavLMModel(WavLMConfig.from_pretrained(a._WAVLM_MODEL_PATH))
state = torch.load(
    os.path.join(a._WAVLM_MODEL_PATH, "pytorch_model.bin"),
    weights_only=True,
    map_location="cpu",
)
state = {
    k.replace(".weight_g", ".parametrizations.weight.original0").replace(
        ".weight_v", ".parametrizations.weight.original1"
    ): v
    for k, v in state.items()
}
print("STRICT WAVLM", model.load_state_dict(state, strict=True))
del state
model = model.eval().cuda()
torch.cuda.synchronize()
print("INIT", now() - t0)
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

ORIGINS = {"http://localhost:4173", "http://127.0.0.1:4173"}
ALLOWED_HOSTS = {"localhost:8766", "127.0.0.1:8766"}
MAX_BYTES = 16000 * 2 * 9


@torch.no_grad()
def motion(raw):
    samples = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    n = math.ceil(len(samples) / 640)
    if len(samples) < 1600:
        samples = np.pad(samples, (0, 1600 - len(samples)))
    random.seed(1234)
    np.random.seed(1234)
    torch.manual_seed(1234)
    tensors = proc(samples, sampling_rate=16000, return_tensors="pt")
    feat = (
        model(**{k: v.cuda() for k, v in tensors.items()}, output_hidden_states=True)
        .last_hidden_state[0]
        .cpu()
        .numpy()
    )
    data, _ = a._build_dict_data(tr, a._DEFAULT_REF_SMPLX, feat, 0, 500, 2)
    poses = a.run_inference(tr, data)["rec_pose_aa"][:n, :66]
    if poses.shape != (n, 66) or not np.isfinite(poses).all():
        raise RuntimeError("Bad output shape or values")
    return {"fps": 25, "poses": poses.tolist()}


class Handler(BaseHTTPRequestHandler):
    # One request per connection, single-threaded to serialize model and RNG state.
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, status, obj=None):
        blob = (
            b""
            if obj is None
            else json.dumps(obj, allow_nan=False, separators=(",", ":")).encode()
        )
        self.send_response(status)
        origin = self.headers.get("Origin")
        if origin in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            if self.command == "OPTIONS":
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Max-Age", "300")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Connection", "close")
        self.end_headers()
        if blob:
            self.wfile.write(blob)

    def allowed(self):
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        return (
            len(hosts) == 1
            and hosts[0] in ALLOWED_HOSTS
            and (
                (len(origins) == 1 and origins[0] in ORIGINS)
                or (self.command == "GET" and not origins)
            )
        )

    def do_OPTIONS(self):
        if not self.allowed():
            return self.reply(403)
        if self.path not in ("/motion", "/health"):
            return self.reply(404)
        return self.reply(204)

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        if self.path != "/health":
            return self.reply(404)
        return self.reply(
            200, {"ok": True, "model": "gesturelsm", "fps": 25, "maxSeconds": 9}
        )

    def do_POST(self):
        if not self.allowed():
            return self.reply(403)
        if self.path != "/motion":
            return self.reply(404)
        if (
            self.headers.get("Content-Type", "").strip().lower()
            != "application/octet-stream"
        ):
            return self.reply(415)
        if "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers:
            return self.reply(400)
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdigit()
            or len(lengths[0]) > 9
        ):
            return self.reply(400)
        size = int(lengths[0])
        if size > MAX_BYTES:
            return self.reply(413)
        if not size or size % 2:
            return self.reply(400)
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                return self.reply(400)
            result = motion(raw)
        except TimeoutError:
            return self.reply(408)
        except Exception:
            return self.reply(500, {"error": "inference failed"})
        return self.reply(200, result)


class LocalServer(HTTPServer):
    def handle_error(self, request, client_address):
        # Never log request bytes, headers or errors with client details.
        pass


if __name__ == "__main__":
    motion(bytes(32000))
    with LocalServer(("0.0.0.0", 8766), Handler) as server:
        print("GestureLSM ready")
        server.serve_forever()
