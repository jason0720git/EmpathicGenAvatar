"""Review cut. Switch only inside verified speech gaps in this fixed test script."""

from assemble import p, c, bridge, im
import numpy as np, wave

with wave.open(str(c / "long.wav")) as f:
    energy = np.std(
        np.frombuffer(f.readframes(f.getnframes()), np.int16).reshape(-1, 640), axis=1
    )
a = np.load(p / "long-body.npy", mmap_mode="r")
b = np.load(p / "hold.npy", mmap_mode="r")
out = np.lib.format.open_memmap(
    p / "review.npy", mode="w+", shape=a.shape, dtype=a.dtype
)
out[:] = a
out[349:679] = b[349:679]
for i, j in [(331, 349), (678, 701)]:
    assert max(energy[i : j + 1]) < 220
    out[i + 1 : j] = list(bridge(out[i], out[j], j - i - 1))
out.flush()
im.process(p / "review.npy")
