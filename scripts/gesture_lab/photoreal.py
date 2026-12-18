"""GV06. Register generated body takes to actual Ditto browser frames."""

import json
import subprocess
import time
import wave

import cv2
import imageio_ffmpeg
import numpy as np
from pose_index import body, clips, frames, out
from scipy.ndimage import gaussian_filter1d
from stabilize import process, read, sample, skeleton

assets = json.loads((body / "anchors.json").read_bytes())
fps = 25


def target(key, filtered=True):
    a, x = read("emage", key)
    if filtered:
        a = process(a, x, 30, 85, -45)
    n = 70 if key == "exact" else 96
    pts = np.asarray(skeleton(sample(a, 30, n)))[:, :, [0, 1]] * [1, -1]
    return features(pts, [16, 17, 18, 19, 20, 21])


def features(p, idx):
    p = p[:, idx]
    size = np.median(np.linalg.norm(p[:, 0] - p[:, 1], axis=-1))
    return (p[:, 2:] - p[:, [0, 1, 0, 1]]) / size


def track(k):
    p = np.load(out / (k + ".npy"))[:, :, :2]
    return features(
        gaussian_filter1d(p * [576, 1024], 1, axis=0), [11, 12, 13, 14, 15, 16]
    )


def stretch(a, n):
    t = np.linspace(0, len(a) - 1, n)
    return np.stack(
        [np.interp(t, np.arange(len(a)), b) for b in a.reshape(len(a), -1).T], 1
    )


def match(t, src):
    n = len(t)
    a = stretch(t, n)
    b = stretch(src, n)
    dist = np.linalg.norm(a[:, None] - b[None], axis=-1) / 2
    score = np.full((n, n), np.inf)
    parent = np.zeros((n, n), int)
    score[0, 0] = dist[0, 0]
    for i in range(1, n):
        for j in range(max(0, i - 6), min(n, i + 7)):
            prev = np.arange(max(0, j - 2), j + 1)
            costs = (
                score[i - 1, prev] + 0.025 * (prev - j + 1) ** 2 + 0.005 * abs(i - j)
            )
            idx = costs.argmin()
            parent[i, j] = prev[idx]
            score[i, j] = costs[idx] + dist[i, j]
    path = [n - 1]
    for i in range(n - 1, 0, -1):
        path.append(parent[i, path[-1]])
    path = gaussian_filter1d(np.array(path[::-1], float), 2)
    path = (path - path[0]) / (path[-1] - path[0]) * (n - 1)
    assert np.all(np.diff(path) > 0)
    aligned = np.stack([np.interp(path, np.arange(n), v) for v in b.T], 1)
    return {
        "fixed": dist.diagonal().mean(),
        "aligned": np.linalg.norm(a - aligned, axis=1).mean() / 2,
        "velocity": np.linalg.norm(np.diff(a - aligned, axis=0), axis=1).mean()
        * 15
        / 2,
        "path": (path / (n - 1)).tolist(),
    }


def select():
    bank = {
        k: track(k)
        for k in clips
        if k not in ["text", "direct", "fixed", "muted", "volume", "front", "matched"]
    }
    result = {}
    for key in ["exact", "conversation"]:
        for filtered in (False, True):
            start = time.perf_counter()
            t = target(key, filtered)
            scores = {k: match(t, v) for k, v in bank.items()}
            best = min(bank, key=lambda k: scores[k]["fixed"])
            result[key + str(filtered)] = {
                "best": best,
                "scores": scores,
                "ms": 1000 * (time.perf_counter() - start),
            }
            print(
                key,
                filtered,
                best,
                [
                    (k, round(s["fixed"], 3), round(s["aligned"], 3))
                    for k, s in scores.items()
                ],
            )
    (out / "scores.json").write_text(json.dumps(result))
    return result["exactTrue"]


def mux(name, w, h):
    return subprocess.Popen(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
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
            str(out / "dialog.wav"),
            "-c:v",
            "libx264",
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
            str(out / (name + ".mp4")),
        ],
        stdin=subprocess.PIPE,
    )


def compose(name, k, path, faces):
    movie = [
        cv2.resize(v, (576, 1024)) if v.shape[:2] != (1024, 576) else v
        for v in frames(k)
    ]
    values = assets["clips"].get(k)
    if values:
        anchors = np.array(values["anchors"])
    else:
        eyes = np.load(out / (k + ".npy"))[:, [2, 5], :2].mean(axis=1)
        anchors = np.tile(assets["master"], (len(eyes), 1))
        anchors[:, :2] += gaussian_filter1d(eyes - eyes[0], 2, axis=0)
    x, y, width, angle = assets["portrait"]
    yy, xx = np.mgrid[:640, :512]
    mask = np.clip((0.98 - np.hypot(xx - 257, yy - 222) / 242) / 0.30, 0, 1).astype(
        "float32"
    )
    costs = []
    encoder = mux(name, 576, 1024)
    ids = []
    for i, face in enumerate(faces):
        start = time.perf_counter()
        u = np.clip((i - 25) / 116, 0, 1)
        if name == "prefix":
            u = min(1, u * 116 / 25 * values["fps"] / (len(movie) - 1))
        j = round(np.interp(u, np.linspace(0, 1, len(path)), path) * (len(movie) - 1))
        ids.append(j)
        img = movie[j].copy()
        ax, ay, aw, aa = anchors[j]
        mat = cv2.getRotationMatrix2D(
            (512 * x, 640 * y), np.degrees(angle - aa), aw * 576 / (width * 512)
        )
        mat[:, 2] += [576 * ax - 512 * x, 1024 * ay - 640 * y]
        size = (576, 320)
        blend = cv2.warpAffine(mask, mat, size)[:, :, None]
        img[:320] = img[:320] * (1 - blend) + cv2.warpAffine(face, mat, size) * blend
        if name.startswith("raw_"):
            img = movie[j]
        costs.append(1000 * (time.perf_counter() - start))
        encoder.stdin.write(img.tobytes())
    encoder.stdin.close()
    assert encoder.wait() == 0
    return {
        "clip": k,
        "p95_ms": np.percentile(costs, 95),
        "unique": len(set(ids)),
        "jumps": int(max(np.diff(ids))),
    }


if __name__ == "__main__":
    with wave.open("artifacts/gv04/exact.wav") as wav:
        raw = wav.readframes(wav.getnframes())
    with wave.open(str(out / "dialog.wav"), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(32000) + raw + bytes(32960))
    timing = json.loads((out / "capture.json").read_text())
    assert [t for t, _ in timing] == list(range(0, 6680, 40))
    faces = [
        cv2.resize(
            cv2.imread(str(out / f"face{t}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )
        for t, _ in timing
    ]
    result = select()
    k = result["best"]
    cases = {
        "baseline": "both",
        "retrieval": k,
        "aligned": k,
        "prompt": "text",
        "idle": "idle",
    }
    first = json.loads((out / "prefix.json").read_text())["best"]
    if first in assets["clips"]:
        cases["prefix"] = first
    if "direct" in clips:
        cases["driven"] = "direct"
    for extra in ("fixed", "muted", "volume", "front", "matched"):
        if extra in clips:
            cases["take_" + extra] = extra
    if "front" in clips:
        cases["raw_front"] = "front"
    if "matched" in clips:
        cases["raw_matched"] = "matched"
    bench = {}
    for name, clip in cases.items():
        bench[name] = compose(
            name,
            clip,
            result["scores"][k]["path"] if name == "aligned" else [0, 1],
            faces,
        )
        print(name, bench[name], flush=True)
    (out / "bench.json").write_text(json.dumps(bench))
