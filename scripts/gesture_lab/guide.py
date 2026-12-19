"""GV06. Project EMAGE arms and torso into a fixed camera, with foot contact."""

import json
import os
import wave
from pathlib import Path

import cv2
import numpy as np
from pose_index import out
from scipy.interpolate import interp1d
from scipy.spatial.transform import Rotation
from stabilize import process, read, skeleton

case = os.getenv("GV07_CASE")
base = out
if case:
    if case not in json.loads(Path("scripts/gv07/cases.json").read_bytes()):
        raise ValueError("unknown case")
    out = Path("artifacts/gv07") / case
    a = np.load(out / "emage.npy")
    with wave.open(str(out / "voice.wav")) as audio:
        x = np.frombuffer(audio.readframes(74400), "<i2").astype(float) / 32768
else:
    a, x = read("emage", "exact")
p = np.array(
    skeleton(
        Rotation.from_rotvec(process(a, x, 30, 85, -45).reshape(-1, 3))
        .as_matrix()
        .reshape(-1, 22, 3, 3)
    )
)[:, :, :2] * [1, -1]
# SMPL-X left appears at viewer right, MediaPipe left index is odd.
src = np.load(base / "idle.npy")[0, :, :2] * [384, 672]
idx = [0, 11, 13, 15, 12, 14, 16, 23, 25, 27, 24, 26, 28, 2, 5, 7, 8]
source = src[idx].copy()
source = np.insert(source, 1, (source[1] + source[4]) / 2, axis=0)


# neck, left arm, right arm, left leg, right leg, eyes and ears
def project(q):
    result = source.copy()
    for i, j in [(2, 16), (5, 17)]:
        result[i] += np.clip((q[j] - p[0, j]) * 3, -8, 8)
        for offset in (1, 2):
            vec = q[j + 2 * offset] - q[j + 2 * offset - 2]
            result[i + offset] = result[i + offset - 1] + vec * 3.25
    result[1] = (result[2] + result[5]) / 2
    result[8] += np.clip((q[1] - p[0, 1]) * 2, -5, 5)
    result[11] += np.clip((q[2] - p[0, 2]) * 2, -5, 5)
    return result


def draw(j):
    order = [0, 1, 5, 6, 7, 2, 3, 4, 11, 12, 13, 8, 9, 10, 15, 14, 17, 16]
    v = np.rint(j[order]).astype(int)
    links = [
        (1, 2),
        (1, 5),
        (2, 3),
        (3, 4),
        (5, 6),
        (6, 7),
        (1, 8),
        (8, 9),
        (9, 10),
        (1, 11),
        (11, 12),
        (12, 13),
        (1, 0),
        (0, 14),
        (14, 16),
        (0, 15),
        (15, 17),
    ]
    canvas = np.zeros((672, 384, 3), np.uint8)
    colors = cv2.cvtColor(
        np.uint8([[[i * 10, 255, 255] for i in range(18)]]), cv2.COLOR_HSV2RGB
    )[0]
    for i, (m, n) in enumerate(links):
        cv2.line(canvas, v[m], v[n], (colors[i] * 0.6).tolist(), 5, cv2.LINE_AA)
    for i, pt in enumerate(v):
        cv2.circle(canvas, pt, 4, colors[i].tolist(), -1)
    return canvas


seq = interp1d(np.arange(len(p)) / 30, p, axis=0)(np.minimum(np.arange(113) / 24, 4.6))
np.save(out / "guide.npy", np.stack([draw(source)] + [draw(project(q)) for q in seq]))
cv2.imwrite(str(out / "guide.jpg"), draw(project(seq[60]))[:, :, ::-1])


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


np.save(
    out / "dense-guide.npy",
    np.stack([volume(source)] + [volume(project(q)) for q in seq]),
)


def forward(q):
    v = project(q)
    for i, sign in [(2, -1), (5, 1)]:
        wrist = v[i + 2].copy()
        v[i + 1, 0] -= sign * 8
        v[i + 2, 0] = v[i + 1, 0] + sign * np.clip(
            sign * (wrist[0] - v[i + 1, 0]) + 32, 28, 79
        )
        v[i + 2, 1] = min(wrist[1] - 32, v[i + 1, 1] - 24)
    return v


np.save(
    out / "front-guide.npy",
    np.stack([volume(source)] + [volume(forward(q)) for q in seq]),
)

both = np.load(base / "both.npy")[:, :, :2] * [384, 672]
arms = [13, 15, 14, 16]
dist = np.linalg.norm(both[:, arms] - forward(seq[0])[[3, 4, 6, 7]], axis=2).mean(1)
best = int(dist.argmin())
ref = np.insert(both[best, idx], 1, (both[best, 11] + both[best, 12]) / 2, axis=0)
vid = cv2.VideoCapture("apps/web/public/sera-body/both.mp4")
vid.set(1, best)
ok, photo = vid.read()
assert ok
cv2.imwrite(str(out / "matched.png"), photo)
np.save(
    out / "matched-guide.npy",
    np.stack([volume(ref)] + [volume(forward(q)) for q in seq]),
)
print("matched reference frame", best)
