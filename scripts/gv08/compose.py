"""Paired GV08 renderer. Old controls are reused byte for byte."""

import itertools
import json
import random
import shutil
import sys
import wave

import cv2
import numpy as np
from audit import here, r, root
from route import plan, test
from scipy.ndimage import gaussian_filter1d


def path_for(clip):
    if clip == "legacy-explain":
        return r.source("", "explain")
    path = root / "bank" / (clip + ".mp4")
    return path if path.exists() else r.source("", clip)


def correct(img, neutral):
    # Match the unoccluded background, skirt and blouse without moving pixels.
    def points(a):
        gray = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
        return np.array(
            [
                0,
                np.percentile(gray[310:384, 150:230], 12),
                np.median(gray[80:555, :23]),
                np.percentile(gray[148:228, 143:241], 82),
                255,
            ]
        )

    old = points(img)
    target = points(neutral)
    old[3] = min(254, old[3])
    target[3] = min(249, target[3])
    old[1] = max(1, old[1])
    if np.min(np.diff(old)) < 1:
        return img
    lut = np.interp(np.arange(256), old, target)
    fixed = cv2.LUT(img, lut.round().astype("uint8"))
    # Neutral black fabric and white blouse should not pulse magenta.
    gray = cv2.cvtColor(fixed, cv2.COLOR_BGR2GRAY)
    chroma = np.clip(
        np.minimum(gray.astype(float) - 35, 222 - gray.astype(float)) / 40, 0, 1
    )[:, :, None]
    fixed = (gray[:, :, None] * (1 - chroma) + fixed * chroma).astype("uint8")
    # Limit crushed blacks inside the stationary skirt, retaining bright hand pixels.
    region = fixed[274:447, 105:279]
    floor = np.minimum(neutral[274:447, 105:279], 18).astype(float)
    region[:] = np.maximum(region, floor).astype("uint8")
    # No side mask. Outstretched hands reach the frame edges.
    return fixed


def schedule(frames, anchors, level):
    idle = [cv2.resize(x, (384, 672)) for x in r.read_frames(r.source("", "idle"))]
    rest = r.get_track(r.source("", "idle"))
    frames = [correct(cv2.resize(x, (384, 672)), idle[0]) for x in frames]
    # One-frame flashes on the dark skirt. Keep moving skin and sleeve pixels.
    for i in range(1, len(frames) - 1):
        region = frames[i][290:443, 145:239]
        adjacent = np.stack([x[290:443, 145:239] for x in frames[i - 1 : i + 2]])
        dark = adjacent.max(axis=(0, 3)) < 70
        region[dark] = np.median(adjacent, axis=0)[dark].astype("uint8")
    voiced = np.flatnonzero(level > level.max() * 0.04)
    lo, hi = int(voiced[0]), int(voiced[-1])
    # Center on a nearby accent, keep the original motion tempo.
    strength = gaussian_filter1d(level, 3)
    accent = int(
        np.argmax(
            strength
            * np.exp(-0.5 * ((np.arange(len(level)) - (lo + hi) / 2) / 18) ** 2)
        )
    )
    start = int(
        np.clip(25 + accent - len(frames) // 2, 21, max(21, 28 + hi - len(frames)))
    )
    end = start + len(frames) - 1
    seq = []
    track = []
    for i in range(167):
        j = np.clip(i - start, 0, len(frames) - 1)
        distance = max(start - i, i - end, 0)
        idx = distance % (len(idle) - 1)
        if i < start:
            idx = (-distance) % (len(idle) - 1)
        alpha = np.clip((distance + 1) / 6, 0, 1)
        seq.append(cv2.addWeighted(frames[j], 1 - alpha, idle[idx], alpha, 0))
        track.append(anchors[j] * (1 - alpha) + rest[idx] * alpha)
    return seq, track, start - 25, end - 25


def run():
    bank = json.loads((here / "bank.json").read_bytes())
    test(bank)
    selected = plan(r.cases, bank)
    orders = list(itertools.permutations("ABC"))
    random.Random(8121).shuffle(orders)
    for (key, row), order in zip(selected.items(), orders, strict=True):
        folder = root / key
        if (folder / "receipt.json").exists():
            prior = json.loads((folder / "receipt.json").read_bytes())
            if (
                prior["route"] == row
                and "--reuse" in sys.argv
                and prior["C"]["sha"]
                == r.hashlib.sha256(path_for(row["clip"]).read_bytes()).hexdigest()
            ):
                continue
        folder.mkdir(exist_ok=True)
        src = r.root / key
        old = src / "paired"
        controls = json.loads((old / "receipt.json").read_bytes())
        for name in ("A.mp4", "B.mp4", "audio.wav"):
            shutil.copyfile(old / name, folder / name)
        with wave.open(str(src / "voice.wav")) as f:
            raw = f.readframes(74400)
        faces = [
            cv2.resize(
                cv2.imread(str(src / f"{i * 40}.jpg")),
                (512, 640),
                interpolation=cv2.INTER_AREA,
            )
            for i in range(167)
        ]
        clip = row["clip"]
        result = r.render(
            key, clip, "C", faces, raw, folder, path=path_for(clip), schedule=schedule
        )
        info = r.stack(
            folder,
            order,
            {"A": controls["A"], "B": controls["B"], "C": result, "route": row},
        )
        assert info["pcm"] == controls["pcm"]
        print(key, row, flush=True)


if __name__ == "__main__":
    run()
