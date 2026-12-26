import json, wave, sys
import numpy as np
from pathlib import Path
from korean import perturb

p = Path("artifacts/face06j")


def measure(file):
    import mediapipe as mp

    v = mp.tasks.vision
    opts = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
    with v.FaceLandmarker.create_from_options(opts) as det:
        values = []
        for frame in np.load(file, mmap_mode="r"):
            r = det.detect(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=frame.copy())
            )
            pts = np.array([[l.x * 320, l.y * 400] for l in r.face_landmarks[0]])
            d = lambda a, b: np.linalg.norm(pts[a] - pts[b])
            u = pts[263] - pts[33]
            values.append(
                [
                    d(13, 14),
                    d(61, 291),
                    np.degrees(np.arctan2(u[1], u[0])),
                    (d(159, 145) + d(386, 374)) / (d(33, 133) + d(362, 263)),
                    *pts[1],
                ]
            )
        assert len(values) == 1170
        np.savetxt(file.with_suffix(".csv"), values)


def stats(mode, block):
    a = np.loadtxt(p / f"{mode}{block}.csv")
    with wave.open(str(p / f"level{block}" / "long.wav")) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 640)
    rms = pcm.std(1)
    talk = np.arange(len(a)) // 117 % 2 == 1
    lag = np.arange(-5, 6)
    corrs = [np.corrcoef(a[talk, 0], np.roll(rms, k)[talk])[0, 1] for k in lag]
    vowels = [[], [], []]
    closures = []
    release = []
    for i, row in enumerate(
        json.loads((p / "anchors.json").read_bytes())[10 * block : 10 * block + 10]
    ):
        if not i % 2:
            continue
        for ch, t, q in row:
            if q < 0.001:
                continue
            c, v = divmod((ord(ch) - 44032) // 28, 21)
            at = i * 117 + round(t * 25)
            if c in (6, 7, 8, 17):
                closes = np.min(a[at - 3 : at, 0]) < 1.5
                closures.append(closes)
                release.append(closes and np.max(a[at : at + 4, 0]) > 2)
            for j, group in enumerate([(0, 2, 4, 6), (20, 18), (8, 12, 13, 17)]):
                if v in group:
                    vowels[j].append(a[at : at + 3, :2].mean(0))
    print(
        mode,
        block,
        "idle abs 50/95, blink frames, lip/rms, lag, closure, release, total, vowel (gap,width) open flat round",
        np.round(
            [
                *np.percentile(abs(a[~talk, 2]), [50, 95]),
                sum(a[:, 3] < 0.17),
                corrs[5],
                lag[np.argmax(corrs)],
                sum(closures),
                sum(release),
                len(closures),
                *np.array([np.mean(z, 0) for z in vowels]).ravel(),
            ],
            3,
        ),
        flush=True,
    )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        file = p / (name + ".npy")
        if not file.exists() or np.load(file, mmap_mode="r").shape != (
            1170,
            400,
            320,
            3,
        ):
            raise ValueError(f"Complete render required: {file}")
        if (
            not file.with_suffix(".csv").exists()
            or file.stat().st_mtime > file.with_suffix(".csv").stat().st_mtime
        ):
            measure(file)
        if name == "probe_ko0":
            ref = np.loadtxt(p / "front0.csv")
            delta = np.loadtxt(p / "probe_ko0.csv") - ref
            w = perturb(len(ref)).reshape(len(ref), -1)
            idx = ref[:, 0] > 2
            M = np.linalg.lstsq(w[idx], delta[idx, :2], rcond=None)[0]
            np.savetxt(p / "axes.csv", M)
            print(M.round(1), flush=True)
        else:
            stats(name[:-1], int(name[-1]))
