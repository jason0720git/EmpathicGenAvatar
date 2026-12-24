"""Stabilize recorded H05 frames. Never resample the audio or expression clock."""

import sys
from pathlib import Path
import cv2, numpy as np
from scipy.ndimage import gaussian_filter1d as smooth

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06f"))
import inspect_motion as im

p = Path("artifacts/face06g")
im.p = p
c = Path("artifacts/face06e")
d = Path("artifacts/face06f")


def path(z, gain, settle=False):
    y, r = smooth(z[:, 3:5], 0.85, axis=0).T
    # Keep local motion away from rapid reversals. Bound speed on either side.
    a = smooth(r, 6) * gain
    for v in (a, a[::-1]):
        for i in range(1, len(v)):
            v[i] = np.clip(v[i], v[i - 1] - 0.58, v[i - 1] + 0.58)
    if settle:
        # The relief clause begins at 18.72s. Hold its lean until the last
        # voiced vowel and let it resolve toward the listener, no counter-lean.
        from scipy.interpolate import PchipInterpolator

        ix = np.arange(468, 601)
        knots = [468, 481, 493, 506, 520, 529, 538, 558, 577, 588, 600]
        a[ix] = PchipInterpolator(
            knots, [a[468], -6, -7.6, -10, -11, -10.6, -9, -4.5, -3, -1, a[600]]
        )(ix)
    y2 = 119 + 0.66 * (smooth(y, 3) - 119) + 0.46 * (y - smooth(y, 3))
    return (smooth(a, 2) - r).astype("f"), (y2 - y).astype("f")


def stabilize(data, z, key, gain):
    angle, dy = path(z, gain, key != "mid")
    out = np.lib.format.open_memmap(
        p / (key + ".npy"), mode="w+", dtype="uint8", shape=data.shape
    )
    Y, X = np.indices((400, 320), dtype=np.float32)

    # Feather correction off the neck and away from stationary background.
    def fade(t):
        t = np.clip(t, 0, 1)
        return t * t * (3 - 2 * t)

    weight = fade((157 - abs(X - 165)) / 65) * fade((235 - Y) / 63)
    if key in ("hold", "mix"):
        weight = fade((201 - Y) / 56)
    if key == "ease":
        weight *= fade((118 - abs(X - 165)) / 40) * fade(Y / 18)
    for i, frame in enumerate(data):
        a = np.deg2rad(angle[i]) * weight
        u, v = X - 166, Y - 119 - dy[i] * weight
        mx = 166 + u * np.cos(a) + v * np.sin(a)
        my = 119 + v * np.cos(a) - u * np.sin(a)
        moved = cv2.remap(
            frame, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )
        if key in ("hold", "mix"):
            # Matte on this specific bright apartment plate. Keep the window and shelves locked.
            gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
            hair = ((gray < 152) & (abs(X - 164) < 84) & (Y < 186) & (Y > 2)).astype(
                "uint8"
            )
            hair = cv2.morphologyEx(hair, cv2.MORPH_CLOSE, np.ones((7, 7), "uint8"))
            cv2.fillConvexPoly(hair, cv2.convexHull(cv2.findNonZero(hair)), 1)
            mask = cv2.dilate(hair, np.ones((5, 5), "uint8")).astype("f")
            mask = np.maximum(
                mask, fade((Y - 100) / 50) * fade((56 - abs(X - 166)) / 13)
            )
            mask = np.maximum(
                mask, fade((Y - 166) / 21) * fade((78 - abs(X - 163)) / 28)
            )
            matte = cv2.GaussianBlur(mask, (5, 5), 1.1)
            alpha = cv2.remap(
                matte, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT
            )
            bg = frame.copy()
            fill = (alpha < 1) & (mask > 0) & (gray < 196) & (Y < 175)
            bg[fill] = [211, 204, 196]
            bg = (
                cv2.GaussianBlur(bg, (3, 3), 0.7)
                * ((alpha < 1) & (mask > 0) & (Y < 175))[:, :, None]
                + bg * ((alpha >= 1) | (mask == 0) | (Y >= 175))[:, :, None]
            )
            moved = np.clip(
                moved * alpha[:, :, None] + bg * (1 - alpha[:, :, None]), 0, 255
            ).astype("uint8")
        out[i] = moved
    out.flush()
    im.process(p / (key + ".npy"))


if __name__ == "__main__":
    for k in sys.argv[1:]:
        if k in ("mid", "ease", "hold"):
            stabilize(
                np.load(c / "long-vowel-2-1.npy", mmap_mode="r"),
                np.loadtxt(d / "long-vowel-2-1.csv"),
                k,
                0.66,
            )
        else:
            im.process(p / (k + ".npy"))
