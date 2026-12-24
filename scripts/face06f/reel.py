from inspect_motion import p, frames, process, measure
from pathlib import Path
import numpy as np, json, cv2, sys
from itertools import combinations

bank = Path("artifacts/face06c")


def load():
    clips = {}
    for f in sorted(bank.glob("F??.mp4")):
        process(f)
        clips[f.stem] = (np.array(list(frames(f))), np.loadtxt(p / (f.stem + ".csv")))
    return clips


def select(bank):
    # Restrict outliers, find pairs whose end pose and texture match.
    pairs = []
    for a, b in combinations(bank, 2):
        A, X = bank[a]
        B, Y = bank[b]

        def risk(x):
            return (
                max(0, np.ptp(x[:, 3]) - 5)
                + max(0, np.ptp(x[:, 4]) - 6) * 1.6
                + max(0, x[:, 0].max() - 1) * 4
            )

        if max(risk(X), risk(Y)) > 8:
            continue
        cost, ij = 1e9, None
        for i in range(88, 117, 2):
            for j in range(88, 117, 2):
                if max(X[i, 7], Y[j, 7]) > 0.15:
                    continue
                dist = np.linalg.norm((X[i, 2:6] - Y[j, 2:6]) * [1, 1, 1.4, 40])
                error = cv2.absdiff(A[i, :185], B[j, :185]).mean()
                val = dist + 0.42 * error + (232 - i - j) * 0.024
                if val < cost:
                    cost, ij = val, (i, j)
        if ij:
            pairs.append((cost + risk(X) + risk(Y), a, b, *ij))
    assert pairs
    seq = []
    used = set()
    for _ in range(5):
        pair = min(pairs, key=lambda z: z[0] + 6 * ((z[1] in used) + (z[2] in used)))
        pairs.remove(pair)
        cost, a, b, i, j = pair
        used.update([a, b])
        seq.append(pair)
    return seq


if __name__ == "__main__":
    clips = load()
    if len(clips) < 10:
        sys.exit()
    seq = select(clips)
    # Vary the time between visits to the common H05 frame.
    lengths = [222, 242, 214, 252, 240]
    frames_out = []
    joins = []
    for (cost, a, b, i, j), n in zip(seq, lengths):
        left = n // 2
        for name, start, end, count in [(a, 0, i, left), (b, j, 0, n - left)]:
            arr = clips[name][0]
            idx = np.rint(np.linspace(start, end, count)).astype(int)
            if frames_out:
                joins.append(
                    (
                        len(frames_out),
                        float(
                            cv2.absdiff(frames_out[-1][:190], arr[start, :190]).mean()
                        ),
                    )
                )
            frames_out.extend(arr[idx])
    print("pairs", seq, joins)
    (p / "reel.json").write_text(json.dumps(dict(sequence=seq, joins=joins), indent=2))
    assert len(frames_out) == 1170
    import subprocess
    from imageio_ffmpeg import get_ffmpeg_exe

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
            str(p / "reel.mp4"),
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        for frame in frames_out:
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        assert proc.wait() == 0
    process(p / "reel.mp4")
