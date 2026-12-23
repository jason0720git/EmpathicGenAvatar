from pathlib import Path
import subprocess
from imageio_ffmpeg import get_ffmpeg_exe

root = Path("apps/web/public/face05/media/b")
for f in sorted(root.glob("*-all.mp4")):
    dst = root / f.name.replace("-all", "-early")
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(f),
            "-vf",
            "trim=start_frame=2,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=2",
            "-c:a",
            "copy",
            "-crf",
            "16",
            "-preset",
            "veryfast",
            "-movflags",
            "faststart",
            str(dst),
        ],
        check=True,
    )
