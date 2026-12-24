import wave, subprocess, sys
from pathlib import Path
import numpy as np
from scipy.signal import correlate, correlation_lags
from imageio_ffmpeg import get_ffmpeg_exe


def pcm(f):
    with wave.open(str(f)) as w:
        assert w.getframerate() == 16000
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)


def offset(a, b):
    return correlation_lags(len(a), len(b))[correlate(a, b).argmax()] / 16


def audio(f):
    return np.frombuffer(
        subprocess.check_output(
            [
                get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-i",
                str(f),
                "-map",
                "0:a",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-f",
                "s16le",
                "-",
            ]
        ),
        np.int16,
    ).astype(float)


def measure(a, g):
    r = np.sqrt(np.mean(a.reshape(-1, 640) ** 2, 1))
    active = np.where(r > 220)[0]
    idx = np.arange(max(0, active[0] - 3), min(len(r) - 10, active[-1] + 4))
    corr = [np.corrcoef(r[idx], g[idx + i])[0, 1] for i in range(10)]
    threshold = max(1.0, np.percentile(g, 95) * 0.2)
    opened = np.where(g > threshold)[0]
    if not len(opened):
        opened = [-1]
    return [
        active[0],
        active[-1],
        opened[0],
        opened[-1],
        np.argmax(corr),
        *np.round(corr[:6], 2),
    ]


if __name__ == "__main__":
    total = []
    for s in ["sad1", "joy1", "doubt1"]:
        d = Path("artifacts/face06d")
        a = pcm(d / (s + ".wav"))
        total.extend(a)
        b = audio(Path("apps/web/public/face05/media/d") / (s + "-final.mp4"))
        g = np.loadtxt(d / (s + "-soft.csv"))[:, 0]
        print(s, "audio ms", offset(b, a), "raw", measure(a, g))
        print(
            "rms",
            "".join(
                str(int(min(9, x / 400)))
                for x in np.sqrt(np.mean(a.reshape(-1, 640) ** 2, 1))[:82]
            ),
        )
        print("gap", "".join(str(int(min(9, x))) for x in g[2:84]))
    x = audio("artifacts/H05-review/H05.mp4")
    for i in range(3):
        print(
            "joined ms",
            offset(x[i * 74880 : (i + 1) * 74880], total[i * 74880 : (i + 1) * 74880]),
        )
