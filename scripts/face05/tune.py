"""Causal correction. Coefficients calibrated once on sad1 development renders."""

import numpy as np


def correct(x, s, k, state=None, depth=None):
    out = []
    gaze, gate = state if state is not None else (0.0, 0.0)
    for row in x:
        y = np.array(row, float)
        sad = np.clip(row[12] * 3.5, 0, 1)
        y[:3] *= 0.54
        y[3] = np.clip(row[3] * 1.23, -0.28, 0.28)
        y[5:8] *= 1 - 0.82 * sad
        y[9] *= 1 - 0.78 * sad
        y[12] *= 0.68
        # Vertical offsets are positive up. Let gaze settle after the expression.
        if depth is None:
            depth = {"old": 0.34, "K04": 0.32, "K01": 0.32, "K06": 0.32}[s]
        gaze += 0.32 * (sad * depth - gaze)
        y[4] = np.clip(min(row[4], 0.018) - gaze, -0.38, 0.018)
        gate = 1.0 if row[13] >= 0.999 else gate * 0.72
        y[13] = gate
        out.append(y)
    if state is not None:
        state[:] = [gaze, gate]
    return np.array(out)
