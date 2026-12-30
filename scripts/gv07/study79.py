"""MAIN 07 production-candidate trials. Keep generated inputs and outputs in artifacts."""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from series import guard

root = Path("artifacts/gv07")
out = root / "r79"
out.mkdir(exist_ok=True)
flash = Path("artifacts/flash")
job = flash / "gv709"
lab = Path("scripts/gesture_lab")
sys.path.insert(0, str(lab))


def guides():
    import soundfile as sf
    from analyze import skeleton
    from capsule import volume
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import resample_poly
    from scipy.spatial.transform import Rotation

    image = cv2.imread(str(root / "room/level.png"))
    image = cv2.resize(image, (320, 400))[:, 46:274]
    cv2.imwrite(str(job / "matched.png"), cv2.resize(image, (384, 672)))
    x, sr = sf.read(root / "fresh/take0.wav")
    sf.write(job / "voice.wav", resample_poly(x, 16000, sr), 16000)
    a = np.load(root / "r78/emage0.npy")[:, :66]
    q = np.array(
        skeleton(
            Rotation.from_rotvec(a.reshape(-1, 3)).as_matrix().reshape(-1, 22, 3, 3)
        )
    )[:, :, :2] * [1, -1]
    q = q[np.linspace(0, len(q) - 1, 113).round().astype(int)]
    rest = np.array(
        [
            [192, 245],
            [192, 370],
            [354, 409],
            [340, 575],
            [306, 740],
            [30, 409],
            [44, 575],
            [78, 740],
            [237, 765],
            [235, 950],
            [230, 1140],
            [147, 765],
            [149, 950],
            [154, 1140],
            [222, 222],
            [162, 222],
            [245, 241],
            [139, 241],
        ],
        float,
    )
    raw = np.tile(rest, (113, 1, 1))
    for k, j in [(2, 16), (5, 17)]:
        for d in [1, 2]:
            raw[:, k + d] = (
                raw[:, k + d - 1] + (q[:, j + 2 * d] - q[:, j + 2 * d - 2]) * 5.5
            )
    t = np.linspace(0, 1, 113)
    u = np.clip(np.minimum((t - 0.06) / 0.32, (0.94 - t) / 0.32), 0, 1)
    fade = (u**3 * (10 - 15 * u + 6 * u * u))[:, None, None]
    ease = rest + (gaussian_filter1d(raw, 2, axis=0) - rest) * fade
    motion = {"fixed": np.tile(rest, (113, 1, 1)), "emage": raw, "ease": ease}
    for key, dx, dy, tilt in [
        ("greet", 20, -270, 24),
        ("care", 104, -227, 0),
        ("explain", 70, -153, 17),
        ("joy", 58, -214, 22),
        ("listen", 48, -100, 0),
    ]:
        path = np.tile(rest, (113, 1, 1))
        for i in [7, 4] if key in ("joy", "explain") else [7]:
            sign = 1 if i == 7 else -1
            path[:, i, 0] += sign * (dx + tilt * np.sin(4 * np.pi * t))
            path[:, i, 1] += dy
            path[:, i - 1] += [sign * 14, dy * 0.12]
        motion[key] = rest + (path - rest) * fade + 0.12 * (ease - rest)
    for key, path in motion.items():
        np.save(out / (key + ".npy"), path)
        np.save(
            job / (key + ".npy"), np.stack([volume(rest)] + [volume(p) for p in path])
        )


def prepare():
    job.mkdir(exist_ok=True)
    source = Path("artifacts/gv06")
    for n in ["wav2vec", "mega/megaavatar/models"]:
        shutil.copytree(source / n, job / n, dirs_exist_ok=True)
    if not (job / "mega.safetensors").exists():
        import os

        os.link(source / "mega.safetensors", job / "mega.safetensors")
    guides()
    w = Path("scripts/wan_body.py").read_text("utf8")
    w = w.replace("14.65 *", "26 *").replace('Path("wan")', 'Path("/study/wan")')
    (job / "wan_body.py").write_text(w, "utf8")
    (job / "manifest.json").write_text(
        json.dumps(
            {
                "siblings": [
                    {"rfilename": p.relative_to(flash / "wan").as_posix()}
                    for p in (flash / "wan").rglob("*.safetensors")
                ]
            }
        )
    )
    src = (lab / "mega_probe.py").read_text("utf8")
    core = src[
        src.index("import numpy as np") : src.index(
            'if __name__ == "__main__" and "--check"'
        )
    ]
    core = (
        core.replace("w.encode(vae, 672, 384)[:, :, :1]", "None")
        .replace('"wan/transformer"', '"/study/wan/transformer"')
        .replace("6611, z, text, 14 if study11 else 18", "seed, z, text, 18")
        .replace("str(take / tag)", "str(take / name)")
        .replace('"matched-guide.npy"', 'mode+".npy"')
    )
    prefix = """import sys,os,json,time,wave
from pathlib import Path
out=take=Path.cwd()
sys.path.insert(0,str(out/'mega/megaavatar/models'))
case=True
capture=study11=False
mode,seed=sys.argv[1:3]
seed=int(seed)
name=mode+str(seed)
sys.argv.append('--matched')
os.environ.update(HF_HUB_OFFLINE='1',GENAVA_WAN_KEY='gv06talk',GENAVA_WAN_TEXT='A steady close portrait. The woman in a navy sweater with white collar speaks calmly, natural subtle movement of hands, shoulders and face. Static camera.')
"""
    (job / "probe.py").write_text(prefix + core + "\n", encoding="utf8")
    (job / "run.py").write_text("import probe\nprobe.infer()\n", "utf8")
    subprocess.run(["docker", "start", "genava07flash"], check=True)
    subprocess.run(
        [
            "docker",
            "exec",
            "-w",
            "/study/gv709",
            "genava07flash",
            "python",
            "probe.py",
            "fixed",
            "79",
            "--check",
        ],
        check=True,
    )


def generate():
    prepare()
    for seed, keys in [
        (7901, ["fixed", "emage", "ease", "greet", "care", "explain", "joy", "listen"]),
        (7902, ["fixed", "emage", "ease", "greet"]),
    ]:
        for mode in keys:
            name = mode + str(seed)
            path = job / (name + ".mp4")
            if path.exists() and int(cv2.VideoCapture(str(path)).get(7)) == 113:
                continue
            started = time.time()
            subprocess.run(
                [
                    "docker",
                    "exec",
                    "-w",
                    "/study/gv709",
                    "genava07flash",
                    "python",
                    "-u",
                    "run.py",
                    mode,
                    str(seed),
                ],
                check=True,
            )
            assert int(cv2.VideoCapture(str(path)).get(7)) == 113
            print("COMPLETE", name, time.time() - started, flush=True)


def retry():
    cap = cv2.VideoCapture(str(root / "r78/softHeart78.mp4"))
    cap.set(1, 36)
    ok, img = cap.read()
    assert ok
    cv2.imwrite(str(job / "visible.png"), cv2.resize(img[:, 55:329], (384, 672)))
    for seed in (7901, 7902):
        for mode in ("fixed", "greet"):
            name = "visible" + mode
            guide = np.load(out / (mode + ".npy"))
            from capsule import volume

            ref = guide[0].copy()
            ref[7] = [238, 495]
            ref[6] = [100, 622]
            delta = guide - guide[:1]
            path = np.tile(ref, (113, 1, 1))
            path[:, 7, 0] -= delta[:, 7, 0] * 2
            path[:, 7, 1] += delta[:, 7, 1] * 0.39
            path[:, 6, 0] += delta[:, 6, 0]
            np.save(
                job / (name + ".npy"),
                np.stack([volume(ref)] + [volume(p) for p in path]),
            )
            script = (
                (job / "probe.py")
                .read_text("utf8")
                .replace("matched.png", "visible.png")
            )
            (job / "visibleprobe.py").write_text(script + "\ninfer()\n", "utf8")
            dest = job / f"{name}{seed}.mp4"
            if not dest.exists():
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        "-w",
                        "/study/gv709",
                        "genava07flash",
                        "python",
                        "-u",
                        "visibleprobe.py",
                        name,
                        str(seed),
                    ],
                    check=True,
                )
            assert int(cv2.VideoCapture(str(dest)).get(7)) == 113
            print("COMPLETE", dest.stem, flush=True)


def utterances():
    import io
    import re
    import tarfile
    from importlib import import_module

    import soundfile as sf
    import studio

    dialog = import_module("dialog")
    prev = root / "r78"
    rows = {}
    for line in (prev / "dev.tsv").read_text("utf8").splitlines():
        r = line.split("\t")
        if 70400 <= int(r[-2]) <= 134400:
            rows.setdefault(r[0], r)
        if len(rows) == 10:
            break
    assert len(rows) == 10
    chosen = {r[1]: r[3] for r in rows.values()}
    assert list(chosen)[:5] == json.loads((prev / "real.json").read_text())["files"]
    assert len(set(chosen.values())) == 10
    clips = {}
    with tarfile.open(prev / "dev.tar.gz", "r|gz") as tar:
        for member in tar:
            n = Path(member.name).name
            if n in chosen:
                x, sr = sf.read(
                    io.BytesIO(tar.extractfile(member).read()), dtype="float32"
                )
                assert sr == 16000
                clips[n] = (np.clip(x, -0.999, 0.999) * 32767).astype(np.int16)
    for group in (0, 1):
        audio = np.zeros(1180 * 640, np.int16)
        beats = []
        for i, n in enumerate(list(chosen)[group * 5 : group * 5 + 5]):
            a = i * 234 * 640
            voice = clips[n]
            audio[a + 5760 : a + 5760 + len(voice)] = voice
            z = studio.logits(audio[a : a + 234 * 640])
            chars = re.sub("[^가-힣]", "", chosen[n])
            ids = studio.proc.tokenizer(chars).input_ids
            anchors = [
                [ch, t, q]
                for ch, (t, q) in zip(
                    chars, dialog.align(z, ids, studio.model), strict=True
                )
            ]
            beats.extend([{"anchors": anchors}, {"anchors": []}])
        sf.write(out / f"group{group}.wav", audio[: 1170 * 640], 16000)
        yield group, audio, beats


def speech():
    import base64

    import series as s
    import studio

    scores = {}
    for group, audio, beats in utterances():
        base = np.zeros((1180, 2))
        for i in range(0, 10, 2):
            a = 117 * i
            base[a : a + 234] = studio.lips(
                audio[a * 640 : (a + 234) * 640], beats[i]["anchors"]
            )
        centers = [
            i * 117 + round(t * 25)
            for i, b in enumerate(beats)
            for ch, t, q in b["anchors"]
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
        ]
        distance = np.min(abs(np.arange(1170)[:, None] - centers), axis=1)
        mask = (distance >= 5) & (
            np.std(audio[: 1170 * 640].reshape(-1, 640), axis=1) > 850
        )
        for key in ("plain", "ko", "hard", "soft", "feedback"):
            name = f"speech79{group}{key}"
            c = base.copy()
            if key == "plain":
                c[:, 0] = 1
                c[:, 1] = 0
            if key in ("hard", "soft", "feedback"):
                targets = centers
                if key == "feedback":
                    targets = scores[f"speech79{group}ko"]["miss"]
                for k in targets:
                    hard = key != "soft"
                    c[k - 2 : k if hard else k - 1, :] = 0
                    for offset, g in enumerate([0.35, 0.8, 1, 0.6, 0.15]):
                        idx = k + offset
                        c[idx, 0] = max(c[idx, 0], g)
                        c[idx, 1] = max(c[idx, 1], g * (0.020 if hard else 0.014))
            prior = root / ("plain78.txt" if key == "plain" else "ko78.txt")
            if group == 0 and key in ("plain", "ko"):
                y = np.loadtxt(prior)[:, 2]
            else:
                if not (root / (name + ".txt")).exists():
                    timeline = studio.Timeline()
                    timeline.say("fixture", audio, c)
                    engine = studio.Engine()
                    frames = []
                    started = time.monotonic()
                    try:
                        for _ in range(118):
                            for (jpg, _), _lab in engine.send(*timeline.batch()):
                                frames.append(
                                    cv2.imdecode(
                                        np.frombuffer(base64.b64decode(jpg), np.uint8),
                                        1,
                                    )[:, :, ::-1]
                                )
                    finally:
                        engine.close()
                    s.encode(name, frames[:1170], out / f"group{group}.wav")
                    print(name, "seconds", time.monotonic() - started, flush=True)
                    del frames
                    s.study.trace(name)
                y = np.loadtxt(root / (name + ".txt"))[:, 2]
            row = s.lip(y, beats)
            row.update(
                off=int((y[mask] < 1.5).sum()),
                voiced=int(mask.sum()),
                step=float(np.percentile(abs(np.diff(y)), 95)),
            )
            scores[name] = row
            print(name, row, flush=True)
            (out / "speech.json").write_text(json.dumps(scores))


def assess():
    import mediapipe as mp

    v = mp.tasks.vision
    hands = v.HandLandmarker.create_from_options(
        v.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(root / "hand.task")),
            num_hands=2,
        )
    )
    face = v.FaceLandmarker.create_from_options(
        v.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_path="models/perception/face_landmarker.task"
            )
        )
    )
    table = {}
    for path in sorted(job.glob("*79*.mp4")):
        cap = cv2.VideoCapture(str(path))
        rows = []
        thumbs = []
        speed = []
        last = []
        prior = None
        lower = []
        lips = []
        nose = []
        overlap = []
        for i in range(113):
            ok, frame = cap.read()
            assert ok
            if i % 14 == 0:
                thumbs.append(cv2.resize(frame, (96, 168)))
            image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
            )
            arms = hands.detect(image).hand_landmarks
            pts = face.detect(image).face_landmarks
            rows.append(int(bool(arms)))
            if pts:
                xy = np.array([[q.x * 384, q.y * 672] for q in pts[0]])
                nose.append(xy[1])
                lips.append(
                    70
                    * np.linalg.norm(xy[13] - xy[14])
                    / np.linalg.norm(xy[33] - xy[263])
                )
                a, b = xy.min(0), xy.max(0)
                overlap.append(
                    any(
                        a[0] < p.x * 384 < b[0] and a[1] < p.y * 672 < b[1]
                        for hand in arms
                        for p in hand
                    )
                )
            wrists = [np.array([h[0].x * 384, h[0].y * 672]) for h in arms]
            if prior is not None:
                if wrists and last:
                    speed.extend(
                        min(np.linalg.norm(w - w0) for w0 in last) for w in wrists
                    )
                lower.append(float(cv2.absdiff(prior[430:], frame[430:]).mean()))
            last = wrists
            prior = frame
        cap.release()
        assert len(thumbs) == 9
        cv2.imwrite(str(out / (path.stem + ".jpg")), np.hstack(thumbs))
        p95 = lambda x: round(float(np.percentile(x, 95)), 3) if len(x) else None
        table[path.stem] = {
            "hand": sum(rows),
            "start": sum(rows[:8]),
            "end": sum(rows[-8:]),
            "overlap": int(sum(overlap)),
            "speed": p95(speed),
            "faces": len(nose),
            "head": p95(np.linalg.norm(np.diff(nose, n=2, axis=0), axis=1))
            if len(nose) == 113
            else None,
            "open": p95(lips),
            "lower": p95(lower),
            "maxChange": max(lower),
        }
        (out / "gestures.json").write_text(json.dumps(table))
    hands.close()
    face.close()


def browser():
    import trials

    dest = out / "room"
    dest.mkdir(exist_ok=True)
    trials.web(dest, repeats=46)


def follow():
    retry()
    assess()
    speech()
    browser()


def mocap(key):
    import hashlib
    import io

    from scipy.spatial.transform import Rotation

    raw = (out / f"{key}.bvh").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == {
            "13_27": "a39a336da6aedd372ea4f129f02a634a775853a92786510fad5a2a64356ad3ed",
            "14_24": "91017c6f937735510f3460897bb660e85e4ef3891da89f7e0c654fc9c93f1278",
        }[key]
    )
    header, body = raw.decode().split("MOTION")
    count, period, values = body.strip().split("\n", 2)
    frames = np.loadtxt(io.StringIO(values))
    assert len(frames) == int(count.split(":")[1])
    frames = frames[1 :: round(1 / 24 / float(period.split(":")[1]))]
    stack = []
    pos = {}
    rotations = {}
    j = 0
    for line in header.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] in ["ROOT", "JOINT", "End"]:
            stack.append(fields[1])
        elif fields[0] == "}":
            stack.pop()
        elif fields[0] == "OFFSET":
            offset = np.array(fields[1:], float)
        elif fields[0] == "CHANNELS":
            k = stack[-1]
            j += int(fields[1])
            assert fields[-3:] == ["Zrotation", "Yrotation", "Xrotation"]
            r = Rotation.from_euler(
                "ZYX", frames[:, j - 3 : j], degrees=True
            ).as_matrix()
            if len(stack) == 1:
                pos[k] = np.zeros((len(frames), 3))
                rotations[k] = np.broadcast_to(np.eye(3), r.shape)
            else:
                parent = stack[-2]
                pos[k] = pos[parent] + rotations[parent] @ offset
                rotations[k] = rotations[parent] @ r
    assert frames.shape[1] == j
    width = np.median(np.linalg.norm(pos["LeftArm"] - pos["RightArm"], axis=1))
    hands = (
        np.stack([pos[s + "Hand"] - pos[s + "Arm"] for s in ["Left", "Right"]], 1)[
            :, :, :2
        ]
        * [1, -1]
        / width
    )
    speed = np.linalg.norm(np.diff(hands, axis=0), axis=2) * 24
    windows = [
        (speed[i : i + 112, s].sum(), i, s)
        for i in range(24, len(hands) - 137, 12)
        for s in (0, 1)
    ]
    _, start, side = sorted(windows)[len(windows) // 2]
    return hands[start : start + 113, side], {
        "start": start,
        "side": side,
        "speed95": float(np.percentile(speed, 95)),
        "frames": len(hands),
    }


def human():
    from capsule import volume

    info = {}
    for key in ["13_27", "14_24"]:
        hand, stats = mocap(key)
        info[key] = stats
        base = np.load(out / "fixed.npy")[0]
        base[7] = [238, 495]
        base[6] = [100, 622]
        f = np.linspace(0, 1, 113)[:, None]
        residual = hand - (hand[:1] * (1 - f) + hand[-1:] * f)
        dist = np.max(np.linalg.norm(residual, axis=1))
        path = np.tile(base, (113, 1, 1))
        path[:, 7] += residual * min(115 / max(dist, 1e-6), 324)
        path[:, 6] += 0.28 * (path[:, 7] - base[7])
        stats["delta"] = float(dist)
        stats["realized"] = float(
            np.percentile(np.linalg.norm(np.diff(path[:, 7], axis=0), axis=1), 95)
        )
        np.save(out / f"cmu{key}.npy", path)
        (out / "cmu.json").write_text(json.dumps(info))
        frames = np.stack([volume(base)] + [volume(p) for p in path])
        for gain in [1, 2]:
            mode = f"cmu{key}x{gain}"
            np.save(job / (mode + ".npy"), frames)
            script = (job / "visibleprobe.py").read_text("utf8")
            assert "return y + tok.transpose" in script
            script = script.replace(
                "return y + tok.transpose", f"return y + {gain} * tok.transpose"
            )
            (job / "cmu.py").write_text(script, "utf8")
            dest = job / f"{mode}7901.mp4"
            if not dest.exists():
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        "-w",
                        "/study/gv709",
                        "genava07flash",
                        "python",
                        "-u",
                        "cmu.py",
                        mode,
                        "7901",
                    ],
                    check=True,
                )
            assert int(cv2.VideoCapture(str(dest)).get(7)) == 113
            print("COMPLETE", dest.stem, flush=True)
    assess()


if __name__ == "__main__":
    guard()
    {
        "generate": generate,
        "human": human,
        "follow": follow,
        "browser": browser,
        "assess": assess,
        "speech": speech,
        "retry": retry,
    }[sys.argv[1]]()
