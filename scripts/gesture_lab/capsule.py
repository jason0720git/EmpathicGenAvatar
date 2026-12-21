import numpy as np


def volume(j):
    """Approximate shaded capsules. No proprietary SMPL-X mesh."""
    img = np.zeros((672, 384, 3), np.uint8)

    def part(a, b, r):
        a = np.asarray(a)
        d = np.asarray(b) - a
        x, y = np.maximum(0, np.floor(np.minimum(a, b) - r - 1).astype(int))
        u, v = np.ceil(np.maximum(a, b) + r + 1).astype(int)
        crop = img[y:v, x:u]
        yy, xx = np.indices(crop.shape[:2])
        p = np.stack((xx + x, yy + y), axis=2) - a
        t = np.clip((p * d).sum(2) / max(1, d @ d), 0, 1)
        dist = ((p - t[:, :, None] * d) ** 2).sum(2) / r**2
        mask = dist <= 1
        intensity = 0.53 + 0.34 * np.sqrt(1 - dist[mask])
        crop[mask] = intensity[:, None] * [255, 255, 242]

    for i in (8, 11):
        part(j[i], j[i + 1], 23)
        part(j[i + 1], j[i + 2], 16)
        part(j[i + 2], j[i + 2] + [0, 16], 13)
    hip = (j[8] + j[11]) / 2
    part(j[1], hip, 45)
    part(j[2] + [-12, 0], j[5] + [12, 0], 23)
    part(j[0], j[1], 17)
    part(j[0] - [0, 18], j[0] + [0, 2], 30)
    for i in (2, 5):
        part(j[i], j[i + 1], 14)
        part(j[i + 1], j[i + 2], 11)
        d = j[i + 2] - j[i + 1]
        part(j[i + 2], j[i + 2] + d * 24 / max(1, np.linalg.norm(d)), 10)
    return img
