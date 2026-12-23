import subprocess, hashlib
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe

web = Path("apps/web/public/face05/media/f06")
for wav in Path("artifacts/face06").glob("*.wav"):
    group = list(web.glob("K??-" + wav.stem + "-*.mp4"))
    assert len(group) == 10
    hashes = {
        hashlib.sha256(
            subprocess.check_output(
                [
                    get_ffmpeg_exe(),
                    "-loglevel",
                    "error",
                    "-i",
                    str(f),
                    "-map",
                    "0:a",
                    "-c",
                    "copy",
                    "-f",
                    "adts",
                    "-",
                ]
            )
        ).hexdigest()
        for f in group
    }
    assert len(hashes) == 1
    print(wav.stem, len(group), hashes.pop())
