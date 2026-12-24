import sys, cv2
from export import out, p, ff, read, stack, render, offset, audio, pcm


def shots(name, times):
    cap = cv2.VideoCapture(str(out / (name + ".mp4")))
    for i, t in enumerate(times):
        cap.set(1, round(t * 25))
        ok, x = cap.read()
        assert ok
        cv2.imwrite(str(out / f"{name}-{i}.png"), x)
    cap.release()


def aux(ref):
    lead = ref.split("-")[1]
    for s, ctrl, m in [("sad1", "nonod", "끄덕임"), ("doubt1", "noeye", "시선")]:
        render(
            s,
            "ctrl",
            ["입모양만", m + " 제외", "전체 제어"],
            stack(
                read(s, "mouth-" + lead + "-1"),
                read(s, ctrl + "-" + lead + "-1"),
                read(s, ref),
            ),
        )
    ff(
        "-i",
        out / "sad1-ctrl.mp4",
        "-i",
        out / "doubt1-ctrl.mp4",
        "-filter_complex",
        "[0:a]atrim=duration=4.68[a];[0:v][a][1:v][1:a]concat=n=2:v=1:a=1[v][b]",
        "-map",
        "[v]",
        "-map",
        "[b]",
        "-crf",
        15,
        out / "control.mp4",
    )
    ff(
        "-i",
        p / "source.mp4",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        14,
        out / "source.mp4",
    )
    for name in ("source", "control"):
        shots(name, [0.48, 1.72, 2.4, 3.12])
    a = read("long", "vowel-2-1")
    assert len(a) == 1170
    ff(
        "-f",
        "rawvideo",
        "-s",
        "320x400",
        "-pix_fmt",
        "rgb24",
        "-r",
        25,
        "-i",
        "-",
        "-i",
        p / "long.wav",
        "-c:v",
        "libx264",
        "-crf",
        14,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "faststart",
        out / "long.mp4",
        data=a.tobytes(),
    )
    shots("long", [4.8, 17.2, 24, 31.2])
    assert abs(offset(audio(out / "long.mp4"), pcm(p / "long.wav"))) < 1


if __name__ == "__main__":
    aux(sys.argv[1])
