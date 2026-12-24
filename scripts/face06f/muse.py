from pathlib import Path
from stable import Stable
import numpy as np, cv2, time, torch

torch.manual_seed(42)
p = Path("/tmp/f06f")
model = Stable(Path("/opt/musetalk"), Path("/models/musetalk"))
cap = cv2.VideoCapture(str(p / "source.mp4"))
frames = [cap.read()[1] for _ in range(117)]
cap.release()
model.prepare_frames("H05", frames)
for s in ["sad1", "joy1", "doubt1"]:
    output = []
    start = time.perf_counter()
    model.render(
        "H05", p / (s + ".wav"), lambda a, _: output.append(a[:, :, ::-1].copy())
    )
    print(s, len(output), time.perf_counter() - start, flush=True)
    assert len(output) == 117
    np.save(p / (s + "-muse.npy"), np.stack(output))
