"""Run from repository root, using local PantoMatrix weights in artifacts/gv04."""

import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import torch

root = Path("artifacts/gv04")
sys.path[:0] = [str(root / "deps"), str(root / "pm")]
from models.camn_audio import CamnAudioModel
from models.emage_audio import (
    EmageAudioModel,
    EmageVAEConv,
    EmageVQModel,
    EmageVQVAEConv,
)


def load(cls, k):
    path = root / k
    cfg = cls.config_class(**json.loads((path / "config.json").read_bytes()))
    m = cls(cfg)
    m.load_state_dict(
        torch.load(path / "pytorch_model.bin", map_location="cpu", weights_only=True)
    )
    return m.cuda().eval()


def setup(name):
    if name == "lsm":

        def request(data):
            req = urllib.request.Request(
                "http://127.0.0.1:8766/motion",
                data,
                {
                    "Origin": "http://localhost:4173",
                    "Content-Type": "application/octet-stream",
                },
            )
            return np.asarray(
                json.load(urllib.request.urlopen(req, timeout=20))["poses"]
            )

        return request
    model = load(CamnAudioModel if name == "camn" else EmageAudioModel, name + "_audio")
    speaker = torch.zeros(1, 1, dtype=torch.long, device="cuda")
    if name == "emage":
        vq = (
            EmageVQModel(
                **{
                    p + "_model": load(
                        EmageVAEConv if p == "global" else EmageVQVAEConv, p
                    )
                    for p in ("face", "upper", "hands", "lower", "global")
                }
            )
            .cuda()
            .eval()
        )

    def run(data):
        x = torch.tensor(
            np.frombuffer(data, "<i2").astype("float32") / 32768, device="cuda"
        )[None]
        if name == "camn":
            out = model(x, speaker, seed_frames=4, seed_motion=None)
        else:
            d = model.inference(x, speaker, vq, masked_motion=None, mask=None)
            args = {}
            for p in ("face", "upper", "hands", "lower"):
                use = getattr(model.cfg, "c" + p[0]) > 0
                args[p + "_index"] = d["cls_" + p].argmax(2) if use else None
                args[p + "_latent"] = None if use else d["rec_" + p]
            out = vq.decode(**args, get_global_motion=True, ref_trans=x.new_zeros(1, 3))
        y = out["motion_axis_angle"]
        return y.reshape(y.shape[1], -1)[:, :66].cpu().numpy()

    return run


@torch.no_grad()
def bench(name):
    torch.manual_seed(1234)
    run = setup(name)
    inputs = {
        k: Path("../tmp/sera-gesture-probe", k + ".raw").read_bytes()
        for k in ("exact", "conversation")
    }
    inputs.update(silent=bytes(len(inputs["exact"])), prefix=inputs["exact"][:32000])
    run(inputs["exact"])
    results = {}
    for k, data in inputs.items():
        times = []
        for i in range(5):
            start = time.perf_counter()
            a = run(data)
            times.append(round(1000 * (time.perf_counter() - start), 2))
            assert np.isfinite(a).all() and a.shape[1] == 66
            np.save(root / f"{name}-{k}-{i}.npy", a)
        results[k] = times
        print(name, k, times, flush=True)
    (root / f"{name}.json").write_text(json.dumps(results))


if __name__ == "__main__":
    bench(sys.argv[1])
