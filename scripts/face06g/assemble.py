"""Two H05 gesture ablations. The same sentence and time slots drive both."""

from balance import p, c, im
from pathlib import Path
import numpy as np, cv2, json, subprocess, sys
from imageio_ffmpeg import get_ffmpeg_exe

bank = Path("artifacts/face06c")


def select(plan):
    # Reviewed clips only. Reserve hands for clear intent, leave space after each.
    from gesture_policy import schedule

    intents = {"neutral2": "explain", "pride2": "commit", "shock2": "surprise"}
    idle = ["F03", "F00", "F05", "F04", "relief", "F03", "F02", "F06", "F07", "F05"]
    assert len(plan) == len(idle) and all(n == 117 for _, n, _ in plan)
    import wave

    with wave.open(str(c / "long.wav")) as w:
        energy = np.std(
            np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(
                len(plan), 117, 640
            ),
            axis=2,
        )
    events = [
        (i * 117, int(np.sum(energy[i] > 220)), intents.get(key))
        for i, (key, _, _) in enumerate(plan)
    ]
    return [clip or default for clip, default in zip(schedule(events), idle)]


def bridge(a, b, n):
    yy, xx = np.indices(a.shape[:2], dtype="f")

    def flow(s, t):
        return cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
            cv2.cvtColor(s, cv2.COLOR_RGB2GRAY),
            cv2.cvtColor(t, cv2.COLOR_RGB2GRAY),
            None,
        )

    f, g = flow(a, b), flow(b, a)

    def pull(x, d, t):
        return cv2.remap(
            x,
            xx - d[:, :, 0] * t,
            yy - d[:, :, 1] * t,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT,
        )

    for j in range(1, n + 1):
        t = j / (n + 1)
        t = t * t * (3 - 2 * t)
        yield cv2.addWeighted(pull(a, f, t), 1 - t, pull(b, g, 1 - t), t, 0)


def assemble():
    plan = json.loads((c / "plan.json").read_bytes())
    names = select(plan)
    print(names, flush=True)
    base = np.load(p / "hold.npy", mmap_mode="r")
    mix = np.lib.format.open_memmap(
        p / "mix.npy", mode="w+", dtype="uint8", shape=base.shape
    )
    mix[:] = base
    y, x = np.indices((400, 320), dtype="f")
    matte = np.clip((y - 183 + np.maximum(0, abs(x - 161) - 39) * 0.21) / 28, 0, 1)[
        :, :, None
    ]
    a = []
    for j, name in enumerate(names):
        if name == "relief":
            arr = list(im.frames(c / "source.mp4"))[:59]
            arr += arr[-2::-1]
        else:
            arr = list(im.frames(bank / (name + ".mp4")))
        assert len(arr) == 117
        if name.startswith("G"):
            for i, frame in enumerate(arr):
                k = 117 * j + i
                t = min(1, i / 12, (116 - i) / 14)
                w = matte * (t * t * (3 - 2 * t))
                mix[k] = base[k] * (1 - w) + frame * w
        if j:
            # Return to a common H05 posture in the previous silence.
            a[-16:] = list(bridge(a[-17], arr[0], 16))
        a.extend(arr)
    mix.flush()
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
            "-crf",
            "12",
            "-pix_fmt",
            "yuv420p",
            str(p / "source.mp4"),
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        for f in a:
            proc.stdin.write(f.tobytes())
        proc.stdin.close()
        assert not proc.wait()
    im.process(p / "source.mp4")
    im.process(p / "mix.npy")


if __name__ == "__main__":
    assemble()
