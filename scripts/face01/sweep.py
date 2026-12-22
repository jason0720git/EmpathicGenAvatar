"""Play consecutive measured controls without image interpolation or trail blending."""

import json
import subprocess

import imageio_ffmpeg
from probe import root


def order():
    for k in ["yaw_deg", "pitch_deg", "roll_deg", "x", "y", "closure", "mouth_smile"]:
        for sign in [1] if k in ("closure", "mouth_smile") else [-1, 1]:
            for n in [0] * 5 + list(range(1, 9)) + [8] * 4 + list(range(7, -1, -1)):
                yield ("cog-" + k + "_" + str(sign * n) if n else "cog-zero")


if __name__ == "__main__":
    d = root / "probe"
    names = list(order())
    assert len(names) == 300
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-f",
            "image2pipe",
            "-framerate",
            "25",
            "-vcodec",
            "mjpeg",
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(root / "sweep.mp4"),
        ],
        input=b"".join((d / (k + ".jpg")).read_bytes() for k in names),
        check=True,
    )
    (root / "sweep.json").write_text(json.dumps(names))
