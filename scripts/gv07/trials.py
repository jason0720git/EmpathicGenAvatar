"""Matched 07 pose, transition, articulation and local browser checks."""

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import series as s

root = s.root / "room"
root.mkdir(exist_ok=True)


def pose():
    import mediapipe as mp

    opt = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_facial_transformation_matrixes=True,
    )
    with mp.tasks.vision.FaceLandmarker.create_from_options(opt) as detector:

        def sample(f):
            r = detector.detect(
                mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB),
                )
            )
            m = r.facial_transformation_matrixes[0]
            return list(cv2.RQDecomp3x3(m[:3, :3])[0])

        print("original", sample(cv2.imread("artifacts/face06k/07.png")), flush=True)
        print(
            "resized",
            sample(cv2.resize(cv2.imread("artifacts/face06k/07.png"), (320, 400))),
            flush=True,
        )
        old = np.load(s.root / "combined3.npy", mmap_mode="r")
        print(
            "combined",
            np.median([sample(f[:, :, ::-1]) for f in old[::15]], axis=0),
            flush=True,
        )
        variants = [(i, 0) for i in [-12, -9, -6, -3, 0, 3, 6, 9, 12]]
        a = np.zeros((1170, 8))
        for i, (p, y) in enumerate(variants):
            a[i * 130 : (i + 1) * 130, :2] = [p, y]
        s.gpu("calib", ctrl=a, fresh=True)
        frames = np.load(s.root / "calib.npy", mmap_mode="r")
        cells = []
        report = {}
        for i, (p, y) in enumerate(variants):
            group = frames[i * 130 + 12 : (i + 1) * 130 - 10 : 5]
            report[str(p)] = np.median(
                [sample(f[:, :, ::-1]) for f in group], axis=0
            ).tolist()
            f = frames[i * 130 + 35, :, :, ::-1].copy()
            cv2.putText(f, str(p), (16, 38), 0, 1, (0, 180, 255), 2)
            cells.append(cv2.resize(f, (208, 260)))
        cv2.imwrite(
            str(root / "pose.jpg"),
            np.vstack([np.hstack(cells[i : i + 3]) for i in range(0, 9, 3)]),
        )
        print(report)
        (root / "pose.json").write_text(json.dumps(report))


def hands():
    import subprocess

    # Use the 07 pose sweep as a candidate source. Avoid labels on the image.
    x = np.load(s.root / "calib.npy", mmap_mode="r")
    cv2.imwrite(str(root / "level.png"), x[145, :, :, ::-1])
    src = Path("scripts/gv07/control.py").read_text()
    code = (
        src[: src.index("    prompts =")]
        + """
    prompts = {
       "roomNod":"With her head upright and chin level, she nods slightly once in acknowledgement and returns to center. Her shoulders rise gently. Her mouth stays closed.",
       "roomHand":"Her fingertips briefly rest on the center of her navy sweater near the bottom of the frame then her hand drops completely out of sight. Her head stays upright.",
       "roomOffer":"Her open hand briefly presents a small gesture palm up at chest height in the lower center of the frame and drops fully out of sight again. Her chin stays level."
    }
    seeds=[430,431,432]
"""
        + src[src.index("    for i, (name, action)") :]
    )
    code = code.replace('"07.png"', '"level.png"')
    (root / "wan.py").write_text(code)
    for f in ["level.png", "wan.py"]:
        subprocess.run(
            ["docker", "cp", str(root / f), "genava07flash:/study/" + f], check=True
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
            "wan.py",
            "wan",
        ],
        check=True,
    )


def bench():
    import base64
    import time
    import wave

    import studio

    e = studio.Engine()
    timeline = studio.Timeline()
    p = s.root / "fresh"
    with wave.open(str(p / "long.wav")) as f:
        raw = np.frombuffer(f.readframes(f.getnframes()), np.int16)
    beats = json.loads((p / "beats.json").read_bytes())
    x = np.loadtxt(s.root / "combined3.csv")
    frames = []
    times = []
    controls = np.zeros((1180, 2))
    for j in range(117, 1170, 234):
        controls[j : j + 117] = studio.lips(
            raw[j * 640 : (j + 117) * 640], beats[j // 117]["anchors"]
        )
    timeline.say("fixture", raw, controls)
    try:
        for i in range(0, 1180, 10):
            a, c, l = timeline.batch()
            if i < 1170:
                c[:, :8] = x[i : i + 10]
                c[:, 0] -= 10
            t = time.perf_counter()
            for (jpg, alt), _ in e.send(a, c, l):
                frames.append(
                    cv2.imdecode(np.frombuffer(base64.b64decode(jpg), np.uint8), 1)[
                        :, :, ::-1
                    ]
                )
            times.append(time.perf_counter() - t)
            if not i:
                print("first", times, flush=True)
    finally:
        e.close()
    s.encode("level07", frames[:1170], p / "both.wav")
    out = s.fresh_score("level07")
    # Alternate onset and return across the same nine speech boundaries.
    layered = frames[:1170]
    assert len(studio.lower_body()) == 42
    for index, boundary in enumerate(range(117, 1170, 117)):
        start = boundary - (41 if index % 2 else 0)
        for k in range(42):
            frame = frames[start + k][:, :, ::-1]
            jpg = base64.b64encode(cv2.imencode(".jpg", frame)[1])
            layered[start + k] = cv2.imdecode(
                np.frombuffer(base64.b64decode(studio.overlay(jpg, k)), np.uint8), 1
            )[:, :, ::-1]
    s.encode("layer07", layered, p / "both.wav")
    out["layer"] = s.fresh_score("layer07")
    out["batch"] = np.percentile(times, [50, 95, 100]).tolist()
    print(out)
    (root / "bench.json").write_text(json.dumps(out))


def review():
    import mediapipe as mp

    v = mp.tasks.vision
    opts = v.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(s.root / "hand.task")),
        num_hands=2,
    )
    face = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        )
    )
    out = {}
    rows = []
    with (
        v.HandLandmarker.create_from_options(opts) as h,
        v.FaceLandmarker.create_from_options(face) as f,
    ):
        for name in ["roomNod", "roomHand", "roomOffer"]:
            cap = cv2.VideoCapture(str(s.study.flash / (name + ".mp4")))
            flags = []
            cells = []
            frames = []
            noses = []
            for i in range(81):
                ok, frame = cap.read()
                assert ok
                if i in (0, 16, 32, 48, 64, 80):
                    cells.append(cv2.resize(frame, (144, 180)))
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frames.append(rgb)
                im = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                hand = h.detect(im).hand_landmarks
                lm = f.detect(im).face_landmarks
                assert len(lm) == 1
                xy = np.array([(u.x * 320, u.y * 400) for u in lm[0]], np.float32)
                noses.append(xy[1])
                hull = cv2.convexHull(xy)
                flags.append(
                    [
                        bool(hand),
                        any(
                            cv2.pointPolygonTest(hull, (u.x * 320, u.y * 400), False)
                            >= 0
                            for pts in hand
                            for u in pts
                        ),
                        any(u.x < 0.02 or u.x > 0.98 for pts in hand for u in pts),
                        np.linalg.norm(xy[13] - xy[14])
                        * 70
                        / np.linalg.norm(xy[33] - xy[263])
                        > 2,
                    ]
                )
            cap.release()
            rows.append(np.hstack(cells))
            s.encode(name, frames, None, 24)
            out[name] = {
                "flags": np.sum(flags, axis=0).tolist(),
                "end": int(np.sum(flags[-8:], axis=0)[0]),
                "noseReturn": float(np.linalg.norm(noses[-1] - noses[0])),
                "returnMAE": np.abs(frames[-1].astype(float) - frames[0]).mean(),
            }
    cv2.imwrite(str(root / "gestures.jpg"), np.vstack(rows))
    print(out)
    (root / "gestures.json").write_text(json.dumps(out))


def inventory():
    import re
    import struct
    from collections import Counter

    def names(prefix):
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
        for _ in range(n):
            assert blob[pos : pos + 4] == b"PK\x01\x02"
            a, b, c = struct.unpack_from("<HHH", blob, pos + 28)
            stem, _, ext = (
                blob[pos + 46 : pos + 46 + a]
                .replace(b"\\", b"/")
                .split(b"/")[-1]
                .rpartition(b".")
            )
            pos += 46 + a + b + c
            if ext.lower() in [b"png", b"obj", b"json", b"wav"]:
                yield stem.lower(), ext.lower()
        assert pos == size

    result = {}
    for split in ["T", "V"]:
        groups = {}
        for suffix in ["S", "L"]:
            for stem, ext in names(split + suffix):
                if suffix == "L" and ext == b"png":
                    continue
                groups.setdefault(ext, Counter())[stem] += 1
        png = groups[b"png"]
        result[split] = {}
        for ext, y in groups.items():
            example = next(iter(y))
            print(split, ext, re.sub(rb"[a-z0-9]", b"x", example))
            result[split][ext.decode()] = [
                sum(y.values()),
                len(y),
                len(y.keys() & png.keys()),
            ]
    print(result)
    (root / "inventory.json").write_text(json.dumps(result))


def web(root=root, repeats=4):
    import subprocess

    from imageio_ffmpeg import get_ffmpeg_exe
    from playwright.sync_api import sync_playwright

    fake = (root / "voice.wav").resolve()
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(s.root / "fresh/take0.wav"),
            "-af",
            "adelay=1500:all=1,apad=pad_dur=5",
            "-ar",
            "48000",
            str(fake),
        ],
        check=True,
    )
    import os

    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str((s.root / "room/pw").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                "--use-file-for-fake-audio-capture=" + str(fake) + "%noloop",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        page = browser.new_page(
            viewport={"width": 1120, "height": 790},
            record_video_dir=str(root / "browser"),
            record_video_size={"width": 1120, "height": 790},
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("""window.trace=[];const old=CanvasRenderingContext2D.prototype.drawImage;
CanvasRenderingContext2D.prototype.drawImage=function(...args){const r=old.apply(this,args);
queueMicrotask(()=>window.trace.push([performance.now(),+this.canvas.dataset.frame,document.querySelector('#state').textContent,document.querySelector('#sub').textContent,window.eval('sources.size')]))
return r}""")
        # Instrument scheduled synthetic output only in this isolated fake-device test.
        page.add_init_script("""window.audioLog=[];window.stops=[];
const origStart=AudioBufferSourceNode.prototype.start,origStop=AudioBufferSourceNode.prototype.stop;
AudioBufferSourceNode.prototype.start=function(at){
const a=this.buffer.getChannelData(0);let str='';
for(let b of new Uint8Array(Int16Array.from(a,x=>Math.round(x*32768)).buffer))str+=String.fromCharCode(b)
this.item={start:performance.now()+1000*(at-this.context.currentTime),data:btoa(str)};
window.audioLog.push(this.item);return origStart.call(this,at)};
AudioBufferSourceNode.prototype.stop=function(){if(this.item)this.item.end=performance.now();return origStop.call(this)};
document.addEventListener("click",e=>{if(e.target.id==="stop")stops.push(performance.now())},true)
""")
        page.goto("http://127.0.0.1:4187/")

        def shot(n):
            page.screenshot(path=str(root / (n + ".png")))

        def wait(cond, ms=130000):
            page.wait_for_function(cond, timeout=ms)

        def sub():
            return page.locator("#sub").text_content()

        def clock():
            return page.evaluate("performance.now()")

        def send(msg):
            page.fill("#text", msg)
            page.click("#send")
            t = clock()
            wait("document.querySelector('#sub').textContent.length>0")
            print("latency", clock() - t, sub(), flush=True)
            return clock() - t

        result = {}
        try:
            wait("Number(document.querySelector('canvas').dataset.frame)>25")
            shot("start")
            page.click("#orig")
            page.wait_for_timeout(2800)
            shot("before")
            page.click("#reset")
            page.wait_for_timeout(2700)
            shot("after")
            assert not page.locator('[data-g="hand"]').count()
            page.click('[data-g="ack"]')
            page.wait_for_timeout(2950)
            page.click('[data-g="greeting"]')
            page.wait_for_timeout(1150)
            shot("greeting")
            page.wait_for_timeout(1600)
            result["cold"] = send("오늘 면접에 합격했어요!")
            page.wait_for_timeout(640)
            shot("talk")
            start = clock()
            page.click("#stop")
            result["cut"] = page.evaluate(
                "[performance.now(),document.querySelector('#sub').textContent,sources.size]"
            )
            result["cut"][0] -= start
            page.wait_for_timeout(1200)
            assert not sub()
            result["warm"] = send("내일 발표가 너무 긴장돼요. 어떻게 하면 좋을까요?")
            page.wait_for_timeout(800)
            shot("answer")
            wait("!document.querySelector('#sub').textContent")
            page.wait_for_timeout(900)
            page.click("#mic")
            wait("document.querySelectorAll('#chat .me').length>=3", 18000)
            page.click("#mic")
            result["heard"] = page.locator("#chat .me").last.text_content()
            wait("document.querySelector('#sub').textContent.length>0")
            shot("voice")
            wait("!document.querySelector('#sub').textContent")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(500)
            shot("mobile")
            result["width"] = page.evaluate("document.documentElement.scrollWidth")
            page.set_viewport_size({"width": 1120, "height": 790})
            result["again"] = send("반가워요. 이름이 뭐예요?")
            page.wait_for_timeout(450)
            result["interrupt"] = send("잠깐만요, 짧게 대답해 주세요.")
            wait("!document.querySelector('#sub').textContent")
            page.wait_for_timeout(1800)
            for k in range(repeats):
                page.click(
                    '[data-g="greeting"]' if k % 2 == 0 else '[data-g="concern"]'
                )
                page.wait_for_timeout(3000)
                page.click('[data-g="recall"]')
                page.wait_for_timeout(2700)
            result["last"] = send("고마워요. 다음에 또 만나요.")
            wait("!document.querySelector('#sub').textContent")
            page.wait_for_timeout(1300)
        finally:
            shot("end")
            result["errors"] = errors[:5]
            result["chat"] = page.locator("#chat").inner_text()
            (root / "audio.json").write_text(
                json.dumps(page.evaluate("window.audioLog"))
            )
            result["stops"] = page.evaluate("window.stops")
            trace = page.evaluate("window.trace")
            if len(trace) > 3:
                ts = np.array([r[0] for r in trace])
                result["delta"] = np.percentile(np.diff(ts), [50, 95, 99, 100]).tolist()
                result["frames"] = len(trace)
                result["duration"] = (ts[-1] - ts[0]) / 1000
            (root / "trace.json").write_text(json.dumps(trace))
            (root / "web.json").write_text(json.dumps(result))
            print(result, flush=True)
            path = page.video.path()
            page.context.close()
            browser.close()
            (root / "capture.txt").write_text(str(path))


if __name__ == "__main__":
    s.guard()
    {
        "hands": hands,
        "pose": pose,
        "bench": bench,
        "review": review,
        "inventory": inventory,
        "web": web,
    }[sys.argv[1]]()
