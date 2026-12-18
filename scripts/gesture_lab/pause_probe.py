"""Generate two controlled speech-pause-speech sequences serially."""

import wave

import numpy as np
import torch
from compare import root, setup

dest = root.with_name("gv05")
dest.mkdir(exist_ok=True)
parts = []
for k in ("exact", "conversation"):
    with wave.open(str(root / (k + ".wav"))) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (16000, 1, 2)
        parts.append(f.readframes(32000))
with torch.no_grad():
    for model in ("camn", "emage", "lsm"):
        torch.manual_seed(1234)
        run = setup(model)
        for i in range(2):
            raw = parts[i] + bytes(38400) + parts[1 - i]
            with wave.open(str(dest / f"pause{i}.wav"), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes(raw)
            a = run(raw)
            assert a.shape[1] == 66 and np.isfinite(a).all()
            np.save(dest / f"{model}-pause{i}-0.npy", a)
            print(model, i, a.shape, flush=True)
        del run
