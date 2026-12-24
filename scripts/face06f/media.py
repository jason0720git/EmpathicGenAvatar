"""Build time-locked MP4s and PNGs from the decoded final videos."""

from pathlib import Path
import cv2, json, numpy as np, sys, subprocess, shutil, zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06e"))
from sync import offset, audio, pcm, get_ffmpeg_exe

p = Path("artifacts/face06f")
prev = Path("artifacts/face06e")
out = Path("apps/web/public/face05/media/f")
out.mkdir(exist_ok=True, parents=True)
keys = ["sad1", "joy1", "doubt1"]


def ff(*args):
    subprocess.run([get_ffmpeg_exe(), "-v", "error", "-y", *map(str, args)], check=True)


def title(s, x, y, sz=20, c="white"):
    return f"drawtext=fontfile='C\\:/Windows/Fonts/malgunbd.ttf':text='{s}':x={x}:y={y}:fontsize={sz}:fontcolor={c}"


def stills(name, ids):
    cap = cv2.VideoCapture(str(out / (name + ".mp4")))
    for i in ids:
        cap.set(1, i)
        ok, b = cap.read()
        assert ok
        cv2.imwrite(str(out / f"{name}-{i}.png"), b)
    cap.release()


def render(s, kind, names, labels):
    name = s + "-" + kind
    dst = out / (name + ".mp4")
    desc = {
        "sad1": "다시는 못 본다니 마음이 아파요",
        "joy1": "와, 우리 드디어 해냈어요",
        "doubt1": "정말 그게 최선이었어요?",
        "long": "한국어 10문장  ·  고개와 눈 비교",
    }[s]
    w = 320 * len(labels)
    data = [
        np.load((prev if k == "vowel-2-1" else p) / f"{s}-{k}.npy", mmap_mode="r")
        for k in names
    ]
    n = len(data[0])
    assert all(len(a) == n for a in data)
    vf = ",".join(
        [f"pad={w}:482:0:82:0x132f36", title("H05   /   06-D      " + desc, 16, 9, 19)]
        + [
            title(
                l, i * 320 + 26, 46, 19, "0x91ffdc" if i == len(labels) - 1 else "white"
            )
            for i, l in enumerate(labels)
        ]
    )
    wav = prev / (s + ".wav")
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
        for i in range(n):
            proc.stdin.write(np.hstack([a[i] for a in data]).tobytes())
        proc.stdin.close()
        assert not proc.wait()
    assert abs(offset(audio(dst), pcm(wav))) < 1
    stills(
        name,
        (
            [6, 20, 26, 43, 59, 78, 101]
            if s != "long"
            else [14, 172, 252, 395, 597, 715, 835, 925, 1070]
        ),
    )


def join(kind):
    dst = out / (kind + ".mp4")
    ff(
        *[a for s in keys for a in ("-i", out / f"{s}-{kind}.mp4")],
        "-filter_complex",
        "".join(
            f"[{i}:a]atrim=duration=4.68,asetpts=PTS-STARTPTS[a{i}];" for i in range(3)
        )
        + "[0:v][a0][1:v][a1][2:v][a2]concat=n=3:v=1:a=1[v][a]",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-crf",
        15,
        "-movflags",
        "faststart",
        dst,
    )
    a = audio(dst)
    for i, s in enumerate(keys):
        assert abs(offset(a[74880 * i : 74880 * (i + 1)], pcm(prev / (s + ".wav")))) < 1
    stills(kind, [20, 43, 123, 160, 260, 312])


def build(kind):
    if kind == "minute":
        # Match the outer two columns in the short comparison to the long pair.
        dst = out / "minute.mp4"
        ff(
            "-i",
            out / "long-final.mp4",
            "-i",
            out / "final.mp4",
            "-filter_complex",
            "[1:v]split[l][r];[l]crop=320:482:0:0[left];[r]crop=320:482:640:0[right];[left][right]hstack,drawbox=x=0:y=0:w=640:h=40:color=0x132f36:t=fill,"
            + title("H05   /   06-D     추가 세 문장", 16, 9, 19)
            + "[pair];[0:a]atrim=duration=46.8[a0];[1:a]atrim=duration=14.04[a1];[0:v][a0][pair][a1]concat=n=2:v=1:a=1[v][a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-crf",
            15,
            "-movflags",
            "faststart",
            dst,
        )
        a = audio(dst)
        start = 0
        for s in ["long", *keys]:
            ref = pcm(prev / (s + ".wav"))
            assert abs(offset(a[start : start + len(ref)], ref)) < 1
            start += len(ref)
        stills(kind, [925, 1180, 1300, 1430])
        return
    if kind == "reel":
        shutil.copy(p / "smooth.mp4", out / "reel.mp4")
        stills(kind, [14, 172, 252, 395, 597, 715, 835, 925, 1070])
        return
    if kind == "soft":
        render(
            "long",
            "soft",
            ["vowel-2-1", "final", "soft"],
            ["⑥-C 기존", "⑥-D 안정화", "눈·입꼬리 재조정"],
        )
        return
    if kind == "long":
        render("long", "final", ["vowel-2-1", "final"], ["⑥-C 기존", "⑥-D 최종"])
        return
    group, labels = {
        "trial": (
            ["vowel-2-1", "quiet", "art"],
            ["⑥-C 기존", "원본 교체 + 눈·고개", "발음 보정 추가"],
        ),
        "models": (
            ["muse", "quiet", "art"],
            ["MuseTalk", "Ditto + SERA", "Ditto + SERA + 발음"],
        ),
        "final": (["vowel-2-1", "art", "final"], ["⑥-C 기존", "⑥-D 1차", "⑥-D 최종"]),
    }[kind]
    for s in keys:
        render(s, kind, group, labels)
    join(kind)


if __name__ == "__main__":
    for k in sys.argv[1:]:
        build(k)
