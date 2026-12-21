"""Render controls and treatments with exactly the same face source and audio."""

import hashlib
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from common import baseline, cases, portrait, previous, r, root
from contact import ease, stabilize
from mine import here
from policy import route
from route import choose
from scipy.ndimage import gaussian_filter1d


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plans(parts):
    old = json.loads(Path("scripts/gv08/bank.json").read_bytes())
    new = json.loads((here / "bank.json").read_bytes())
    rng = random.Random(810)
    history = []
    result = []
    for part in parts:
        k = part["key"]
        control = choose(cases[k][0], old, history, rng)["clip"]
        result.append({**part, "old": control, **route(cases[k][0], new, result)})
    return result


def open_take(clip):
    path = root / "bank" / clip / "matched.mp4"
    if not path.exists():
        path = previous.path_for(clip)
    frames = [
        cv2.resize(f, (384, 672), interpolation=cv2.INTER_AREA)
        for f in r.read_frames(path)
    ]
    return frames, r.get_track(path)


def bridge(a, b, t):
    # Align the moving silhouettes before mixing. Only use this across a short pause.
    h, w = a.shape[:2]

    def small(f):
        return cv2.resize(
            cv2.cvtColor(f, cv2.COLOR_BGR2GRAY),
            (w // 2, h // 2),
            interpolation=cv2.INTER_AREA,
        )

    x, y = small(a), small(b)

    def warp(f, source, target, fraction):
        flow = cv2.calcOpticalFlowFarneback(
            source, target, None, 0.5, 3, 21, 3, 5, 1.2, 0
        )
        flow = cv2.resize(flow, (w, h)) * 2
        yy, xx = np.mgrid[:h, :w].astype("float32")
        return cv2.remap(
            f,
            (xx - fraction * flow[:, :, 0]).astype("float32"),
            (yy - fraction * flow[:, :, 1]).astype("float32"),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )

    return cv2.addWeighted(warp(a, x, y, t), 1 - t, warp(b, y, x, 1 - t), t, 0)


def sequence(part, variant):
    if variant == "old":
        return baseline(part, part["old"])
    frames, anchors = open_take(part["new"])
    n = part["count"]
    # Keep live motion through pauses. Tail frames are interpolated at source timestamps.
    ids = np.linspace(0, len(frames) - 1, n)
    if variant == "raw":
        js = ids.round().astype(int)
        return [frames[i] for i in js], anchors[js]
    if variant in ("flow", "wide", "final") and part["new"] in (
        "glad",
        "turn",
        "pause",
    ):
        idle = cv2.resize(next(r.read_frames(r.source("", "idle"))), (384, 672))
        frames = [previous.correct(f, idle) for f in frames]
    frames = stabilize(frames)
    if variant == "fixed":
        return [frames[i] for i in ids.round().astype(int)], anchors[
            ids.round().astype(int)
        ]
    start, end = part["voiced"]
    # Blend towards original timing, keeping the arm stroke within the voiced interval.
    goal = np.interp(
        np.arange(n),
        [0, max(1, start - 3), min(n - 2, end + 8), n - 1],
        [0, 3, len(frames) - 4, len(frames) - 1],
    )
    ids = ids * 0.55 + goal * 0.45
    if variant == "final":
        # Reserve the pause for release, never for the peak of a returning hand.
        t = np.arange(n)
        release = (
            16
            if part["new"] in {"heart", "legacy-explain", "beat4", "glad", "turn"}
            else 10
        )
        stop = n - release
        warped = np.interp(
            t, [0, 6, stop, n - 1], [0, 2, len(frames) - 3, len(frames) - 1]
        )
        ids = gaussian_filter1d(warped, 2.0)
    out = []
    track = []
    for j in ids:
        i = int(j)
        f = j - i
        k = min(i + 1, len(frames) - 1)
        # Avoid double hands where a wrist travels rapidly between samples.
        if (
            variant in ("flow", "wide", "final")
            and 0.12 < f < 0.88
            and cv2.absdiff(frames[i][145:420], frames[k][145:420]).mean() > 1.6
        ):
            out.append(bridge(frames[i], frames[k], f))
        else:
            out.append(cv2.addWeighted(frames[i], 1 - f, frames[k], f, 0))
        track.append(anchors[i] * (1 - f) + anchors[k] * f)
    return out, np.array(track)


def render(variant, plan):
    if variant not in {"old", "raw", "fixed", "firstpass", "flow", "wide", "final"}:
        raise ValueError("unknown comparison")
    dest = root / (variant + ".mp4")
    enc = r.encoder(dest, 432, 768, root / "speech.wav")
    last = None
    pending = []
    for part in plan:
        key = part["key"]
        print(variant, key, flush=True)
        faces = np.load(root / key / "faces.npy", mmap_mode="r")
        frames, anchors = sequence(part, variant)
        assert len(faces) == len(frames) == part["count"]
        for i, (img, face, a) in enumerate(zip(frames, faces, anchors, strict=True)):
            now = portrait(img, face, a)
            if variant in ("wide", "final"):
                if i == 0 and pending:
                    for offset, prior in enumerate(pending):
                        enc.stdin.write(
                            bridge(prior, now, float(ease((offset + 1) / 14))).tobytes()
                        )
                    pending = []
                if last is not None and i < 7:
                    now = bridge(last, now, float(ease((i + 7) / 14)))
                if i >= len(frames) - 6 and part != plan[-1]:
                    pending.append(now)
                    continue
            if last is not None and variant in ("fixed", "firstpass", "flow") and i < 7:
                weight = float(ease((i + 1) / 8))
                now = (
                    bridge(last, now, weight)
                    if variant == "flow"
                    else cv2.addWeighted(last, 1 - weight, now, weight, 0)
                )
            enc.stdin.write(now.tobytes())
        last = now
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("encoding failed")
    print(variant, digest(dest), flush=True)


if __name__ == "__main__":
    plan = plans(json.loads((root / "layout.json").read_bytes()))
    (root / "plan.json").write_text(json.dumps(plan, indent=2))
    for variant in sys.argv[1:] or ["old", "raw", "fixed", "final"]:
        render(variant, plan)
