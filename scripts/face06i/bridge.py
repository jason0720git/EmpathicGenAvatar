"""Bridge the two decoder resets only while the avatar is silent."""

from join import plan
from check import p
import numpy as np, cv2, wave, shutil


def bridge(left, right, samples):
    if samples.size != 8 * 640 or np.any(samples):
        raise ValueError("speech or missing context at reset")
    a, b = left[-4], right[3]
    engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    engine.setFinestScale(0)
    u, v = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in [a, b]]
    flows = engine.calc(u, v, None), engine.calc(v, u, None)
    for i in range(1, 7):
        img = plan.between(a, b, flows, i / 7)
        (left if i < 4 else right)[i - 4] = img


if __name__ == "__main__":
    with wave.open(str(p / "sera.wav")) as w:
        voice = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 640)
    for j in range(3):
        shutil.copyfile(p / f"K{j}.npy", p / f"L{j}.npy")
    for j in [1, 2]:
        x, y = [np.load(p / f"L{k}.npy", mmap_mode="r+") for k in (j - 1, j)]
        bridge(x, y, voice[1170 * j - 4 : 1170 * j + 4])
        x.flush()
        y.flush()
