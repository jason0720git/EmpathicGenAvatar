"""Bridge mismatched cuts in generated video with bidirectional video optical flow."""

from inspect_motion import p, frames, process
import cv2, json, numpy as np, subprocess
from imageio_ffmpeg import get_ffmpeg_exe

a = list(frames(p / "reel.mp4"))
idx, idy = np.meshgrid(
    np.arange(320, dtype=np.float32), np.arange(400, dtype=np.float32)
)


def motion(x, y):
    return cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
        cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), cv2.cvtColor(y, cv2.COLOR_RGB2GRAY), None
    )


def pull(x, f, t):
    return cv2.remap(
        x,
        idx - f[:, :, 0] * t,
        idy - f[:, :, 1] * t,
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REFLECT,
    )


for j, dist in json.loads((p / "reel.json").read_text())["joins"]:
    if dist < 6:
        continue
    # Avoid bridging a blink. Choose a short window with both eyes open.
    z = np.loadtxt(p / "reel.csv")
    i, k = min(
        ((l, r) for l in range(j - 6, j - 2) for r in range(j + 3, j + 7)),
        key=lambda pair: z[list(pair), 7].sum() + 0.01 * abs(pair[1] - pair[0] - 9),
    )
    x, y = a[i], a[k]
    f, b = motion(x, y), motion(y, x)
    for u in range(i + 1, k):
        t = (u - i) / (k - i)
        a[u] = cv2.addWeighted(pull(x, f, t), 1 - t, pull(y, b, 1 - t), t, 0)
with subprocess.Popen(
    [
        get_ffmpeg_exe(),
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-s",
        "320x400",
        "-pix_fmt",
        "rgb24",
        "-r",
        "25",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-crf",
        "12",
        "-pix_fmt",
        "yuv420p",
        str(p / "smooth.mp4"),
    ],
    stdin=subprocess.PIPE,
) as proc:
    for frame in a:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    assert proc.wait() == 0
process(p / "smooth.mp4")
