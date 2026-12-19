import json
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, "scripts/gesture_lab")
from compare import np, setup, torch

model = setup("emage")
for name in json.loads(Path("scripts/gv07/cases.json").read_bytes()):
    d = Path("artifacts/gv07") / name
    with wave.open(str(d / "voice.wav")) as f:
        raw = f.readframes(74400)
    with torch.no_grad():
        torch.manual_seed(1234)
        start = time.perf_counter()
        a = model(raw)
        print(name, a.shape, time.perf_counter() - start, flush=True)
        assert a.shape == (139, 66) and np.isfinite(a).all()
        np.save(d / "emage.npy", a)
