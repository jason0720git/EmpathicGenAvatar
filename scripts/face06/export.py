import subprocess, cv2, hashlib, json, shutil
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe

p = Path("artifacts/face06")
web = Path("apps/web/public/face05/media/f06")
web.mkdir(exist_ok=True, parents=True)


def encode(*args):
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-y",
            "-loglevel",
            "error",
            *map(str, args),
            "-vcodec",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "faststart",
            str(target),
        ],
        check=True,
    )


def validate(f):
    c = cv2.VideoCapture(str(f))
    assert c.get(7) == 117 and c.get(5) == 25, (f, c.get(7), c.get(5))
    c.release()


for k in ["K06", "K04"]:
    target = web / (k + ".mp4")
    encode("-i", p / target.name)
    for wav in sorted(p.glob("*.wav"), reverse=True):
        prefix = k + "-" + wav.stem + "-"
        inputs = []
        for m in ["d0", "d1", "m0", "m1"]:
            target = web / (prefix + m + ".mp4")
            src = p / target.name
            validate(src)
            inputs.extend(["-i", src])
            encode("-i", src, "-i", wav, "-map", "0:v", "-map", "1:a")
        target = web / (prefix + "all.mp4")
        encode(
            *inputs,
            "-i",
            wav,
            "-filter_complex",
            "[0:v][1:v][2:v][3:v]hstack=inputs=4[v]",
            "-map",
            "[v]",
            "-map",
            "4:a"
        )
        validate(target)
        print(target, flush=True)
