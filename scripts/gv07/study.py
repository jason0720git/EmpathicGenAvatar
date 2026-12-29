"""07 dialogue study and manifest-only speaker diagnostic. No human media are decoded."""

import struct
import subprocess
import sys
from pathlib import Path


def names(path):
    with path.open("rb") as f:
        f.seek(-98, 2)
        t = f.read()
        if t.startswith(b"PK\x06\x06"):
            n, size = struct.unpack_from("<QQ", t, 32)
            end = 98
        else:
            n, size = struct.unpack_from("<HI", t, 86)
            end = 22
        f.seek(-size - end, 2)
        b = f.read(size)
    i = 0
    for _ in range(n):
        assert b[i : i + 4] == b"PK\x01\x02"
        a, c, d = struct.unpack_from("<HHH", b, i + 28)
        name = b[i + 46 : i + 46 + a].decode()
        i += 46 + a + c + d
        if name.endswith(".wav"):
            yield tuple(Path(name).stem.split("_"))
    assert i == size


def gate():
    subprocess.run([sys.executable, "scripts/face02/policy.py", "guard"], check=True)
    root = Path("E:/__DATASET__/KOR_VOICE_3DFACE")
    train, val = [list(names(next(root.rglob(k + ".zip")))) for k in ("TS", "VS")]

    def overlaps(a, b):
        return [len({x[i] for x in a} & {x[i] for x in b}) for i in (0, 1)]

    print("official", len(train), len(val), overlaps(train, val))
    pool = train + val
    ids = sorted({x[0] for x in pool})
    assert len(ids) == 10 and len(set(pool)) == 4500
    parts = [
        [x for x in pool if x[0] in group] for group in [ids[:6], ids[6:8], ids[8:]]
    ]
    print(
        "diagnostic only",
        list(map(len, parts)),
        [
            overlaps(a, b)
            for a, b in [
                (parts[0], parts[1]),
                (parts[0], parts[2]),
                (parts[1], parts[2]),
            ]
        ],
    )


root = Path("artifacts/gv07")
root.mkdir(parents=True, exist_ok=True)
flash = Path("artifacts/flash")


def flashhead(mode):
    import time

    assert mode in ("lite", "pro")
    start = time.perf_counter()
    subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            "HF_HUB_OFFLINE=1",
            "genava07flash",
            "python",
            "-u",
            "generate_video.py",
            "--ckpt_dir",
            "models/SoulX-FlashHead-1_3B",
            "--wav2vec_dir",
            "models/wav2vec2-base-960h",
            "--model_type",
            mode,
            "--cond_image",
            "07.png",
            "--audio_path",
            "07.wav",
            "--audio_encode_mode",
            "stream",
            "--base_seed",
            "42",
            "--save_file",
            "/study/" + mode + ".mp4",
        ],
        check=True,
    )
    print(mode, time.perf_counter() - start)


def ditto(modes):
    import numpy as np
    from imageio_ffmpeg import get_ffmpeg_exe

    c = "empathic-avatar-avatar-worker-trt10-1"
    folder = "/tmp/gv701"

    def run(*args):
        subprocess.run(args, check=True)

    run("docker", "exec", c, "mkdir", "-p", folder)
    for f in [
        "artifacts/face06k/07.png",
        "artifacts/face06j/level2/long.wav",
        "artifacts/face06j/level2/beats.json",
        "scripts/face06e/live.py",
        "scripts/face06j/korean.py",
        "scripts/face06k/pilot.py",
        "scripts/gv07/gestures.py",
    ]:
        run("docker", "cp", f, c + ":" + folder + "/")
    for mode in modes:
        assert mode in ("head", "bank", "base", "hybrid")
        if mode == "hybrid":
            run(
                get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(flash / "pro.mp4"),
                "-vf",
                "crop=408:510:52:0,scale=320:400",
                "-an",
                "-crf",
                "12",
                str(root / "clip.mp4"),
            )
            run("docker", "cp", str(root / "clip.mp4"), c + ":" + folder + "/")
        run(
            "docker",
            "exec",
            "-e",
            "PYTHONPATH=/worker:/opt/ditto",
            c,
            "python",
            "-u",
            folder + "/gestures.py",
            mode,
        )
        run("docker", "cp", c + ":" + folder + "/E.npy", str(root / (mode + ".npy")))
        if mode != "base":
            run("docker", "cp", c + ":" + folder + "/" + mode + ".csv", str(root))
        x = np.load(root / (mode + ".npy"), mmap_mode="r")
        assert x.shape == (1170, 400, 320, 3)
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
            "320x400",
            "-r",
            "25",
            "-i",
            "-",
            "-i",
            "artifacts/face06k/mix.wav",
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
            str(root / (mode + ".mp4")),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            for frame in x:
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            assert proc.wait() == 0


def source(mode):
    return (flash if mode in ("lite", "pro") else root) / (mode + ".mp4")


def trace(mode):
    import cv2
    import mediapipe as mp
    import numpy as np

    cap = cv2.VideoCapture(str(source(mode)))
    assert cap.get(5) == 25 and cap.get(7) >= 1170
    v = mp.tasks.vision
    opt = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
    rows = []
    prev = None
    with v.FaceLandmarker.create_from_options(opt) as detector:
        for i in range(1170):
            ok, frame = cap.read()
            assert ok
            # Compare a centered 320 square; the full original is kept for review.
            h, w = frame.shape[:2]
            assert h >= w
            rgb = cv2.cvtColor(
                cv2.resize(
                    frame[(h - w) // 2 : (h + w) // 2],
                    (320, 320),
                    interpolation=cv2.INTER_AREA,
                ),
                cv2.COLOR_BGR2RGB,
            )
            faces = detector.detect(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ).face_landmarks
            assert len(faces) == 1, (mode, i)
            xy = 320 * np.array([(u.x, u.y) for u in faces[0]])

            def d(a, b, points=xy):
                return np.linalg.norm(points[a] - points[b])

            eye = d(33, 263)
            iris = np.mean(
                [
                    (xy[k, 0] - (xy[l, 0] + xy[r, 0]) / 2) / d(l, r)
                    for k, l, r in [(468, 33, 133), (473, 362, 263)]
                ]
            )
            shoulder = rgb[260:300, 30:290].astype(float)
            rows.append(
                [
                    *xy[1],
                    d(13, 14),
                    eye,
                    d(159, 145) / d(33, 133),
                    iris,
                    d(105, 159) / eye,
                    d(61, 291) / eye,
                    np.abs(shoulder - prev).mean() if i else 0,
                ]
            )
            prev = shoulder
    np.savetxt(root / (mode + ".txt"), rows)
    cap.release()


def stats(mode):
    import json

    import numpy as np

    x = np.loadtxt(root / (mode + ".txt"))
    assert x.shape == (1170, 9) and np.isfinite(x).all()
    t = np.arange(len(x))
    idle = (t // 117) % 2 == 0
    edge = np.min(abs(t[:, None] - np.arange(117, 1170, 117)), axis=1) <= 5
    accel = np.linalg.norm(np.diff(x[:, :2], n=2, axis=0), axis=1)
    centers = json.loads(Path("artifacts/face06j/level2/beats.json").read_bytes())
    hits = []
    for b, row in enumerate(centers):
        for ch, sec, q in row["anchors"]:
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                k = b * 117 + round(sec * 25)
                hits.append((ch, k))

    def evaluate(gap):
        return [
            k
            for ch, k in hits
            if not (min(gap[k - 3 : k]) < 1.5 and max(gap[k : k + 4]) > 2)
        ]

    assert len(hits) == 8
    span = np.linalg.norm(np.ptp(x[idle, :2], axis=0))
    gap = x[:, 2] * 70 / np.median(x[:, 3])
    return {
        "miss": evaluate(x[:, 2]),
        "scaled_miss": evaluate(gap),
        "eyes": np.median(x[:, 3]),
        "idle_open": int(sum(gap[idle] > 2)),
        "idle_frames": int(idle.sum()),
        "edge": np.percentile(accel[edge[1:-1]], 95),
        "other": np.percentile(accel[~edge[1:-1]], 95),
        "span": span,
        "blink": int(sum(x[:, 4] < 0.17)),
        "shoulder": np.median(x[idle, 8]),
    }


def report():
    import json

    import numpy as np

    out = {}
    for name in ("base", "head", "bank", "lite", "pro", "hybrid"):
        if not source(name).is_file():
            continue
        trace(name)
        out[name] = stats(name)
        print(name, out[name], flush=True)
    if "bank" in out and "head" in out:
        ctrl = np.loadtxt(root / "bank.csv")
        base = np.loadtxt(root / "head.txt")
        x = np.loadtxt(root / "bank.txt")
        for a, b in [(3, 5), (6, 6), (5, 7)]:
            mask = (abs(ctrl[:, a]) > 0.02) & (x[:, 4] > 0.17)
            print(
                "control",
                a,
                "observed",
                b,
                int(mask.sum()),
                np.corrcoef(ctrl[mask, a], (x - base)[mask, b])[0, 1],
                flush=True,
            )
    (root / "summary.json").write_text(json.dumps(out, indent=2))


def preview():
    """Render silent matched comparisons, plus a MAIN-only 25fps review with dialogue."""

    import cv2
    import numpy as np
    from imageio_ffmpeg import get_ffmpeg_exe
    from PIL import Image, ImageDraw, ImageFont

    dest = Path("apps/web/public/face05/media/j")
    approved = Path.home() / "AppData/Local/ResearchHub/lab/preview-v1/approved"
    dest.mkdir(exist_ok=True, parents=True)
    approved.mkdir(exist_ok=True, parents=True)
    modes = ["base", "bank", "lite", "pro", "head", "hybrid"]
    names = [
        "6-9 · 기존 07",
        "7-1 · 표정 + 시선",
        "FlashHead Lite",
        "FlashHead Pro",
        "7-1 · 고개만",
        "Pro + 제어",
    ]
    caps = [cv2.VideoCapture(str(source(k))) for k in modes]

    def strip(width, height, title, side, color):
        pic = Image.new("RGB", (width, height), "#102127")
        draw = ImageDraw.Draw(pic)
        font = ImageFont.truetype(
            "C:/Windows/Fonts/malgunbd.ttf", 17 if height < 40 else 20
        )
        draw.text((11, height // 2 - 1), title, anchor="lm", fill=color, font=font)
        draw.text(
            (width - 11, height // 2 - 1), side, anchor="rm", fill="#B7CED2", font=font
        )
        return np.array(pic)

    labels = [
        strip(320, 36, name, "", "#98F2D7" if i in (1, 5) else "#F7F7F2")
        for i, name in enumerate(names)
    ]
    sections = ["식사 제안", "발표 축하", "예약 안내", "공감", "다음 약속"]
    headers = [
        strip(
            640,
            46,
            "07   /   " + sections[i // 2],
            ("경청" if i % 2 == 0 else "발화") + "   ·   25 fps",
            "#FCFCF7",
        )
        for i in range(10)
    ]

    def start(path, size):
        return subprocess.Popen(
            [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-s",
                size,
                "-pix_fmt",
                "rgb24",
                "-r",
                "25",
                "-i",
                "-",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(path),
            ],
            stdin=subprocess.PIPE,
        )

    small = start(approved / "gv701.mp4", "640x758")
    large = start(root / "six.mp4", "960x712")
    sheets = []
    for i in range(1170):
        cells = []
        for cap, label in zip(caps, labels):
            ok, f = cap.read()
            assert ok
            h, w = f.shape[:2]
            rgb = cv2.cvtColor(
                cv2.resize(
                    f[(h - w) // 2 : (h + w) // 2],
                    (320, 320),
                    interpolation=cv2.INTER_AREA,
                ),
                cv2.COLOR_BGR2RGB,
            )
            cells.append(np.vstack([label, rgb]))
        large.stdin.write(
            np.vstack(
                [
                    np.hstack([cells[j] for j in group])
                    for group in [[0, 4, 1], [2, 3, 5]]
                ]
            ).tobytes()
        )
        if i in (303, 638, 761):
            sheets.append(np.hstack([cells[1], cells[5]]))
        # First compare two generators, then the added controls, on exact same time windows.
        if 234 <= i < 468 or 585 <= i < 702 or 702 <= i < 936:
            order = [0, 1, 2, 3] if i < 468 else [4, 1, 3, 5]
            small.stdin.write(
                np.vstack(
                    [
                        headers[i // 117],
                        np.hstack([cells[j] for j in order[:2]]),
                        np.hstack([cells[j] for j in order[2:]]),
                    ]
                ).tobytes()
            )
    for cap in caps:
        cap.release()
    for job in (large, small):
        job.stdin.close()
        assert job.wait() == 0
    Image.fromarray(np.vstack(sheets)).save(approved / "gv701.png")
    for m in ["bank", "hybrid", "pro", "lite"]:
        video = source(m)
        subprocess.run(
            [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-y",
                "-i",
                str(video),
                "-i",
                "artifacts/face06k/mix.wav",
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(dest / ("gv701-" + m + ".mp4")),
            ],
            check=True,
        )
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-y",
            "-i",
            str(root / "six.mp4"),
            "-i",
            "artifacts/face06k/mix.wav",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(dest / "gv701.mp4"),
        ],
        check=True,
    )


if __name__ == "__main__":
    subprocess.run([sys.executable, "scripts/face02/policy.py", "guard"], check=True)
    if sys.argv[1] == "score":
        report()
    elif sys.argv[1] == "ditto":
        ditto(sys.argv[2:])
    elif sys.argv[1] == "gate":
        gate()
    elif sys.argv[1] == "flash":
        for mode in sys.argv[2:]:
            flashhead(mode)
    elif sys.argv[1] == "preview":
        preview()
    else:
        raise SystemExit("Unknown study command")
