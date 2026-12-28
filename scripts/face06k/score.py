"""Score actual encodes, including matched audio, and export the A/B/C comparison."""

import json
import subprocess as sp
import sys
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe
from pilot import j, p

sys.path.insert(0, "scripts/face06e")
from sync import audio, offset, pcm

dest = Path("apps/web/public/face05/media/j")
full = sys.argv[1:] == ["BE"]
n = 3510 if full else 1170
folder = p / "full" if full else p
prefix = "07-full-" if full else "07-"
wav = j / "both.wav" if full else p / "mix.wav"


def encode(modes):
    arrays = [np.load(folder / (m + ".npy"), mmap_mode="r") for m in modes]
    target = dest / (prefix + modes + ".mp4")
    cmd = [
        get_ffmpeg_exe(),
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{320 * len(modes)}x400",
        "-r",
        "25",
        "-i",
        "-",
        "-i",
        str(wav),
        "-c:v",
        "libx264",
        "-crf",
        "13",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(target),
    ]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        for row in zip(*arrays):
            frame = np.hstack(row)
            if len(modes) > 1:
                for i, m in enumerate(modes):
                    cv2.putText(
                        frame,
                        m,
                        (i * 320 + 12, 380),
                        0,
                        0.7,
                        (255, 255, 255),
                        2,
                        cv2.LINE_AA,
                    )
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        assert proc.wait() == 0
    assert abs(offset(audio(target), pcm(wav))) < 1
    return target


def measure(path, det, start=0):
    cap = cv2.VideoCapture(str(path))
    assert cap.get(5) == 25
    cap.set(1, start)
    rows = []
    prior = None
    for i in range(n):
        ok, frame = cap.read()
        assert ok
        rgb = cv2.cvtColor(frame[-400:], cv2.COLOR_BGR2RGB)
        face = det.detect(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ).face_landmarks
        assert len(face) == 1, (path, i)
        pts = np.array([(v.x * 320, v.y * 400) for v in face[0]])

        def dist(a, b, pts=pts):
            return np.linalg.norm(pts[a] - pts[b])

        roi = rgb[70:240, 80:240].astype(float)
        rows.append(
            [
                *pts[1],
                dist(13, 14),
                dist(61, 291),
                dist(159, 145) / dist(33, 133),
                np.abs(roi - prior).mean() if i else 0,
            ]
        )
        prior = roi
    cap.release()
    x = np.array(rows)
    np.savetxt(folder / (path.stem + ".csv"), x)
    t = np.arange(1, len(x) - 1)
    edge = np.min(abs(t[:, None] - np.arange(117, n, 117)), axis=1) <= 5
    acc = np.linalg.norm(np.diff(x[:, :2], n=2, axis=0), axis=1)
    stops = []
    for b, beat in enumerate(
        json.loads(
            (folder / "beats.json" if full else j / "level2/beats.json").read_bytes()
        )
    ):
        for ch, sec, q in beat["anchors"]:
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                k = b * 117 + round(sec * 25)
                stops.append(
                    [ch, k, float(min(x[k - 3 : k, 2])), float(max(x[k : k + 4, 2]))]
                )

    def pct(a):
        return float(np.percentile(a, 95))

    return {
        "edge": pct(acc[edge]),
        "other": pct(acc[~edge]),
        "pixel": pct(x[t[edge], 5]),
        "span": float(np.linalg.norm(np.ptp(x[:, :2], axis=0))),
        "open": pct(x[:, 2]),
        "blink": int(sum(x[:, 4] < 0.17)),
        "hits": sum(a < 1.5 and b > 2 for _, _, a, b in stops),
        "events": stops,
    }


if __name__ == "__main__":
    sp.run([sys.executable, "scripts/face02/policy.py", "guard"], check=True)
    if not full:
        sp.run(
            [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-y",
                "-ss",
                "93.6",
                "-i",
                str(j / "both.wav"),
                "-t",
                "46.8",
                str(wav),
            ],
            check=True,
        )
    v = mp.tasks.vision
    opt = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
    modes = sys.argv[1] if len(sys.argv) > 1 else "ABC"
    out = {}
    with v.FaceLandmarker.create_from_options(opt) as det:
        for m in modes:
            out[m] = measure(encode(m), det)
            print(m, out[m], flush=True)
        if modes == "ABC":
            out["H05"] = measure(dest / "main-final.mp4", det, 2340)
    encode("BE" if full else "ABC" if modes == "ABC" else "CDE")
    (folder / ("results.json" if modes == "ABC" else "follow.json")).write_text(
        json.dumps(out, indent=2)
    )


def diagnose():
    """Post hoc paired boundaries and high-pass flicker, no human quality labels."""
    for m in ("A", "B", "C", "D", "E", "main-final"):
        stem = "07-" + m if len(m) == 1 else m
        x = np.loadtxt(p / (stem + ".csv"))
        acc = np.linalg.norm(np.diff(x[:, :2], n=2, axis=0), axis=1)
        edges = np.arange(117, n, 117)
        peaks = np.array([acc[k - 6 : k + 5].max() for k in edges])
        cap = cv2.VideoCapture(str(dest / (stem + ".mp4")))
        if m == "main-final":
            cap.set(1, 2340)
        high = []
        for i in range(1170):
            ok, img = cap.read()
            assert ok
            roi = cv2.cvtColor(img[-400:][70:240, 80:240], cv2.COLOR_BGR2GRAY)
            high.append(cv2.Laplacian(roi, cv2.CV_32F))
        cap.release()
        flicker = np.abs(np.diff(high, axis=0)).mean(axis=(1, 2))
        print(
            stem,
            "peak",
            peaks.round(2),
            "high-pass p95",
            round(np.percentile(flicker, 95), 3),
            "closed speech frames",
            sum((x[:, 2] < 1.5) & ((np.arange(1170) // 117) % 2 == 1)),
        )
        if m == "A":
            base = peaks
        else:
            print("fewer jumps", sum(peaks < base), "/9")


def long_audit():
    """Recompute from saved traces, with a separate first-ten split."""
    beats = json.loads((p / "full/beats.json").read_bytes())
    for mode in "BE":
        x = np.loadtxt(p / f"full/07-full-{mode}.csv")
        assert x.shape == (3510, 6) and np.isfinite(x).all()
        y = x[:, 2]
        acc = np.linalg.norm(np.diff(x[:, :2], n=2, axis=0), axis=1)
        targets = []
        others = []
        for b, beat in enumerate(beats):
            for ch, sec, q in beat["anchors"]:
                if q < 0.001:
                    continue
                k = b * 117 + round(sec * 25)
                if (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                    targets.append(
                        (k, min(y[k - 3 : k]) < 1.5 and max(y[k : k + 4]) > 2)
                    )
                else:
                    others.append(k)
        for a, b in [(0, 2340), (2340, 3510)]:
            group = [hit for k, hit in targets if a <= k < b]
            print(mode, a, sum(group), len(group))
        # This is an activity proxy: adjacent final consonants can also close.
        keep = [k for k in others if all(abs(k - pos) > 5 for pos, _ in targets)]
        print(
            mode,
            "non-target",
            sum(y[k] < 1.5 for k in keep),
            len(keep),
            "missed",
            [k for k, hit in targets if not hit],
            "joins",
            [round(acc[k - 6 : k + 5].max(), 3) for k in (1170, 2340)],
        )
