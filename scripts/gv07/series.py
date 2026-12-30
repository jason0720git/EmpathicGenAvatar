"""Local 07 experiments. Run from the repository root via research_cycle."""

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import study
from gestures import motion
from imageio_ffmpeg import get_ffmpeg_exe

root = study.root
audio = Path("artifacts/face06k/mix.wav")


def guard():
    subprocess.run([sys.executable, "scripts/face02/policy.py", "guard"], check=True)


def encode(name, frames, sound=audio, fps=25):
    it = iter(frames)
    first = next(it)
    h, w = first.shape[:2]
    cmd = [
        get_ffmpeg_exe(),
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if sound:
        cmd += ["-i", str(sound), "-c:a", "aac"]
    cmd += [
        "-c:v",
        "libx264",
        "-crf",
        "13",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(root / (name + ".mp4")),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        p.stdin.write(first.tobytes())
        for f in it:
            assert f.shape == first.shape and f.dtype == np.uint8
            p.stdin.write(f.tobytes())
        p.stdin.close()
        if p.wait():
            raise RuntimeError(name)


def torso(x, scale):
    # Approximate chest surface, camera at 740px focal distance. Pin upper neck.
    y, u = np.mgrid[0:400, 0:320].astype(np.float32)
    v = u - 163
    mask = np.clip((y - 231 + np.minimum(abs(v) * 0.1, 10)) / 42, 0, 1)
    mask = mask**2 * (3 - 2 * mask)
    depth = np.sqrt(np.clip(1 - (v / 163) ** 2, 0, 1)) * mask
    t = np.arange(len(x)) / 25
    breath = np.sin(2 * np.pi * t / 4.31 + 0.39 * np.sin(t * 0.83)) + 0.17 * np.cos(
        t * 2.67
    )
    for i, f in enumerate(x):
        dz = scale * 5 * depth * breath[i]
        tilt = scale * 0.005 * np.sin(t[i] * 1.27) * v
        sx = u - v * dz / 740
        sy = y + mask * (scale * 1.25 * breath[i] + tilt) - (y - 315) * dz / 740
        yield cv2.remap(
            f,
            sx.astype(np.float32),
            sy.astype(np.float32),
            cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REFLECT_101,
        )


def measure(name):
    study.trace(name)
    s = study.stats(name)
    s["hits"] = 8 - len(s["scaled_miss"])
    print(name, s, flush=True)
    return s


def save(i, data):
    guard()
    (root / f"stage{i}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )


def body():
    x = np.load(root / "bank.npy", mmap_mode="r")
    results = {"bank": study.stats("bank")}
    for name, scale in [("breath", 1), ("sway", 3)]:
        encode(name, torso(x, scale))
        results[name] = measure(name)
    save(2, results)


def gpu(name, seed=42, ctrl=None, fresh=False):
    import wave

    c = "empathic-avatar-avatar-worker-trt10-1"
    folder = "/tmp/gv07series"

    def run(*args):
        subprocess.run(["docker", *args], check=True)

    run("exec", c, "mkdir", "-p", folder)
    paths = [
        "artifacts/face06k/07.png",
        "scripts/face06e/live.py",
        "scripts/face06j/korean.py",
        "scripts/face06k/pilot.py",
        "scripts/gv07/gestures.py",
        "scripts/gv07/control.py",
    ]
    if name.startswith("idle"):
        with wave.open(str(root / "long.wav"), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            w.writeframes(bytes(3510 * 1280))
        (root / "beats.json").write_text(json.dumps([{"anchors": []}] * 30))
        paths += [root / "long.wav", root / "beats.json"]
    else:
        np.save(root / "motion.npy", ctrl)
        folder_in = root / "fresh" if fresh else Path("artifacts/face06j/level2")
        paths += [root / "motion.npy", folder_in / "long.wav", folder_in / "beats.json"]
    for p in paths:
        run("cp", str(p), c + ":" + folder + "/")
    run(
        "exec",
        "-e",
        "PYTHONPATH=/worker:/opt/ditto",
        c,
        "python",
        "-u",
        folder + "/control.py",
        name,
        str(seed),
    )
    for src, ext in [("E.npy", ".npy"), ("ctrl.txt", ".csv")]:
        run("cp", c + ":" + folder + "/" + src, str(root / (name + ext)))
    x = np.load(root / (name + ".npy"), mmap_mode="r")
    encode(
        name,
        torso(x, 1),
        None
        if name.startswith("idle")
        else (root / "fresh/both.wav" if fresh else audio),
    )


def idle():
    for name, seed in [("idleLoop", 42), ("idleA", 42), ("idleB", 73)]:
        gpu(name, seed)


def score_idle():
    import time

    import mediapipe as mp

    result = {}
    for name in ["idleLoop", "idleA", "idleB"]:
        path = root / (name + ".mp4")
        for _ in range(420):
            if path.exists() and time.time() - path.stat().st_mtime > 4:
                break
            time.sleep(2)
        cap = cv2.VideoCapture(str(path))
        frames = []
        v = mp.tasks.vision
        opt = v.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_path="models/perception/face_landmarker.task"
            )
        )
        with v.FaceLandmarker.create_from_options(opt) as detector:
            for i in range(3510):
                ok, f = cap.read()
                assert ok
                rgb = cv2.cvtColor(f[40:360], cv2.COLOR_BGR2RGB)
                lm = detector.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                ).face_landmarks
                assert len(lm) == 1, (name, i)
                xy = 320 * np.array([(u.x, u.y) for u in lm[0]])
                frames.append(
                    [
                        *xy[1],
                        70
                        * np.linalg.norm(xy[13] - xy[14])
                        / np.linalg.norm(xy[33] - xy[263]),
                        (xy[1, 0] - xy[[33, 263], 0].mean()),
                    ]
                )
        cap.release()
        x = np.array(frames)
        np.savetxt(root / (name + ".txt"), x)
        a = np.linalg.norm(np.diff(x[:, :2], n=2, axis=0), axis=1)
        joins = np.r_[a[1164:1175], a[2334:2345]]
        result[name] = {
            "join95": np.percentile(joins, 95),
            "peak": max(joins),
            "p95": np.percentile(a, 95),
            "open": int(sum(x[:, 2] > 2)),
            "repeat": np.corrcoef(x[:-1170, 0], x[1170:, 0])[0, 1],
            "lateral": np.ptp(x[:, 3]),
        }
        print(name, result[name], flush=True)
    save(3, result)


dialogs = [
    ("오늘 면접에 합격했어요.", "정말 기뻐요. 마음껏 축하받으세요."),
    ("발표가 너무 불안해요.", "많이 부담되죠. 마음을 편하게 먹어요."),
    ("박물관은 몇 시에 문을 여나요?", "보통 아홉 시부터 문을 열어요."),
    ("반가워요. 처음 왔어요.", "반갑습니다. 편하게 말씀해 보세요."),
    ("파란 봉투를 보셨나요?", "맨 밑에 파란 봉투가 보여요."),
]


def fresh_audio():
    import os
    import wave

    from scipy.signal import resample_poly

    os.environ["HF_HOME"] = str(Path("artifacts/hf").resolve())
    sys.path.insert(0, "scripts/face06h")
    import dialog

    p = root / "fresh"
    p.mkdir(exist_ok=True)
    texts = [s for pair in dialogs for s in pair]
    (p / "lines.json").write_text(json.dumps(texts), encoding="utf8")
    # Local system voice only. No network TTS.
    ps = """
 Add-Type -AssemblyName System.Speech
 $s=New-Object System.Speech.Synthesis.SpeechSynthesizer
 $s.SelectVoice('Microsoft Heami Desktop')
 $i=0
 foreach($line in (Get-Content lines.json -Raw|ConvertFrom-Json)){
 $s.SetOutputToWaveFile((Join-Path (Get-Location) "take$i.wav"))
 $s.Speak($line)
 $s.SetOutputToNull()
 $i++
 }
 $s.Dispose()
 """
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "$ErrorActionPreference='Stop';" + ps,
        ],
        cwd=p,
        check=True,
    )
    rows = []
    chunks = []
    for i, line in enumerate(texts):
        with wave.open(str(p / f"take{i}.wav")) as w:
            assert w.getsampwidth() == 2 and w.getnchannels() == 1
            a = resample_poly(
                np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float),
                16000,
                w.getframerate(),
            )
        assert 16000 < len(a) < 74880 and max(abs(a)) > 100
        rows.append([line, len(a) / 16000])
        chunks.append(
            np.pad(a, (0, 74880 - len(a))).clip(-32768, 32767).astype(np.int16)
        )
    for file in ["both", "long"]:
        with wave.open(str(p / (file + ".wav")), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            w.writeframes(
                b"".join(
                    a.tobytes() if i % 2 or file == "both" else bytes(a.nbytes)
                    for i, a in enumerate(chunks)
                )
            )
    (p / "text.json").write_text(json.dumps(rows))
    dialog.p = p
    dialog.align_all()
    beats = [
        {"index": i, "question": i % 2 == 0, "anchors": a if i % 2 else []}
        for i, a in enumerate(json.loads((p / "anchors.json").read_bytes()))
    ]
    (p / "beats.json").write_text(json.dumps(beats))


def lip(y, beats):
    targets = []
    for b, row in enumerate(beats):
        for ch, sec, q in row["anchors"]:
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                targets.append(b * 117 + round(sec * 25))
    assert targets and all(5 <= k < len(y) - 5 for k in targets)
    return {
        "n": len(targets),
        "hits": [
            sum(
                int(min(y[k + d - 3 : k + d]) < 1.5 and max(y[k + d : k + d + 4]) > 2)
                for k in targets
            )
            for d in [-2, -1, 0, 1, 2]
        ],
        "miss": [
            k
            for k in targets
            if not (min(y[k - 3 : k]) < 1.5 and max(y[k : k + 4]) > 2)
        ],
    }


def fresh_score(name):
    study.trace(name)
    x = np.loadtxt(root / (name + ".txt"))
    data = lip(x[:, 2], json.loads((root / "fresh/beats.json").read_bytes()))
    s = study.stats(name)
    data.update(edge=s["edge"], idle=s["idle_open"])
    return data


def metadata():
    import struct
    from collections import Counter

    data = {}
    for prefix in ["TS", "VS", "TL", "VL"]:
        path = next(Path("E:/__DATASET__/KOR_VOICE_3DFACE").rglob(prefix + ".zip"))
        with path.open("rb") as f:
            f.seek(-98, 2)
            tail = f.read()
            big = tail.startswith(b"PK\x06\x06")
            n, size = struct.unpack_from(
                "<QQ" if big else "<HI", tail, 32 if big else 86
            )
            f.seek(-size - (98 if big else 22), 2)
            blob = f.read(size)
        pos = 0
        count = Counter()
        for _ in range(n):
            assert blob[pos : pos + 4] == b"PK\x01\x02"
            a, b, c = struct.unpack_from("<HHH", blob, pos + 28)
            ext = blob[pos + 46 : pos + 46 + a].rsplit(b".", 1)[-1].lower()
            if ext in (b"json", b"obj", b"wav", b"png", b"txt"):
                count[ext.decode()] += 1
            pos += 46 + a + b + c
        assert pos == size
        data[prefix] = dict(count)
    return data


def korean():
    p = Path("artifacts/face06k/full")
    beats = json.loads((p / "beats.json").read_bytes())
    rows = {m: lip(np.loadtxt(p / f"07-full-{m}.csv")[:, 2], beats) for m in "BE"}
    rows["inventory"] = metadata()
    print(rows, flush=True)
    fresh_audio()
    gpu("freshE", ctrl=motion(1170, "bank"), fresh=True)
    rows["freshE"] = fresh_score("freshE")
    save(4, rows)


def expression():
    x = motion(1170, "bank")
    smile = x.copy()
    smile[:, 3:5] = 0
    smile[:, 6:] = 0
    gaze = x.copy()
    gaze[:, 5:] = 0
    t = np.arange(1170)
    # Keep a pronounced smile into the answer to stress articulation.
    strong = x.copy()
    strong[:, 5] = np.maximum(
        strong[:, 5], 0.8 * np.exp(-0.5 * ((t % 234 - 139) / 43) ** 2)
    )
    soft = strong.copy()
    beats = json.loads(Path("artifacts/face06j/level2/beats.json").read_bytes())
    for b, row in enumerate(beats):
        for ch, sec, q in row["anchors"]:
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                k = b * 117 + round(sec * 25)
                soft[:, 5] *= 1 - 0.92 * np.exp(-0.5 * ((t - k + 1) / 3) ** 2)
    out = {}
    for name, ctrl in [
        ("gaze", gaze),
        ("smile", smile),
        ("strong", strong),
        ("soft", soft),
    ]:
        gpu(name, ctrl=ctrl)
        out[name] = measure(name)
        print(name, flush=True)
    base = np.loadtxt(root / "head.txt")
    for name, metrics in out.items():
        obs = np.loadtxt(root / (name + ".txt"))
        ctrl = np.loadtxt(root / (name + ".csv"))
        for label, a, b in [("iris", 3, 5), ("width", 5, 7)]:
            mask = (abs(ctrl[:, a]) > 0.02) & (obs[:, 4] > 0.17)
            if mask.sum() > 2:
                metrics[label] = float(
                    np.corrcoef(ctrl[mask, a], (obs - base)[mask, b])[0, 1]
                )
        metrics["meanWidth"] = float((obs - base)[:, 7].mean())
    save(5, out)


def intent(text):
    text = text.replace(" ", "")
    if any(
        x in text
        for x in (
            "잠깐",
            "그만",
            "아니",
            "취소",
            "합격못",
            "못했",
            "안됐",
            "떨어",
            "불합격",
            "실패",
        )
    ):
        return "neutral"
    rules = [
        ("concern", ("불안", "급하", "급하게", "힘들", "걱정", "슬퍼", "무거워")),
        ("celebrate", ("합격", "마쳤", "성공", "해냈", "수상")),
        ("recall", ("예약", "몇시", "언제", "어디", "시간")),
        ("welcome", ("반가", "처음왔", "같이와", "안녕")),
        ("consider", ("먹으", "메뉴", "음료", "추천")),
    ]
    return next(
        (name for name, keys in rules if any(k in text for k in keys)), "neutral"
    )


def contextual(text):
    import re
    import unicodedata

    text = re.sub(r"[^가-힣]", "", unicodedata.normalize("NFC", text))
    if any(
        w in text
        for w in [
            "취소",
            "그만",
            "잠깐",
            "불합격",
            "떨어졌",
            "실패",
            "아니",
            "안됐",
            "못했",
            "하지마",
            "합격못",
            "않았",
        ]
    ):
        return "neutral"
    if "무거" in text and not any(w in text for w in ["마음", "기분", "심정"]):
        return "neutral"
    if any(w in text for w in ["긴장", "불안", "두려", "힘들", "걱정", "지쳤"]):
        return "concern"
    if "환영" in text or "어서오" in text:
        return "welcome"
    return intent(text)


def routing_test():
    cases = [
        ("가방이 무거워서 내려놨어요", "neutral"),
        ("마음이 무거워요", "concern"),
        ("언제든 오셔도 돼요", "welcome"),
        ("우리 집에 오신 걸 환영합니다", "welcome"),
        ("시험에 합격하지 않았어요", "neutral"),
        ("성공한 건 아니에요", "neutral"),
        ("면접 앞두고 긴장돼요", "concern"),
        ("다음 기차는 몇 시예요", "recall"),
        ("좋은 메뉴를 추천해 주세요", "consider"),
        ("좋은 소식이에요", "celebrate"),
        ("아까 예약한 거 취소할게요", "neutral"),
        ("사진을 찍어도 될까요", "neutral"),
    ]
    assert all(intent(q) == contextual(q) for q, _ in dialogs)
    results = {}
    for f in (intent, contextual):
        miss = [i for i, (text, target) in enumerate(cases) if f(text) != target]
        results[f.__name__] = {
            "n": len(cases),
            "correct": len(cases) - len(miss),
            "miss": miss,
        }
    print(results)
    (root / "routing.json").write_text(json.dumps(results, indent=2))
    return results


def route(cues, n=1170, selector=intent):
    from gestures import BANK

    t = np.arange(n)
    x = np.zeros((n, 8))
    # Keep only the base drift; use no hand-authored per-dialogue events.
    x[:, 0] = 0.41 * np.sin(0.071 * t) + 0.22 * np.sin(0.119 * t)
    x[:, 1] = 0.66 * np.sin(0.049 * t) + 0.22 * np.sin(0.084 * t)
    x[:, 2] = 0.48 * np.sin(0.033 * t)
    drift = x.copy()
    last = {}
    events = []
    for start, text in cues:
        name = selector(text)
        if name == "neutral":
            u = np.clip((t - start) / 9, 0, 1)
            x = drift + (x - drift) * (1 - u**3 * (10 - 15 * u + 6 * u * u))[:, None]
            continue
        if start - last.get(name, -200) < 100:
            continue
        last[name] = start
        events.append([start, name])
        for j, amp in enumerate(BANK[name]):
            d = t - start - (0 if j in (3, 4) else 4)
            u = np.clip(np.minimum(d / 15, (56 - d) / 41), 0, 1)
            x[:, j] += amp * u**3 * (10 - 15 * u + 6 * u * u)
    return x, events


def dialogue():
    test = [x[0] for x in dialogs] + [
        "축하할 일이 아니에요",
        "합격 못 했어요",
        "오늘 불합격했어요",
        "잠깐 멈춰요",
        "그만할래요",
        "무슨 음료가 좋으세요?",
        "짐이 무거워요",
        "간신히 해냈어요",
        "어디에서 만날까요?",
        "언제든 환영해요",
    ]
    expected = (
        ["celebrate", "concern", "recall", "welcome", "neutral"]
        + ["neutral"] * 5
        + ["consider", "neutral", "celebrate", "recall", "welcome"]
    )
    pred = [intent(q) for q in test]
    fixed = ["consider", "celebrate", "recall", "concern", "welcome"] * 3
    rows = {}
    for k, y in [("fixed", fixed), ("rule", pred), ("reverse", pred[::-1])]:
        rows[k] = {
            "correct": sum(a == b for a, b in zip(y, expected, strict=True)),
            "n": len(test),
            "miss": [
                i for i, (a, b) in enumerate(zip(y, expected, strict=True)) if a != b
            ],
        }
    p = root / "fresh"
    timing = json.loads((p / "text.json").read_bytes())
    cues = [
        (234 * i + round(timing[2 * i][1] * 25), q) for i, (q, _) in enumerate(dialogs)
    ]
    ctrl, events = route(cues)
    gpu("auto", ctrl=ctrl, fresh=True)
    rows["auto"] = fresh_score("auto")
    rows["auto"]["events"] = events
    rows["fixedVideo"] = fresh_score("freshE")
    testcues = [
        (50, "합격했어요"),
        (60, "합격했어요"),
        (70, "잠깐"),
        (270, "걱정돼요"),
        (288, "그만"),
        (490, "반가워요"),
        (513, "잠깐"),
    ]
    cut, events = route(testcues)
    gpu("cut", ctrl=cut, fresh=True)
    rows["cut"] = fresh_score("cut")
    rows["cut"]["events"] = events
    rows["cut"]["post"] = float(np.abs((cut - route([])[0])[[79, 297, 522]]).max())

    def blinks(name):
        ratio = np.loadtxt(root / (name + ".txt"))[:, 4]
        idx = np.flatnonzero(np.diff(np.r_[False, ratio < 0.17].astype(int)) == 1)
        return np.diff(idx).tolist()

    rows["auto"]["blinkIntervals"] = blinks("auto")
    gpu("variable", ctrl=ctrl, fresh=True)
    rows["variable"] = fresh_score("variable")
    rows["variable"]["blinkIntervals"] = blinks("variable")
    results = json.loads((root / "round.json").read_bytes())
    for idx in [3, 1, 2]:
        m = results["round" + str(idx)]
        if (
            set(m["miss"]) < set(results["freshE"]["miss"])
            and max(m["roundPeaks"]) <= 10
            and m["edge"] <= 1
            and m["idle"] == 0
        ):
            name = "combined" + str(idx)
            gpu(name, ctrl=ctrl, fresh=True)
            rows[name] = fresh_score(name)
            rows[name]["blinkIntervals"] = blinks(name)
            if not rows[name]["miss"]:
                break
    save(6, rows)


def rounded():
    more = sys.argv[1] == "mid"
    result = json.loads((root / "round.json").read_bytes()) if more else {}
    beats = json.loads((root / "fresh/beats.json").read_bytes())
    targets = [
        b * 117 + round(sec * 25)
        for b, row in enumerate(beats)
        for ch, sec, q in row["anchors"]
        if (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
        and (ord(ch) - 44032) // 28 % 21 == 8
        and q >= 0.001
    ]
    for name in ["round3"] if more else ["freshE", "round1", "round2"]:
        if name != "freshE":
            gpu(name, ctrl=motion(1170, "bank"), fresh=True)
            result[name] = fresh_score(name)
        else:
            result[name] = json.loads((root / "stage4.json").read_bytes())["freshE"]
        x = np.loadtxt(root / (name + ".txt"))
        result[name]["roundPeaks"] = [float(max(x[k : k + 4, 2])) for k in targets]
        print(name, result[name], flush=True)
    guard()
    (root / "round.json").write_text(json.dumps(result, indent=2))


def hand_check():
    import mediapipe as mp

    v = mp.tasks.vision
    hands = v.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(root / "hand.task")),
        num_hands=2,
    )
    face = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
    results = {}
    with (
        v.HandLandmarker.create_from_options(hands) as h,
        v.FaceLandmarker.create_from_options(face) as f,
    ):
        for name in ["wave", "heart", "listen", "slowA", "slowB"]:
            cap = cv2.VideoCapture(str(study.flash / (name + ".mp4")))
            found = []
            overlap = []
            face_lost = []
            gap = []
            frames = []
            for i in range(81):
                ok, bgr = cap.read()
                assert ok
                a = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                frames.append(a)
                im = mp.Image(image_format=mp.ImageFormat.SRGB, data=a)
                hand = h.detect(im).hand_landmarks
                lm = f.detect(im).face_landmarks
                if hand:
                    found.append(i)
                if len(lm) != 1:
                    face_lost.append(i)
                    continue
                xy = np.array([(u.x * 384, u.y * 480) for u in lm[0]], np.float32)
                hull = cv2.convexHull(xy)
                gap.append(
                    float(
                        70
                        * np.linalg.norm(xy[13] - xy[14])
                        / np.linalg.norm(xy[33] - xy[263])
                    )
                )
                if any(
                    cv2.pointPolygonTest(hull, (u.x * 384, u.y * 480), False) >= 0
                    for pts in hand
                    for u in pts
                ):
                    overlap.append(i)
            cap.release()
            encode(name, frames, None, 24)
            results[name] = {
                "detected": len(found),
                "first": sum(i < 8 for i in found),
                "last": sum(i >= 73 for i in found),
                "overlap": len(overlap),
                "lost": len(face_lost),
                "open": sum(k > 2 for k in gap),
                "returnMAE": float(np.abs(frames[0].astype(float) - frames[-1]).mean()),
            }
            print(name, results[name], flush=True)
    for name, record in results.items():
        record["auto_enabled"] = False
        record["candidate"] = name == "listen" or (
            record["detected"] >= 12
            and record["overlap"] == 0
            and record["last"] == 0
            and record["lost"] == 0
        )
        record["file"] = name + ".mp4"
    guard()
    (root / "hands.json").write_text(json.dumps(results, indent=2))


def wan():
    for file in ["gestures.py", "control.py"]:
        subprocess.run(
            ["docker", "cp", "scripts/gv07/" + file, "genava07flash:/study/" + file],
            check=True,
        )
    subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            "HF_HUB_OFFLINE=1",
            "genava07flash",
            "python",
            "-u",
            "control.py",
            "wan",
        ],
        check=True,
    )

    hand_check()
    routing_test()


def verify():
    """Recompute saved development outcomes, including the raw and scaled checks."""

    def read(name):
        return json.loads((root / (name + ".json")).read_bytes())

    for stage in ["stage2", "stage5"]:
        for name, metrics in read(stage).items():
            for key, value in study.stats(name).items():
                assert metrics[key] == value, (name, key)
    for name, metrics in read("stage3").items():
        x = np.loadtxt(root / (name + ".txt"))
        assert len(x) == 3510 and np.isfinite(x).all()
        assert int(sum(x[:, 2] > 2)) == metrics["open"]
        peaks = []
        for j in (1170, 2340):
            for i in range(j - 5, j + 6):
                peaks.append(np.linalg.norm(x[i + 1, :2] - 2 * x[i, :2] + x[i - 1, :2]))
        assert abs(np.percentile(peaks, 95) - metrics["join95"]) < 1e-6
    beats = json.loads((root / "fresh/beats.json").read_bytes())
    for name, metrics in {**read("round"), **read("stage6")}.items():
        if "hits" not in metrics:
            continue
        if name == "fixedVideo":
            name = "freshE"
        x = np.loadtxt(root / (name + ".txt"))
        assert len(x) == 1170 and np.isfinite(x).all()
        for key, value in lip(x[:, 2], beats).items():
            assert metrics[key] == value, (name, key)
    a = route([(100, "합격했어요")])[0]
    b, events = route([(100, "합격했어요"), (102, "합격했어요"), (119, "그만")])
    baseline = route([])[0]
    assert len(events) == 1 and np.array_equal(a[:119], b[:119])
    assert np.array_equal(a[:100], baseline[:100])
    assert np.array_equal(b[128:], baseline[128:])
    assert intent("불합격했어요") == "neutral"
    assert intent("처음 왔어요") == "welcome"
    print("Verified stage outcomes, cooldown, causality and cancellation.")


approved = Path.home() / "AppData/Local/ResearchHub/lab/preview-v1/approved"
dest = Path("apps/web/public/face05/media/j")


def panel(img, title):
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", (320, 440), "#102732")
    im.paste(Image.fromarray(cv2.resize(img, (320, 400))[:, :, ::-1]), (0, 40))
    d = ImageDraw.Draw(im)
    d.text(
        (14, 19),
        title,
        anchor="lm",
        font=ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 17),
        fill="#c2f4ea",
    )
    return np.array(im)


def pair(a, b, title1, title2, start, n):
    caps = [cv2.VideoCapture(str(root / (s + ".mp4"))) for s in [a, b]]
    for c in caps:
        c.set(1, start)
    try:
        for i in range(n):
            frames = [c.read()[1] for c in caps]
            assert all(f is not None for f in frames)
            yield np.hstack(
                [panel(img, title) for img, title in zip(frames, [title1, title2])]
            )
    finally:
        for c in caps:
            c.release()


def sample():
    yield from pair("bank", "sway", "7-2   정지 상체", "7-2   어깨 호흡 ×3", 250, 98)
    yield from pair("idleLoop", "idleA", "7-3   반복 경계", "7-3   연속 동작", 1130, 84)
    yield from pair(
        "idleLoop", "idleB", "7-3   두 번째 반복", "7-3   연속 · 다른 시드", 2300, 84
    )
    yield from pair(
        "strong", "soft", "7-5   강한 미소", "7-5   양순음 구간 감쇠", 592, 84
    )
    yield from pair(
        "freshE", "round3", "7-5   보통 · 기존", "7-5   보통 · 보정", 552, 84
    )
    yield from pair(
        "freshE", "round3", "7-5   봉투 · 기존", "7-5   봉투 · 보정", 1042, 84
    )
    yield from pair(
        "freshE", "combined3", "7-6   고정 동작", "7-6   자동 선택 · 합격", 40, 123
    )
    yield from pair(
        "freshE", "combined3", "7-6   고정 동작", "7-6   자동 선택 · 불안", 270, 122
    )
    yield from pair("wave", "heart", "Wan   인사 후보", "Wan   감사 후보", 0, 81)
    yield from pair("slowA", "slowB", "인사 재시험 · 307", "인사 재시험 · 310", 0, 81)
    yield from pair("listen", "cut", "Wan   경청 후보", "7-6   반응 취소", 0, 81)


def preview():
    import shutil

    from PIL import Image

    approved.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    stills = []
    for left, right, t, u, v in [
        ("slowA", "slowB", 31, "인사 · 얼굴 겹침", "인사 · 측면 후보"),
        ("freshE", "combined3", 591, "보통 · 기존", "보통 · 방출 보정"),
        ("freshE", "combined3", 86, "고정 동작", "축하 · 자동 선택"),
    ]:
        stills.append(next(pair(left, right, u, v, t, 1)))
    Image.fromarray(np.vstack(stills)).save(approved / "gv706.png")
    encode("review", sample(), None)
    shutil.copyfile(root / "review.mp4", approved / "gv706.mp4")
    for name in [
        "auto",
        "freshE",
        "cut",
        "idleA",
        "soft",
        "sway",
        "review",
        "round3",
        "wave",
        "heart",
        "listen",
        "variable",
        "slowA",
        "slowB",
    ]:
        shutil.copyfile(root / (name + ".mp4"), dest / ("gv706-" + name + ".mp4"))

    for name in ["combined1", "combined3"]:
        if (root / (name + ".mp4")).exists():
            shutil.copyfile(root / (name + ".mp4"), dest / ("gv706-" + name + ".mp4"))


if __name__ == "__main__":
    guard()
    {
        "wan": wan,
        "hands": hand_check,
        "preview": preview,
        "verify": verify,
        "body": body,
        "idle": idle,
        "score_idle": score_idle,
        "korean": korean,
        "mid": rounded,
        "rounded": rounded,
        "expression": expression,
        "dialogue": dialogue,
    }[sys.argv[1]]()
