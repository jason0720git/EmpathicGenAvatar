from sync import audio, pcm, offset, Path, get_ffmpeg_exe
import cv2, subprocess as sp, sys, numpy as np

p = Path("artifacts/face06e")
out = Path("apps/web/public/face05/media/e")
out.mkdir(exist_ok=True, parents=True)


def ff(*args, data=None):
    sp.run(
        [get_ffmpeg_exe(), "-loglevel", "error", "-y", *map(str, args)],
        input=data,
        check=True,
    )


def title(t, x, y, size, c="white"):
    return f"drawtext=fontfile='C\\:/Windows/Fonts/malgunbd.ttf':text='{t}':x={x}:y={y}:fontsize={size}:fontcolor={c}"


def render(s, m, labels, frames):
    dst = out / (s + "-" + m + ".mp4")
    vf = ",".join(
        [
            "pad=960:496:0:96:0x142e30",
            title(
                "H05   /   06-C    "
                + {
                    "joy1": "기쁨     와, 우리 드디어 해냈어요",
                    "sad1": "슬픔     다시는 못 본다니 마음이 아파요",
                    "doubt1": "질문     정말 그게 최선이었어요?",
                }[s],
                22,
                13,
                22,
            ),
        ]
        + [
            title(z, 320 * i + 42, 59, 19, "0x80ffcc" if i == 2 else "white")
            for i, z in enumerate(labels)
        ]
    )
    ff(
        "-f",
        "rawvideo",
        "-s",
        "960x400",
        "-pix_fmt",
        "rgb24",
        "-r",
        25,
        "-i",
        "-",
        "-i",
        p / (s + ".wav"),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        14,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "faststart",
        dst,
        data=frames.tobytes(),
    )
    cap = cv2.VideoCapture(str(dst))
    assert cap.get(7) == 117 and abs(offset(audio(dst), pcm(p / (s + ".wav")))) < 1
    for i in [6, 18, 35, 43, 59, 68, 78, 100]:
        cap.set(1, i)
        ok, b = cap.read()
        assert ok
        cv2.imwrite(str(out / f"{s}-{m}-{i}.png"), b)
    cap.release()


def stack(*a):
    return np.concatenate(a, axis=2)


def read(s, key):
    return np.load(p / (s + "-" + key + ".npy"), mmap_mode="r")


def short(key, ref):
    for s in ("sad1", "joy1", "doubt1"):
        old = np.load(Path("artifacts/face06d") / (s + "-soft.npy"))
        old = np.concatenate([old[2:], old[[-1, -1]]])
        render(
            s,
            key,
            ["기존 발화 원본 더빙", "중립 원본 · 보정 전", "중립 원본 · SERA 보정"],
            stack(old, read(s, "base-0-1"), read(s, ref)),
        )
    dst = out / (key + ".mp4")
    ff(
        *[
            a
            for s in ("sad1", "joy1", "doubt1")
            for a in ("-i", out / f"{s}-{key}.mp4")
        ],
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
    for i, s in enumerate(("sad1", "joy1", "doubt1")):
        assert (
            abs(offset(audio(dst)[74880 * i : 74880 * (i + 1)], pcm(p / (s + ".wav"))))
            < 1
        )


if __name__ == "__main__":
    short(*sys.argv[1:])
