from pathlib import Path
import subprocess, shutil, cv2, hashlib
from imageio_ffmpeg import get_ffmpeg_exe

p = Path("artifacts/face06b")
web = Path("apps/web/public/face05/media/b")
web.mkdir(exist_ok=True)
shutil.copy(p / "styles2.png", web)


def ff(*args):
    return subprocess.check_output(
        [get_ffmpeg_exe(), "-loglevel", "error", "-y", *map(str, args)]
    )


for k in ["K04", "K06", "H03"]:
    for s in ["sad1", "joy1"]:
        prefix = k + "-" + s + "-"
        items = []
        hashes = set()
        for i in [1, 2, 3]:
            name = prefix + str(i)
            src = p / (name + ".out.mp4")
            cap = cv2.VideoCapture(str(src))
            assert cap.get(7) == 117 and cap.get(5) == 25, src
            items.extend(["-i", src])
            ff(
                "-i",
                src,
                "-i",
                p / (s + ".wav"),
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                "-movflags",
                "faststart",
                web / (name + ".mp4"),
            )
        ff(
            *items,
            "-i",
            p / (s + ".wav"),
            "-filter_complex",
            "[0:v][1:v][2:v]hstack=inputs=3[v]",
            "-map",
            "[v]",
            "-map",
            "3:a",
            "-c:v",
            "libx264",
            "-crf",
            16,
            "-preset",
            "veryfast",
            "-movflags",
            "faststart",
            web / (prefix + "all.mp4")
        )
        for f in web.glob(prefix + "*.mp4"):
            hashes.add(
                hashlib.sha256(
                    ff("-i", f, "-map", "0:a", "-c", "copy", "-f", "adts", "-")
                ).hexdigest()
            )
        assert len(hashes) == 1
        print(prefix, hashes, flush=True)
