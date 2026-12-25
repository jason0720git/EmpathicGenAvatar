"""Video observations in screen coordinates. Relative pitch is a proxy, not a joint measurement."""

from pathlib import Path
import sys, json, cv2, numpy as np
from scipy.ndimage import gaussian_filter1d

p = Path("artifacts/face06h")
bank = Path("artifacts/face06c")


def frames(f):
    if f.suffix == ".npy":
        yield from np.load(f, mmap_mode="r")
        return
    cap = cv2.VideoCapture(str(f))
    while True:
        ok, b = cap.read()
        if not ok:
            break
        yield cv2.cvtColor(b, cv2.COLOR_BGR2RGB)
    cap.release()


def observe(files):
    import mediapipe as mp

    v = mp.tasks.vision
    opt = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
    )
    with v.FaceLandmarker.create_from_options(opt) as det:
        for f in files:
            target = p / (f.stem + ".csv")
            if not target.exists() or target.stat().st_mtime < f.stat().st_mtime:
                values = []
                for frame in frames(f):
                    r = det.detect(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=frame.copy())
                    )
                    pts = np.array(
                        [[l.x * 320, l.y * 400] for l in r.face_landmarks[0]]
                    )
                    z = {a.category_name: a.score for a in r.face_blendshapes[0]}
                    M = r.facial_transformation_matrixes[0]
                    angle = np.degrees(np.arctan2(-M[1, 2], M[2, 2]))
                    u = pts[263] - pts[33]
                    d = lambda a, b: np.linalg.norm(pts[a] - pts[b])
                    pair = lambda s: (z[s + "Left"] + z[s + "Right"]) / 2
                    # Approximate moving skin below collar on this fixed mint cardigan.
                    rgb = frame[212:395].astype(float)
                    skin = (rgb[:, :, 0] - rgb[:, :, 1] > 15) & (rgb[:, :, 0] > 130)
                    yy, xx = np.where(skin)
                    values.append(
                        [
                            d(13, 14),
                            pair("mouthSmile"),
                            *pts[1],
                            np.degrees(np.arctan2(u[1], u[0])),
                            (d(159, 145) / d(33, 133) + d(386, 374) / d(362, 263)) / 2,
                            pair("eyeWide"),
                            pair("eyeBlink"),
                            angle,
                            d(152, 168) / d(33, 263),
                            len(xx),
                            np.percentile(yy, 10) if len(xx) > 350 else 185,
                            M[0, 2],
                        ]
                    )
                np.savetxt(target, values, fmt="%.6f")
            x = np.loadtxt(target)
            pitch, roll = gaussian_filter1d(x[:, [8, 4]], 1.6, axis=0).T
            rate = np.gradient(roll) * 25
            ids = [
                np.argmax(pitch),
                np.argmin(pitch),
                np.argmax(abs(rate)),
                np.argmax(abs(np.gradient(rate))),
                np.argmax(x[:, 10]),
            ]
            print(
                f.stem,
                len(x),
                np.round(
                    [
                        *np.percentile(pitch, [5, 50, 95]),
                        np.ptp(roll),
                        abs(rate).max(),
                        np.max(x[:, 10]),
                    ],
                    2,
                ),
                ids,
                flush=True,
            )
            if len(x) > 117:
                shots = {
                    i: frame[:216, 56:264, ::-1]
                    for i, frame in enumerate(frames(f))
                    if i in ids
                }
                cv2.imwrite(
                    str(p / (f.stem + ".jpg")), np.hstack([shots[i] for i in ids])
                )


def hands(files):
    import mediapipe as mp

    v = mp.tasks.vision
    opts = v.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(p / "hands.task")),
        num_hands=2,
        min_hand_detection_confidence=0.35,
        min_hand_presence_confidence=0.4,
    )
    with v.HandLandmarker.create_from_options(opts) as det:
        for f in files:
            target = p / (f.stem + ".hand")
            if target.exists() and target.stat().st_mtime > f.stat().st_mtime:
                continue
            track = []
            for a in frames(f):
                r = det.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=a.copy())
                )
                pts = np.array(
                    [
                        [[l.x * 320, l.y * 400] for l in hand]
                        for hand in r.hand_landmarks
                    ]
                )
                if len(pts):
                    center = pts[:, [0, 5, 9, 13, 17]].mean(axis=1)
                    track.append(
                        [len(pts), *center[center[:, 1].argmin()], pts[:, :, 1].min()]
                    )
                else:
                    track.append([0, 160, 400, 400])
            np.savetxt(target, track, fmt="%.3f")


def sheet(files, name):
    rows = []
    for f in files:
        a = list(frames(f))
        x = np.loadtxt(p / (f.stem + ".csv"))
        hand = np.loadtxt(p / (f.stem + ".hand"))
        apex = int(np.argmax(gaussian_filter1d(400 - hand[:, 2], 3)))
        if not apex:
            apex = int(np.argmax(x[:, 10]))
        row = np.hstack(
            [
                cv2.resize(a[i][:, :, ::-1], (104, 130), interpolation=cv2.INTER_AREA)
                for i in [12, 32, apex, 68, 86, 106]
            ]
        )
        cv2.putText(row, f.stem, (1, 14), 0, 0.45, (0, 0, 220), 1, cv2.LINE_AA)
        rows.append(row)
        print(
            f.stem,
            "detected",
            sum(hand[:, 0] > 0),
            "apex",
            apex,
            "skin",
            int(max(x[:, 10])),
            flush=True,
        )
    cv2.imwrite(str(p / (name + ".jpg")), np.vstack(rows))


def watch():
    import time

    for first in range(0, 45, 5):
        files = [bank / f"H{k:02d}.mp4" for k in range(first, first + 5)]
        start = time.monotonic()
        while not files[-1].exists():
            if time.monotonic() - start > 1000:
                raise TimeoutError(files[-1])
            time.sleep(4)
        time.sleep(2)
        observe(files)
        hands(files)
        sheet(files, f"grid{first}")


def report(version):
    from scipy.signal import find_peaks
    import wave

    data = np.vstack([np.loadtxt(p / f"{version}{j}.csv") for j in range(3)])
    assert data.shape == (3510, 13) and np.isfinite(data).all()
    hands = np.vstack([np.loadtxt(p / f"{version}{j}.hand") for j in range(3)])
    with wave.open(str(p / "sera.wav")) as f:
        energy = np.std(
            np.frombuffer(f.readframes(f.getnframes()), np.int16).reshape(-1, 640),
            axis=1,
        )
    talk = np.arange(len(data)) // 117 % 2 == 1
    roll, pitch = smooth_series(data)
    speed = np.gradient(roll) * 25
    intervals = find_peaks(pitch, distance=14, prominence=2.5, width=(3, 24))[0]
    changes = find_peaks(abs(speed), height=14, distance=10)[0]
    print(
        version,
        "pitch median/p95, roll 5..95, speed max/p95, chin, eyes, listener mouth p95, speech lip/RMS, roll repeat 46.8s",
        np.round(
            [
                *np.percentile(pitch, [50, 95]),
                *np.percentile(roll, [5, 95]),
                max(abs(speed)),
                np.percentile(abs(speed), 95),
                np.median(data[:, 9]),
                np.percentile(data[:, 5], 99),
                np.percentile(data[~talk, 0], 95),
                np.corrcoef(data[talk, 0], energy[talk])[0, 1],
                np.corrcoef(roll[:-1170], roll[1170:])[0, 1],
            ],
            3,
        ),
    )
    print(
        "short pitch peaks",
        len(intervals),
        "fast lateral",
        len(changes),
        "highest at",
        np.argmax(abs(speed)) / 25,
        "down at",
        np.argmax(pitch) / 25,
    )
    yaw = gaussian_filter1d(np.degrees(np.arcsin(np.clip(data[:, 12], -1, 1))), 1.6)
    for label, angle in [("yaw", yaw), ("roll", roll), ("pitch", pitch)]:
        rate = np.gradient(angle) * 25
        reversals = [
            i
            for i in range(8, len(rate) - 8)
            if rate[i - 1] * rate[i] <= 0
            and min(abs(angle[i] - angle[i - 8]), abs(angle[i] - angle[i + 8])) > 1.5
        ]
        print(
            label,
            "rapid reversals",
            len(reversals),
            "p95 acceleration",
            round(np.percentile(abs(np.gradient(rate) * 25), 95), 2),
        )
    from plan import intent, apex

    anchors = json.loads((p / "anchors.json").read_bytes())
    import re

    deviations = []
    close = []
    for i, row in enumerate(anchors):
        if i % 2 == 0:
            continue
        for ch, t, w in row:
            j = i * 117 + round(t * 25)
            if w >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                close.append(min(data[j - 3 : j, 0]) < 1.5)
        hand = hands[117 * i : 117 * (i + 1)]
        if sum(hand[:, 0] > 0) < 10:
            continue
        word = "".join(ch for ch, t, w in row)
        rule = intent(word)
        if rule is None:
            continue
        start = word.index(rule[1])
        targets = [round(t * 25) for _, t, _ in row[start : start + len(rule[1])]]
        a = apex(hand)
        delay = a - np.clip(a, min(targets), max(targets))
        deviations.append(abs(delay) * 40)
        print(i, rule[2], targets, a, delay * 40)
    print(
        "time to word interval ms",
        deviations,
        "median",
        np.median(deviations),
        "estimated closures",
        sum(close),
        len(close),
    )


def smooth_series(x):
    return gaussian_filter1d(x[:, [4, 8]], 1.6, axis=0).T


def hair(version):
    # Adjacent-frame optical flow at upper hair, compared with displacement
    # expected from the face. Includes translation and projected roll only.
    from itertools import chain

    if version == "review":
        files = [Path("artifacts/face06g/review.npy")]
    else:
        files = [p / f"{version}{j}.npy" for j in range(3)]
    data = np.vstack([np.loadtxt(p / (file.stem + ".csv")) for file in files])
    x, y, r = gaussian_filter1d(data[:, [2, 3, 4]], 1.6, axis=0).T
    displacement = []
    prev = None
    cv2.setNumThreads(2)
    for i, frame in enumerate(chain.from_iterable(map(frames, files))):
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        if prev is not None:
            region = np.zeros_like(prev)
            region[9:70, 106:224] = 255
            region[prev > 110] = 0
            q = cv2.goodFeaturesToTrack(prev, 45, 0.015, 4, mask=region)
            pts, ok, err = cv2.calcOpticalFlowPyrLK(
                prev, gray, q, None, winSize=(13, 13), maxLevel=2
            )
            mask = (ok[:, 0] == 1) & (err[:, 0] < 15)
            q = q[mask, 0]
            delta = pts[mask, 0] - q
            rad = np.deg2rad(r[i] - r[i - 1])
            expect = np.column_stack(
                (
                    x[i] - x[i - 1] - rad * (q[:, 1] - y[i - 1]),
                    y[i] - y[i - 1] + rad * (q[:, 0] - x[i - 1]),
                )
            )
            displacement.append(
                [
                    i,
                    len(q),
                    (
                        np.median(np.linalg.norm(delta - expect, axis=1))
                        if len(q) >= 4
                        else np.nan
                    ),
                ]
            )
        prev = gray
    dif = np.array(displacement)[:, 2]
    turns = np.flatnonzero(np.diff(np.sign(np.gradient(r))) != 0)
    near = np.zeros(len(dif), bool)
    for j in turns:
        if np.ptp(r[max(0, j - 10) : j + 11]) > 2:
            near[max(0, j - 5) : j + 6] = True
    print(
        version,
        "hair residual p95, p95 at reversals, max, peak time, valid frames",
        np.round(
            [
                np.nanpercentile(dif, 95),
                np.nanpercentile(dif[near], 95),
                np.nanmax(dif),
                (np.nanargmax(dif) + 1) / 25,
                np.isfinite(dif).sum(),
            ],
            3,
        ),
    )
    np.savetxt(p / f"{version}-hair.csv", displacement)


if __name__ == "__main__":
    if "hair" in sys.argv:
        for v in sys.argv[2:]:
            hair(v)
    elif "report" in sys.argv:
        for v in sys.argv[2:]:
            report(v)
    elif "watch" in sys.argv:
        watch()
    else:
        files = []
        for a in sys.argv[1:]:
            if a == "before":
                files.extend(
                    [
                        Path("artifacts/face06g") / k
                        for k in [
                            "review.npy",
                            "source.mp4",
                            "long-body.npy",
                            "hold.npy",
                        ]
                    ]
                )
            elif a == "bank":
                files.extend(
                    sorted(
                        f
                        for pat in ["G??.mp4", "F??.mp4", "H??.mp4"]
                        for f in bank.glob(pat)
                    )
                )
            else:
                files.append(Path(a))
        observe(files)
        hands(files)
