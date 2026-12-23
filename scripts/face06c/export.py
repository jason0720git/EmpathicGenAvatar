from pathlib import Path
import subprocess, cv2, hashlib, sys
from imageio_ffmpeg import get_ffmpeg_exe

p = Path("artifacts/face06c")
web = Path("apps/web/public/face05/media/c")
web.mkdir(exist_ok=True)


def ff(*args):
    return subprocess.check_output(
        [get_ffmpeg_exe(), "-loglevel", "error", "-y", *map(str, args)]
    )


for s in ["joy1", "sad1"]:
    group = {
        "ditto": p / f"H05-{s}-2.out.mp4",
        "longcat": p / f"Long-{s}.mp4",
        "stock": p / f"Real-{s}-1.out.mp4",
    }
    if "--pre" in sys.argv:
        del group["longcat"]
    if "--fixed" in sys.argv:
        group = {
            "stock": p / f"Real-{s}-1.out.mp4",
            "fixed": p / f"Fixed-{s}-1.out.mp4",
        }
    ids = []
    for m, f in group.items():
        cap = cv2.VideoCapture(str(f))
        assert cap.get(7) == 117 and cap.get(5) == 25, f
        cap.release()
        dst = web / f"{s}-{m}.mp4"
        ff(
            "-i",
            f,
            "-i",
            p / (s + ".wav"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-vf",
            "scale=560:700:flags=lanczos,setsar=1",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            15,
            "-preset",
            "veryfast",
            "-movflags",
            "faststart",
            dst,
        )
        ids.extend(["-i", dst])
    name = "fixpair" if "--fixed" in sys.argv else "pair" if len(group) == 2 else "all"
    dst = web / f"{s}-{name}.mp4"
    ff(
        *ids,
        "-filter_complex",
        "".join(f"[{i}:v]" for i in range(len(group)))
        + f"hstack=inputs={len(group)}[v]",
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
        dst,
    )
    ff(
        "-i",
        dst,
        "-vf",
        "trim=start_frame=2,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=2",
        "-c:a",
        "copy",
        "-crf",
        16,
        "-preset",
        "veryfast",
        web / f"{s}-{name}80.mp4",
    )
    hashes = set()
    for f in web.glob(s + "-*.mp4"):
        hashes.add(
            hashlib.sha256(
                ff("-i", f, "-map", "0:a", "-c", "copy", "-f", "adts", "-")
            ).hexdigest()
        )
    assert len(hashes) == 1
    print(s, hashes, flush=True)
