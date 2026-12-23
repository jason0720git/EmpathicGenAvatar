from pathlib import Path
import subprocess, hashlib
from imageio_ffmpeg import get_ffmpeg_exe

web = Path("apps/web/public/face05/media/c")


def ff(*args):
    return subprocess.check_output(
        [get_ffmpeg_exe(), "-loglevel", "error", "-y", *map(str, args)]
    )


for s in ("joy1", "sad1"):
    stock = "stock" if s == "joy1" else "fixed"
    files = [web / f"{s}-{name}.mp4" for name in ("ditto", "longcat", stock, "tuned")]
    ff(
        "-i",
        files[0],
        "-i",
        files[1],
        "-i",
        files[2],
        "-filter_complex",
        "[0:v]trim=start_frame=2,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=2[a];[a][1:v][2:v]hstack=inputs=3[v]",
        "-map",
        "[v]",
        "-map",
        "0:a",
        "-c:a",
        "copy",
        "-crf",
        16,
        "-preset",
        "veryfast",
        "-movflags",
        "faststart",
        files[3],
    )
    assert (
        len(
            {
                hashlib.sha256(
                    ff("-i", f, "-map", "0:a", "-c", "copy", "-f", "adts", "-")
                ).digest()
                for f in files
            }
        )
        == 1
    )
