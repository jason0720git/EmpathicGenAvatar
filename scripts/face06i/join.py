"""Rebuild matched 06F gestures with joint transition selection."""

import cv2, numpy as np, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06h"))
import plan


def connect(prev, nxt, version):
    def cost(ij):
        a, b = ij
        u, v = prev[1][-a], nxt[1][b]
        # Use actual hair, collars and sleeves, not just the nose and eye line.
        d = cv2.absdiff(prev[0][-a], nxt[0][b])
        terms = [d[:170, 65:255], d[150:225, 100:220], d[198:270, 10:310]]
        penalty = sum(np.mean(x) for x in terms)
        peak = 37.5 * abs(u[4] - v[4]) / (a + b)
        return (
            plan.distance(u, v)
            + 0.34 * penalty
            + 0.12 * abs(a + b - 17)
            + max(0, peak - 11)
        )

    l, r = min(((a, b) for a in range(8, 23, 2) for b in range(0, 18, 2)), key=cost)
    a, b = prev[0][-l], nxt[0][r]
    u, v = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in (a, b)]
    engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    engine.setFinestScale(0)
    pair = engine.calc(u, v, None), engine.calc(v, u, None)
    for k in range(1, l + r):
        t = k / (l + r)
        (prev if k < l else nxt)[0][k - l] = plan.between(
            a, b, pair, t * t * (3 - 2 * t)
        )


def pace(z, peak):
    from scipy.ndimage import gaussian_filter1d

    rate = np.abs(np.gradient(gaussian_filter1d(z[:, 4], 2)))
    cost = 1 + np.minimum(1.5, np.maximum(rate - 0.26, 0) * 3.6)
    stamps = np.arange(len(rate), dtype=float)
    for start, stop in [(0, peak), (peak, len(rate) - 1)]:
        seg = np.arange(start, stop + 1)
        arc = np.cumsum(cost[seg])
        stamps[seg] = np.interp(np.linspace(arc[0], arc[-1], len(seg)), arc, seg)
    return stamps


def adjust(key, a, z):
    if key != "H24":
        return a, z
    peak = plan.timeline("F", plan.catalog)[21]["beat"]
    times = pace(z, peak)
    return plan.retime(a, times), z[np.rint(times).astype(int)]


if __name__ == "__main__":
    version = sys.argv[1] if len(sys.argv) > 1 else "J"
    assert version in ("J", "K")
    plan.assemble(
        version, plan.catalog, plan.idles, connect, adjust if version == "K" else None
    )
