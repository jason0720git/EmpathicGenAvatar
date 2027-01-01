"""07 speech fixtures and browser clock comparisons. Run from repository root."""

import base64
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import review_paths as prior
import series
import soundfile as sf
import studio
from scipy.signal import resample_poly

out = Path("artifacts/gv07/r81")
source = Path("../SERA-Unity/Tools/NalaLipSyncLab/MarinMini")


def read(p):
    return json.loads(p.read_bytes())


def write(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False), "utf8")


def prepare():
    meta = read(source / "recordings.json")
    assert (meta["model"], meta["voice"]) == ("gpt-realtime-2.1-mini", "marin")
    items = meta["recordings"]
    for key, row in items.items():
        assert (
            hashlib.sha256((source / (key + ".wav")).read_bytes()).hexdigest()
            == row["sha256"]
        )
    write(out / "lines.json", [v["transcript"] for v in items.values()])
    if not all((out / f"raw-h{i}.wav").exists() for i in range(len(items))):
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                """
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('Microsoft Heami Desktop')
$i=0
foreach($line in (Get-Content lines.json -Raw -Encoding utf8|ConvertFrom-Json)){
 $s.SetOutputToWaveFile((Join-Path (Get-Location) "raw-h$i.wav"))
 $s.Speak($line)
 $s.SetOutputToNull()
 $i++
}
$s.Dispose()
""",
            ],
            cwd=out,
            check=True,
        )
    for i, (key, row) in enumerate(items.items()):
        for label, path in [
            ("m", source / (key + ".wav")),
            ("h", out / f"raw-h{i}.wav"),
        ]:
            align(path, row["transcript"], f"{label}{i}")


def align(path, text, key):
    meta = out / (key + ".json")
    if meta.exists():
        old = read(meta)
        if (
            old["sha"] != hashlib.sha256(path.read_bytes()).hexdigest()
            or old["text"] != text
        ):
            raise ValueError(f"Changed source {key}, start a fresh study directory")
        data(key)
        return
    x, sr = sf.read(path)
    if x.ndim == 2:
        x = x.mean(1)
    x = (resample_poly(x, 16000, sr).clip(-0.999, 0.999) * 32767).astype(np.int16)
    x = np.pad(x, (1280, 1280 + (-len(x)) % 640))
    import dialog

    z = studio.logits(x)
    chars = re.sub("[^가-힣]", "", text)
    ids = studio.proc.tokenizer(chars).input_ids
    assert len(chars) == len(ids) and len(z) > 2 * len(ids)
    a = [
        [ch, float(t), float(q)]
        for ch, (t, q) in zip(chars, dialog.align(z, ids, studio.model), strict=True)
    ]
    write(
        out / (key + ".json"),
        {
            "text": text,
            "anchors": a,
            "frames": len(x) // 640,
            "sha": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
    )
    sf.write(out / (key + ".wav"), x, 16000)
    print(key, len(x) // 640, len(a), flush=True)


def data(key):
    a = read(out / (key + ".json"))
    x, sr = sf.read(out / (key + ".wav"), dtype="int16")
    assert sr == 16000 and len(x) == a["frames"] * 640
    return x, a["anchors"]


class FullFallback(studio.Engine):
    """Keep the production engine untouched in its own container directory."""

    def __init__(self, seed):
        container = "empathic-avatar-avatar-worker-trt10-1"
        folder = "/tmp/gv801-full"
        source = Path("scripts/gv07/engine.py").read_text("utf8")
        parity = " and (idx + i) % 2 == 0"
        assert source.count(parity) == 1 and source.count("(42)") == 2
        script = out / "engine.py"
        script.write_text(
            source.replace(parity, "").replace("(42)", f"({seed})"), "utf8"
        )
        subprocess.run(["docker", "exec", container, "mkdir", "-p", folder], check=True)
        for path in (
            Path("scripts/face06e/live.py"),
            Path("scripts/face06j/korean.py"),
            script,
            prior.images["07"],
        ):
            subprocess.run(
                [
                    "docker",
                    "cp",
                    str(path),
                    container
                    + ":"
                    + folder
                    + "/"
                    + ("07.png" if path == prior.images["07"] else path.name),
                ],
                check=True,
            )
        self.p = subprocess.Popen(
            [
                "docker",
                "exec",
                "-i",
                "-e",
                "PYTHONPATH=/worker:/opt/ditto",
                container,
                "python",
                "-u",
                folder + "/engine.py",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self.read(b"READY")
        self.tail = []


def interrupt():
    keys = ["m2", "m4", "m6"]
    for key in keys:
        render(key, "full", 42 if key == "m2" else 91)
    assess()
    browser(keys, "cut")


def render(key, mode, seed):
    name = key + "-" + mode
    if (out / (name + ".time")).exists():
        return
    x, anchors = data(key)
    controls = studio.lips(x, anchors)
    if mode == "fix":
        # Offline symmetric filter. Protect one pre-onset contact per bilabial.
        original = controls[:, 0].copy()
        controls[:, 0] = np.convolve(original, [0.25, 0.5, 0.25], mode="same")
        for ch, sec, confidence in anchors:
            k = round(sec * 25)
            if (
                confidence >= 0.001
                and (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
                and 2 <= k < len(original)
            ):
                i = k - 2 + np.argmin(original[k - 2 : k])
                controls[i, 0] = original[i]
    timeline = studio.Timeline()
    timeline.gesture("ack")
    n = 100 + len(x) // 640
    sound = out / (name + ".wav")
    sf.write(sound, np.pad(x, (40 * 640, 60 * 640)), 16000)
    t = time.monotonic()
    engine = (
        FullFallback(seed)
        if mode == "full"
        else prior.Replay(
            prior.images["07"],
            320 if mode == "base" else 480,
            seed,
            0.35 if mode in ("ema", "fix") else 0,
            0.25,
        )
    )
    start = time.monotonic()
    frames = []
    batches = []
    try:
        for j in range((n + 9) // 10 + 1):
            if j == 4:
                timeline.say("fixture", x, controls)
            pairs = engine.send(*timeline.batch())
            batch = []
            for (jpg, alt), (_, i, pcm, msg, g) in pairs:
                frames.append(jpg)
                batch.append([i, jpg, base64.b64encode(pcm).decode(), msg, g, alt, 0])
            if batch:
                batches.append(batch)
        elapsed = time.monotonic() - start
    finally:
        engine.close()
    assert len(frames) >= n
    if key in ("m0", "m2", "m4", "m5", "m6") or key.startswith("b"):
        write(out / (name + ".pack"), batches)
    series.encode(
        "r81/" + name,
        (
            cv2.imdecode(np.frombuffer(base64.b64decode(jpg), np.uint8), 1)[:, :, ::-1]
            for jpg in frames[:n]
        ),
        sound,
    )
    write(
        out / (name + ".time"),
        {
            "load": start - t,
            "elapsed": elapsed,
            "frames": n,
            "fps": len(frames) / elapsed,
        },
    )
    print(name, n, round(len(frames) / elapsed, 1), flush=True)


def batch():
    prepare()
    for i in range(7):
        for label, mode in [("m", "base"), ("m", "mid"), ("m", "ema"), ("h", "ema")]:
            render(label + str(i), mode, 42 if i < 4 else 91)


def fix():
    for i in range(7):
        render(f"m{i}", "fix", 42 if i < 4 else 91)
    assess()


def assess():
    import mediapipe as mp

    v = mp.tasks.vision
    opt = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_facial_transformation_matrixes=True,
    )
    hand = v.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path="artifacts/gv07/hand.task"),
        num_hands=2,
    )
    with (
        v.FaceLandmarker.create_from_options(opt) as detector,
        v.HandLandmarker.create_from_options(hand) as hands,
    ):
        for marker in sorted(out.glob("*.time")):
            name = marker.stem
            result = out / (name + ".score")
            if result.exists():
                continue
            key = name.split("-")[0]
            x, a = data(key)
            centers = [
                40 + round(t * 25)
                for c, t, q in a
                if (ord(c) - 44032) // 588 in (6, 7, 8, 17) and q >= 0.001
            ]
            cap = cv2.VideoCapture(str(marker.with_suffix(".mp4")))
            n = read(marker)["frames"]
            assert int(cap.get(7)) == n and cap.get(5) == 25
            arr = []
            hcount = 0
            for i in range(n):
                ok, f = cap.read()
                assert ok
                rgb = cv2.cvtColor(
                    cv2.resize(f, (320, 400), interpolation=cv2.INTER_AREA),
                    cv2.COLOR_BGR2RGB,
                )
                im = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                if i % 5 == 0:
                    hcount += int(bool(hands.detect(im).hand_landmarks))
                det = detector.detect(im)
                assert len(det.face_landmarks) == 1, (name, i)
                pt = np.array([[p.x * 320, p.y * 400] for p in det.face_landmarks[0]])
                scale = 70 / np.linalg.norm(pt[33] - pt[263])
                m = det.facial_transformation_matrixes[0]
                arr.append(
                    [
                        *pt[1],
                        scale * np.linalg.norm(pt[13] - pt[14]),
                        scale,
                        np.degrees(np.arctan2(m[2, 1], m[2, 2])),
                        scale * np.linalg.norm(pt[159] - pt[145]),
                    ]
                )
            cap.release()
            a = np.array(arr)
            np.save(out / (name + ".npy"), a)
            lip = a[:, 2]
            hit = lambda k, lip=lip: (
                min(lip[k - 3 : k]) < 1.5 and max(lip[k : k + 4]) > 2
            )
            shifts = [
                sum(int(hit(k + delta)) for k in centers) for delta in range(-3, 4)
            ]
            end = n - 60
            rms = x.reshape(-1, 640).std(axis=1)
            mask = rms > 850
            for k in centers:
                mask &= abs(np.arange(len(rms)) + 40 - k) >= 5
            accel = np.linalg.norm(np.diff(a[:, :2], n=2, axis=0), axis=1) * a[1:-1, 3]
            span = np.ptp(np.percentile(a[40:end, 0], [5, 95])) * np.median(a[:, 3])
            p95 = lambda z: round(float(np.percentile(z, 95)), 3)
            stats = {
                "name": name,
                "frames": n,
                "n": len(centers),
                "hits": shifts[3],
                "shifts": shifts,
                "miss": [k for k in centers if not hit(k)],
                "off": int((lip[40:end][mask] < 1.5).sum()),
                "voiced": int(mask.sum()),
                "pitch": round(float(np.median(a[:, 4])), 2),
                "jump": p95(abs(np.diff(lip))),
                "edge": p95(np.r_[accel[34:46], accel[end - 6 : end + 6]]),
                "motion": p95(accel),
                "span": round(float(span), 2),
                "hands": hcount,
                "idle": p95(lip[end + 10 :]),
                "fps": read(marker)["fps"],
            }
            print(name, stats, flush=True)
            write(result, stats)


def web_html(mode):
    import room

    width = 320 if mode in ("base", "full") else 480
    html = room.HTML.replace(
        'width="320" height="400"', f'width="{width}" height="{width * 5 // 4}"'
    )
    html = html.replace(
        "ws.onmessage=e=>{",
        """window.draws=[];window.scheduled={};window.gaps=[];window.lastFrame=-1;
 ws.onmessage=e=>{""",
    )
    html = html.replace(
        "node.start(audio.currentTime+Math.max(0,start-clock()))",
        """const plan=audio.currentTime+Math.max(0,start-clock());node.start(plan);
 d.frames.forEach(([i],k)=>scheduled[i]=plan+.04*k)""",
    )
    if mode in ("clock", "split"):
        html = html.replace(
            "const clock=()=>performance.now()/1000",
            """const clock=()=>audio?audio.currentTime:0
 const presented=()=>{const x=audio.getOutputTimestamp();return x.performanceTime>0?x.contextTime+(performance.now()-x.performanceTime)/1000:audio.currentTime}""",
        )
        html = html.replace("frames[0].t<=clock()", "frames[0].t<=presented()")
        html = html.replace(
            "const plan=audio.currentTime+Math.max(0,start-clock())",
            "const plan=Math.max(audio.currentTime,start)",
        )
    html = html.replace(
        "$('face').dataset.frame=f.i",
        """$('face').dataset.frame=f.i
 const ts=audio.getOutputTimestamp(),now=performance.now();
 const error=scheduled[f.i]!==undefined&&ts.performanceTime>0 ? 1000*(ts.contextTime-scheduled[f.i])+now-ts.performanceTime:null;
 draws.push([f.i,now,error,!!f.msg]);lastFrame=f.i""",
    )
    return html


def bella():
    folder = out / "bella"
    for i in range(2):
        wav = folder / f"Bella{i}.wav"
        text = wav.with_suffix(".txt").read_text("utf-8-sig").strip()
        assert re.search("[가-힣]", text)
        key = f"b{i}"
        meta = out / (key + ".json")
        if meta.exists():
            previous = read(meta)
            if (
                previous["sha"] != hashlib.sha256(wav.read_bytes()).hexdigest()
                or previous["text"] != text
            ):
                raise ValueError(
                    "Bella input changed. Preserve the previous trial separately."
                )
        align(wav, text, key)
        for mode in ("base", "mid", "ema"):
            render(key, mode, 42 if i == 0 else 91)
    assess()
    browser(["b0", "b1", "b1", "b0", "b1"], "bella")


def browser(cases=None, prefix=""):

    import asyncio
    import threading

    import uvicorn
    from playwright.sync_api import sync_playwright
    from starlette.applications import Starlette
    from starlette.responses import HTMLResponse
    from starlette.routing import Route, WebSocketRoute

    feed = {}

    async def page(request):
        return HTMLResponse(feed["html"])

    async def stream(ws):
        await ws.accept()
        try:
            await ws.receive_json()
            await ws.send_json({"reset": 0})
            start = time.monotonic()

            async def commands():
                while True:
                    req = await ws.receive_json()
                    if "stop" in req:
                        await ws.send_json({"reset": 1})

            task = asyncio.create_task(commands())
            try:
                for t, packet in feed["packets"]:
                    await asyncio.sleep(max(0, start + t - time.monotonic()))
                    await ws.send_text(packet)
                await task
            finally:
                task.cancel()
        except (studio.WebSocketDisconnect, RuntimeError):
            pass

    app = Starlette(routes=[Route("/", page), WebSocketRoute("/live", stream)])
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=4198, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    modes = (
        ["base", "full"]
        if prefix == "cut"
        else ["base", "mid", "ema", "clock", "split"]
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for case, key in enumerate(cases or ["m0", "m4", "m4", "m0", "m2"]):
            cut = prefix == "cut" or case == 4
            for mode in modes if case % 2 == 0 else reversed(modes):
                dest = out / f"{prefix}{case}-{mode}.web"
                if dest.exists():
                    continue
                src = mode if mode in ("base", "mid", "full") else "ema"
                batches = read(out / f"{key}-{src}.pack")
                n = read(out / f"{key}-{src}.time")["frames"]
                packets = []
                for j, b in enumerate(batches):
                    step = 2 if mode == "split" else 10
                    for k in range(0, len(b), step):
                        frames = [f for f in b[k : k + step] if f[0] < n]
                        if frames:
                            packets.append(
                                (
                                    j * 0.4 + k * 0.04,
                                    json.dumps({"frames": frames, "epoch": 0}),
                                )
                            )
                feed.update(html=web_html(mode), packets=packets)
                page = browser.new_page(
                    viewport={"width": 390, "height": 844},
                    is_mobile=True,
                    has_touch=True,
                )
                errors = []
                page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)))
                page.goto("http://127.0.0.1:4198/")
                page.wait_for_function("ws.readyState===1")
                page.fill("#text", "준비")
                page.locator("#send").tap()
                page.wait_for_function("window.lastFrame>57")
                stopped = None
                if cut:
                    page.locator("#stop").tap()
                    page.wait_for_timeout(300)
                    stopped = page.evaluate(
                        "[lastFrame,sources.size,document.querySelector('#sub').textContent]"
                    )
                page.wait_for_function(f"window.lastFrame>={n - 1}", timeout=45000)
                trace = page.evaluate("window.draws")
                page.close()
                gaps = np.diff([f[1] for f in trace])
                skew = [f[2] for f in trace if f[3] and f[2] is not None]
                assert (
                    skew
                    and not errors
                    and not (
                        cut
                        and (
                            stopped[1]
                            or stopped[2]
                            or any(f[3] for f in trace if f[0] > stopped[0])
                        )
                    )
                )
                stats = {
                    "mode": mode,
                    "case": case,
                    "key": key,
                    "n": n,
                    "miss": n - len(trace),
                    "p95": float(np.percentile(gaps, 95)),
                    "peak": max(gaps),
                    "av": float(np.percentile(abs(np.array(skew)), 95)),
                    "median": float(np.median(skew)),
                    "measured": len(skew),
                    "cut": stopped,
                }
                print(stats, flush=True)
                write(dest, stats)
                write(dest.with_suffix(".trace"), trace)
        browser.close()
    server.should_exit = True
    thread.join(15)


def summary():
    """Use matched scheduled frame IDs, excluding silent packets and dropped draws."""
    for mode in ["m-base", "m-mid", "m-ema", "h-ema", "m-fix"]:
        rows = [read(out / f"{mode[0]}{i}{mode[1:]}.score") for i in range(7)]
        for group in (rows[:4], rows[4:], rows):
            print(
                mode,
                len(group),
                {
                    k: sum(r[k] for r in group)
                    for k in ("frames", "hits", "n", "off", "voiced", "hands")
                },
                {
                    k: round(float(np.mean([r[k] for r in group])), 3)
                    for k in ("pitch", "edge", "motion", "span", "jump", "idle", "fps")
                },
            )
    modes = ["base", "mid", "ema", "clock", "split"]
    common = {}
    for mode in modes:
        rows = [read(out / f"{i}-{mode}.web") for i in range(4)]
        cut = read(out / f"4-{mode}.web")
        common[mode] = {
            (i, k): err
            for i in range(4)
            for k, _, err, speech in read(out / f"{i}-{mode}.trace")
            if speech and err is not None
        }
        print(
            mode,
            sum(r["miss"] for r in rows),
            sum(r["n"] for r in rows),
            max(r["peak"] for r in rows),
            cut["cut"],
        )
    keys = set.intersection(*(set(d) for d in common.values()))
    for mode, d in common.items():
        e = np.array([d[k] for k in keys])
        print(mode, len(keys), np.median(e), np.percentile(abs(e), 95))


if __name__ == "__main__":
    series.guard()
    out.mkdir(exist_ok=True, parents=True)
    {
        "interrupt": interrupt,
        "summary": summary,
        "fix": fix,
        "bella": bella,
        "batch": batch,
        "assess": assess,
        "browser": browser,
    }[sys.argv[1]]()
