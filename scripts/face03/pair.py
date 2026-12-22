import hashlib
import json
import subprocess
import sys
import wave

import imageio_ffmpeg
import numpy as np
from render import dest, guard, make, root

web = root / "apps/web/public/face03/media"


def pair(key, v):
    guard()
    dirs = [
        dest / (key + "-" + variant)
        for variant in (("base" if v in ("raw", "soft") else "control"), v)
    ]
    src = root / "artifacts/face01" / key
    target = web / f"{key}-{v}.mp4"
    web.mkdir(parents=True, exist_ok=True)
    for folder, variant in zip(
        dirs, (("base" if v in ("raw", "soft") else "control"), v)
    ):
        job = json.loads((folder / "ok.json").read_bytes())
        expected = make(key, variant)
        if job != expected or len(list(folder.glob("*.jpg"))) != 167:
            raise ValueError(folder)
        assert (
            hashlib.sha256((folder / "voice.wav").read_bytes()).hexdigest()
            == job["sha"]
        )
    with wave.open(str(src / "voice.wav")) as f:
        pcm = f.readframes(f.getnframes())
    with wave.open(str(src / "aligned.wav")) as f:
        assert f.readframes(f.getnframes()) == bytes(32000) + pcm + bytes(32960)
    if not target.exists():
        args = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y"]
        for folder in dirs:
            args += ["-framerate", "25", "-i", str(folder / "%d.jpg")]
        filt = "scale=512:640,crop=512:544:0:0,setsar=1"
        args += [
            "-i",
            str(src / "aligned.wav"),
            "-filter_complex",
            f"[0:v]{filt}[a];[1:v]{filt}[b];[a][b]hstack=inputs=2",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-threads",
            "6",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            str(target),
        ]
        subprocess.run(args, check=True)
    return target


def measure(key, v, model):
    import cv2
    from measure import features

    p = pair(key, v)
    cap = cv2.VideoCapture(str(p))
    assert cap.get(7) == 167 and cap.get(5) == 25
    samples = []
    for i in range(167):
        ok, frame = cap.read()
        assert ok and frame.shape == (544, 1024, 3)
        samples.append([features(model, im) for im in np.split(frame, 2, axis=1)])
    cap.release()
    a = np.array(samples)
    np.save(dest / (p.stem + ".npy"), a)
    x = a[25:142]
    span = np.ptp(np.percentile(x, [5, 95], axis=0), axis=0)
    r = {
        "jaw": np.abs(x[:, 0, 17] - x[:, 1, 17]).mean(),
        "smile": np.abs(x[:, 0, 8] - x[:, 1, 8]).mean(),
        "gaze": np.abs(x[:, 0, 12] - x[:, 1, 12]).mean(),
        "pitch": span[:, 15],
        "yaw": span[:, 14],
        "roll": span[:, 16],
        "speed": np.max(np.abs(np.diff(a[:, :, 14:17], axis=0)), axis=(0, 2)),
        "blink": np.abs(x[:, 0, 11] - x[:, 1, 11]).mean(),
    }
    result = {k: np.round(val, 5).tolist() for k, val in r.items()}
    (dest / (p.stem + ".json")).write_text(json.dumps(result))
    print(key, v, result, flush=True)


if __name__ == "__main__":
    import os

    os.chdir(root)
    sys.path.insert(0, str(root / "scripts/face01"))
    from measure import detector

    with detector() as m:
        for k in sys.argv[2:]:
            measure(k, sys.argv[1], m)
