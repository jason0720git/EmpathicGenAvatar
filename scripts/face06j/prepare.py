"""H05 frontal shot selection before facial synthesis."""

from speech import p, lines
import sys, json, shutil, subprocess, numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06i"))
from join import connect, plan
import check
from imageio_ffmpeg import get_ffmpeg_exe

old = check.p
# Actual camera-level portions, no reversed frames. Preserve native blinks at 1x.
rest = [
    ("F03", 56, 105),
    ("F04", 74, 116),
    ("H32", 83, 116),
    ("F08", 39, 84),
    ("H16", 75, 116),
]
talk = [
    ("F08", 36, 85),
    ("F03", 43, 111),
    ("F04", 56, 116),
    ("H16", 71, 116),
    ("H32", 78, 116),
]


def shot(spec):
    k, l, r = spec
    z = np.loadtxt(old / (k + ".csv"))
    raw = list(check.frames(check.bank / (k + ".mp4")))
    weights = np.where(z[l:r, 7] > 0.14, 1.0, (117 - 1) / (r - l))
    arc = np.r_[0, np.cumsum(weights)]
    t = np.interp(np.linspace(0, arc[-1], 117), arc, np.arange(l, r + 1))
    return plan.retime(raw, t), z[np.rint(t).astype(int)]


def main():
    check.p = plan.p = p
    plan.lines = lines
    seq = []
    for pair in range(15):
        for spec in [rest[(pair * 3 + pair // 5) % 5], talk[(pair + pair // 5) % 5]]:
            a, z = shot(spec)
            if seq:
                connect(seq[-1], (a, z), "H")
            seq.append((a, z))
    for j in range(3):
        file = p / f"level{j}.mp4"
        with subprocess.Popen(
            [
                get_ffmpeg_exe(),
                "-v",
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
                "-crf",
                "10",
                "-pix_fmt",
                "yuv420p",
                str(file),
            ],
            stdin=subprocess.PIPE,
        ) as proc:
            for a, _ in seq[j * 10 : j * 10 + 10]:
                for f in a:
                    proc.stdin.write(f.tobytes())
            proc.stdin.close()
            assert proc.wait() == 0
        check.observe([file])
        for mode in ["level", "prior"]:
            folder = p / f"{mode}{j}"
            folder.mkdir(exist_ok=True)
            for ext in ["csv", "mp4"]:
                src = (
                    file.with_suffix("." + ext)
                    if mode == "level"
                    else old / f"K{j}" / ("source." + ext)
                )
                shutil.copy(src, folder / ("source." + ext))
            plan.prepare(folder, j, {})


if __name__ == "__main__":
    main()
