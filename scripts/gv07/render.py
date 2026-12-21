"""Paired video production, event alignment, and hidden-order playback."""

import hashlib
import itertools
import json
import random
import re
import subprocess
import time
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from measure import cases, root
from scipy.ndimage import gaussian_filter1d

assets = json.loads(Path("apps/web/public/sera-body/anchors.json").read_bytes())
ff = imageio_ffmpeg.get_ffmpeg_exe()
web = Path("apps/web/public/gv07/media")


def order_map():
    orders = list(itertools.permutations("ABC"))
    random.Random(17071).shuffle(orders)
    return dict(zip(cases, orders, strict=True))


def intent(text):
    for k, phrase in [
        ("sorry", "미안|죄송|사과드"),
        ("joy", "축하|해내셨|합격"),
        ("comfort", "괜찮|힘드|쉬어|고생"),
        ("compare", "다른 하나|반면|비교|차이"),
        ("surprise", "어머|벌써|놀라|세상에"),
        ("ask", "어떤|어디|무엇|까요|세요[?]"),
    ]:
        if re.search(phrase, text):
            return k
    return "plain"


def selection(bank):
    rng = random.Random(701)
    pool = bank["small"]
    prev = []
    selected = {}
    for k, (text, *_) in cases.items():
        eligible = (
            [p for p in pool if p not in prev[-min(2, len(pool) - 1) :]]
            if len(pool) > 1
            else pool
        )
        a = rng.choice(eligible)
        prev.append(a)
        group = intent(text)
        options = bank.get(group, [])
        b = options[0] if options else "idle"
        selected[k] = {
            "A": a,
            "B": b,
            "C": "matched",
            "intent": group,
            "fallback": not options,
        }
    return selected


def source(key, clip):
    if clip == "matched":
        return root / key / "matched.mp4"
    if clip in assets["clips"]:
        return Path("apps/web/public/sera-body") / (clip + ".mp4")
    if clip in ("beat4", "greet", "explain"):
        return next(Path("../tmp/sera-video-probe").glob("study" + clip + "-*.mp4"))
    return root / "bank" / (clip + ".mp4")


def get_track(path):
    if path.stem in assets["clips"]:
        return np.asarray(assets["clips"][path.stem]["anchors"])
    marks = np.load(
        path.with_suffix(".npy")
        if path.parent.name != "sera-video-probe"
        else Path("artifacts/gv06") / (path.stem.split("-")[0][5:] + ".npy")
    )
    eyes = marks[:, [2, 5], :2].mean(1)
    anchors = np.tile(assets["master"], (len(eyes), 1))
    # Correct drift against original master, including the raised-arm initial pose.
    base = np.load("artifacts/gv06/idle.npy")[0, [2, 5], :2].mean(0)
    anchors[:, :2] += gaussian_filter1d(eyes - base, 2, axis=0)
    return anchors


def encoder(path, w, h, wav):
    return subprocess.Popen(
        [
            ff,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{w}x{h}",
            "-r",
            "25",
            "-i",
            "-",
            "-i",
            str(wav),
            "-c:v",
            "libx264",
            "-threads",
            "5",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(path),
        ],
        stdin=subprocess.PIPE,
    )


def read_frames(path):
    cap = cv2.VideoCapture(str(path))
    while True:
        ok, x = cap.read()
        if not ok:
            break
        yield x
    cap.release()


def render(k, clip, variant, faces, raw, folder, *, path=None, schedule=None):
    path = path or source(k, clip)
    anchors = get_track(path)
    frames = list(read_frames(path))
    assert len(anchors) == len(frames)
    signal = np.pad(np.frombuffer(raw, "<i2").astype(float), (0, 480)).reshape(117, 640)
    level = np.sqrt((signal**2).mean(1))
    active = np.where(level > level.max() * 0.04)[0]
    start, end = (
        (0, 116)
        if variant == "C"
        else (max(0, active[0] - 4), min(116, active[-1] + 6))
    )
    if schedule:
        frames, anchors, start, end = schedule(frames, anchors, level)
    x, y, width, angle = assets["portrait"]
    yy, xx = np.mgrid[:640, :512]
    mask = np.clip((0.98 - np.hypot(xx - 257, yy - 222) / 242) / 0.30, 0, 1).astype(
        "float32"
    )
    dest = folder / f"{variant}.mp4"
    enc = encoder(dest, 432, 768, folder / "audio.wav")
    ids = []
    costs = []
    for i, face in enumerate(faces):
        stamp = time.perf_counter()
        u = np.clip((i - 25 - start) / (end - start), 0, 1)
        j = i if schedule else round(u * (len(frames) - 1))
        ids.append(j)
        img = cv2.resize(frames[j], (432, 768), interpolation=cv2.INTER_LINEAR)
        ax, ay, aw, aa = anchors[j]
        mat = cv2.getRotationMatrix2D(
            (512 * x, 640 * y), np.degrees(angle - aa), aw * 432 / (width * 512)
        )
        mat[:, 2] += [ax * 432 - 512 * x, ay * 768 - 640 * y]
        blend = cv2.warpAffine(mask, mat, (432, 240))[:, :, None]
        img[:240] = (
            img[:240] * (1 - blend) + cv2.warpAffine(face, mat, (432, 240)) * blend
        )
        costs.append(1000 * (time.perf_counter() - stamp))
        enc.stdin.write(img.tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    return {
        "clip": clip,
        "sha": hashlib.sha256(path.read_bytes()).hexdigest(),
        "p95_ms": np.percentile(costs, 95),
        "unique": len(set(ids)),
        "end": int(end),
        "start": int(start),
    }


def compare(k, plan, folder):
    d = root / k
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(d / "voice.wav")) as f:
        raw = f.readframes(74400)
    assert len(raw) == 148800
    with wave.open(str(folder / "audio.wav"), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(bytes(32000) + raw + bytes(32960))
    faces = [
        cv2.resize(
            cv2.imread(str(d / f"{i * 40}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )
        for i in range(167)
    ]
    info = {}
    for method in "ABC":
        info[method] = render(k, plan[method], method, faces, raw, folder)
    order = order_map()[k]
    return stack(folder, order, info)


def stack(folder, order, info):
    paths = [folder / (m + ".mp4") for m in order]
    cmd = [ff, "-v", "error", "-y"]
    for path in paths:
        cmd.extend(["-i", str(path)])
    dest = folder / "review.mp4"
    subprocess.run(
        cmd
        + [
            "-filter_complex",
            "".join(f"[{n}:v]" for n in range(len(order)))
            + f"hstack=inputs={len(order)}[v]",
            "-map",
            "[v]",
            "-map",
            "0:a",
            "-c:a",
            "copy",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        check=True,
    )
    for i, path in enumerate(paths + [dest]):
        pcm = subprocess.check_output(
            [ff, "-v", "error", "-i", str(path), "-map", "0:a", "-f", "s16le", "-"]
        )
        if i == 0:
            ref = pcm
        assert len(pcm) >= 167 * 1280 and pcm == ref
        v = cv2.VideoCapture(str(path))
        assert v.get(3) == 432 * (len(order) if path == dest else 1)
        assert v.get(5) == 25 and sum(1 for _ in iter(v.grab, False)) == 167
        v.release()
    info.update(
        order=order,
        pcm=hashlib.sha256(ref).hexdigest(),
        review=hashlib.sha256(dest.read_bytes()).hexdigest(),
    )
    (folder / "receipt.json").write_text(json.dumps(info))
    return info


if __name__ == "__main__":
    bank = json.loads(Path("scripts/gv07/accepted.json").read_bytes())
    selected = selection(bank)
    for k in cases:
        dest = root / k / "paired"
        print(k, flush=True)
        compare(k, selected[k], dest)
    (root / "selected.json").write_text(json.dumps(selected))
