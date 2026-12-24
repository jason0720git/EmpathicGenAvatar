"""Export same-audio comparisons and inspect decoded video timing."""

from pathlib import Path
import cv2, numpy as np, sys, subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06f"))
import media
from media import title, pcm, offset, audio, get_ffmpeg_exe

p = Path("artifacts/face06g")
out = Path("apps/web/public/face05/media/g")
out.mkdir(exist_ok=True, parents=True)
media.out = out
c = Path("artifacts/face06e")
d = Path("artifacts/face06f")
clips = {
    "review": (p / "review.npy", "⑥-E 종합"),
    "body": (p / "long-body.npy", "상체 원본 + Ditto"),
    "C": (c / "long-vowel-2-1.npy", "⑥-C 기존"),
    "D": (d / "long-soft.npy", "⑥-D 안정화"),
    "mid": (p / "mid.npy", "진폭·속도 제한"),
    "hold": (p / "hold.npy", "⑥-E 말끝 감속"),
    "mix": (p / "mix.npy", "⑥-E 제스처"),
}


def render(name, columns, start, end, shots):
    dst = out / (name + ".mp4")
    data = [np.load(clips[k][0], mmap_mode="r") for k in columns]
    w = len(data) * 320
    vf = ",".join(
        [f"pad={w}:450:0:50:0x102a31"]
        + [
            title(
                clips[k][1],
                i * 320 + 24,
                14,
                20,
                "0x86edd0" if i == len(data) - 1 else "white",
            )
            for i, k in enumerate(columns)
        ]
    )
    wav = c / "long.wav"
    with subprocess.Popen(
        [
            get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-s",
            f"{w}x400",
            "-pix_fmt",
            "rgb24",
            "-r",
            "25",
            "-i",
            "-",
            "-ss",
            str(start / 25),
            "-t",
            str((end - start) / 25),
            "-i",
            str(wav),
            "-vf",
            vf,
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "14",
            "-c:a",
            "aac",
            "-movflags",
            "faststart",
            str(dst),
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        for i in range(start, end):
            proc.stdin.write(np.hstack([a[i] for a in data]).tobytes())
        proc.stdin.close()
        assert not proc.wait()
    cap = cv2.VideoCapture(str(dst))
    assert cap.get(7) == end - start and cap.get(5) == 25
    cap.release()
    assert abs(offset(audio(dst), pcm(wav)[start * 640 : end * 640])) < 1
    media.stills(name, [i - start for i in shots])


if __name__ == "__main__":
    if "face" in sys.argv:
        ids = [493, 520, 542, 553, 578, 603]
        render("relief", ["C", "D", "hold"], 450, 630, ids)
        render("range", ["C", "mid", "hold"], 450, 630, ids)
        render("head", ["C", "hold"], 0, 1170, [23, 247, 513, 553, 614, 910])
    if "review" in sys.argv:
        for name, cols in [("review", ["review"]), ("compare", ["C", "review"])]:
            render(
                name,
                cols,
                0,
                1170,
                [32, 153, 265, 381, 515, 553, 621, 741, 854, 973, 1088],
            )
    if "body" in sys.argv:
        render(
            "methods",
            ["mix", "body"],
            0,
            1170,
            [32, 153, 265, 381, 515, 553, 621, 741, 854, 973, 1088],
        )
    if "mix" in sys.argv:
        for name, cols in [("gesture", ["hold", "mix"]), ("solo", ["mix"])]:
            render(
                name,
                cols,
                0,
                1170,
                [32, 153, 265, 381, 515, 553, 621, 741, 854, 973, 1088],
            )
