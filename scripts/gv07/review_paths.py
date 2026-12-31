"""Isolated, matched replay of the web renderer. Run from repository root."""

import base64
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import series
import soundfile as sf
import studio
from scipy.signal import resample_poly

root = Path("artifacts/gv07")
out = root / "review"
assets = Path("apps/api/app/assets")
images = {
    "07": Path("artifacts/face06k/07.png"),
    "old": assets / "default-korean-idol-woman-avatar.png",
    "k04": assets / "call-K04.png",
}
conditions = {
    "base": (320, 10),
    "large": (640, 10),
    "neutral": (320, 0),
    "plain": (320, 0),
    "retry": (640, 4),
}


class Replay(studio.Engine):
    def __init__(self, image, width, seed, gain, alpha=1):
        container = "empathic-avatar-avatar-worker-trt10-1"
        d = "/tmp/gv710review"

        def run(*args):
            subprocess.run(["docker", *args], check=True)

        run("exec", container, "mkdir", "-p", d)
        source = Path("scripts/gv07/engine.py").read_text("utf8")
        assert source.count("(320, 400)") == 1 and source.count("(42)") == 2
        if gain:
            anchor = '                alt = ctrl.pop("closed", None)'
            assert anchor in source and 'use_d_keys=("exp",)' in source
            source = source.replace(
                'use_d_keys=("exp",)', 'use_d_keys=("exp","pitch","yaw","roll","t")'
            )
            source = source.replace(
                anchor,
                f"""                if not hasattr(self, 'origin_pose'):
                    self.origin_pose = {{k:d[k].copy() for k in ('pitch','yaw','roll','t')}}
                    self.pose_state = {{k:np.zeros_like(v) for k,v in self.origin_pose.items()}}
                d = dict(d)
                for k, start in self.origin_pose.items():
                    self.pose_state[k] = {alpha} * (d[k]-start) + (1-{alpha}) * self.pose_state[k]
                    d[k] = source[k] + {gain} * self.pose_state[k]
"""
                + anchor,
            )
        (out / "engine.py").write_text(
            source.replace("(320, 400)", str((width, width * 5 // 4))).replace(
                "(42)", f"({seed})"
            ),
            "utf8",
        )
        for path in [
            Path("scripts/face06e/live.py"),
            Path("scripts/face06j/korean.py"),
            out / "engine.py",
            image,
        ]:
            run(
                "cp",
                str(path),
                container + ":" + d + "/" + ("07.png" if path == image else path.name),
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
                d + "/engine.py",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self.read(b"READY")
        self.tail = []


def fixture(index):
    a, sr = sf.read(root / f"fresh/take{index}.wav")
    x = (np.clip(resample_poly(a, 16000, sr), -0.999, 0.999) * 32767).astype(np.int16)
    anchors = json.loads((root / "fresh/beats.json").read_bytes())[index]["anchors"]
    return np.pad(x, (0, (-len(x)) % 640)), anchors


def render(recovery=False):
    schedule = [(1, 42), (3, 91)]
    modes = conditions
    if recovery:
        schedule.append((5, 123))
        modes = {"large": (640, 10), "mild": (640, 10), "full": (640, 10)}
    if "smooth" in sys.argv:
        schedule.append((7, 331))
        modes = {"large": (640, 10), "ema35": (640, 10), "ema55": (640, 10)}
    for index, seed in schedule:
        audio, anchors = fixture(index)
        sound = out / f"{index}.wav"
        sf.write(sound, np.pad(audio, (25600, 160 * 640 - len(audio))), 16000)
        for mode, (width, lift) in modes.items():
            for name, image in images.items():
                if recovery and name == "k04":
                    continue
                key = f"{name}-{index}-{mode}"
                if (out / (key + ".time")).exists():
                    continue
                timeline = studio.Timeline()
                timeline.target = timeline.lift = lift
                timeline.gesture("ack")
                frames = []
                t = time.monotonic()
                engine = Replay(
                    image,
                    width,
                    seed,
                    {"mild": 0.35, "full": 0.7, "ema35": 0.35, "ema55": 0.55}.get(
                        mode, 0
                    ),
                    0.25 if mode.startswith("ema") else 1,
                )
                start = time.monotonic()
                try:
                    for i in range(21):
                        if i == 4:
                            timeline.say("fixture", audio, studio.lips(audio, anchors))
                        pcm, rows, labs = timeline.batch()
                        if mode == "plain":
                            rows[:, :8] = 0
                            rows[:, 10] = 0
                            rows[:, 8:10] = [int(4 <= i < 15), 0]
                        for (jpg, _), _lab in engine.send(pcm, rows, labs):
                            frames.append(
                                cv2.imdecode(
                                    np.frombuffer(base64.b64decode(jpg), np.uint8), 1
                                )[:, :, ::-1]
                            )
                    stop = time.monotonic()
                finally:
                    engine.close()
                assert len(frames) >= 200
                series.encode("review/" + key, frames[:200], sound)
                timing = [start - t, stop - start, len(frames) / (stop - start)]
                (out / (key + ".time")).write_text(json.dumps(timing))
                print(key, timing, flush=True)


def measure():
    import mediapipe as mp

    v = mp.tasks.vision
    opt = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_facial_transformation_matrixes=True,
    )
    with v.FaceLandmarker.create_from_options(opt) as detector:
        for marker in sorted(out.glob("*.time")):
            key = marker.stem
            target = out / (key + ".json")
            square = key.split("-")[-1] in {"pro", "lite", "fast", "partial"}
            if target.exists() and not square:
                continue
            audio, anchors = fixture(int(key.split("-")[1]))
            centers = [
                40 + round(t * 25)
                for ch, t, q in anchors
                if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
            ]
            cap = cv2.VideoCapture(str(marker.with_suffix(".mp4")))
            trace = []
            samples = []
            for i in range(200):
                ok, img = cap.read()
                assert ok
                if square:
                    assert img.shape[0] == img.shape[1]
                    f = cv2.copyMakeBorder(
                        cv2.resize(img, (320, 320), interpolation=cv2.INTER_AREA),
                        40,
                        40,
                        0,
                        0,
                        cv2.BORDER_CONSTANT,
                    )
                else:
                    f = cv2.resize(img, (320, 400), interpolation=cv2.INTER_AREA)
                if i in [0, 21, 39, 49, 63, 86, 110, 143, 161, 199]:
                    samples.append(cv2.resize(f, (100, 125)))
                result = detector.detect(
                    mp.Image(
                        image_format=mp.ImageFormat.SRGB,
                        data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB),
                    )
                )
                if not result.face_landmarks:
                    trace.append([np.nan] * 7)
                    continue
                xy = np.array(
                    [[p.x * 320, p.y * 400] for p in result.face_landmarks[0]]
                )
                scale = 70 / np.linalg.norm(xy[33] - xy[263])
                m = result.facial_transformation_matrixes[0]
                pitch = np.rad2deg(np.arctan2(m[2, 1], m[2, 2]))
                x, y = xy[1].astype(int)
                patch = f[max(0, y - 48) : y + 40, max(0, x - 50) : x + 50]
                trace.append(
                    [
                        *xy[1],
                        scale * np.linalg.norm(xy[13] - xy[14]),
                        pitch,
                        cv2.Laplacian(
                            cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY), cv2.CV_64F
                        ).var(),
                        scale,
                        scale * np.linalg.norm(xy[159] - xy[145]),
                    ]
                )
            cap.release()
            cv2.imwrite(str(out / (key + ".jpg")), np.hstack(samples))
            a = np.array(trace)
            np.savetxt(out / (key + ".txt"), a)
            lip = a[:, 2]
            hits = sum(
                int(min(lip[k - 3 : k]) < 1.5 and max(lip[k : k + 4]) > 2)
                for k in centers
            )
            mask = (np.std(audio.reshape(-1, 640), axis=1) > 850) & (
                np.min(
                    abs(np.arange(len(audio) // 640)[:, None] + 40 - centers), axis=1
                )
                >= 5
            )
            acc = np.linalg.norm(np.diff(a[:, :2], n=2, axis=0), axis=1) * a[1:-1, 5]
            edge = 40 + len(audio) // 640
            p = lambda x: round(float(np.nanpercentile(x, 95)), 3)
            row = {
                "n": len(centers),
                "hits": hits,
                "missing": int(np.isnan(lip).sum()),
                "off": int((lip[40:edge][mask] < 1.5).sum()),
                "total": int(mask.sum()),
                "pitch": round(float(np.nanmedian(a[:, 3])), 2),
                "sharp": round(float(np.nanmedian(a[:, 4])), 1),
                "jump": p(abs(np.diff(lip))),
                "acc": p(acc),
                "boundary": p(np.r_[acc[34:46], acc[edge - 6 : edge + 6]]),
                "idle": p(lip[edge + 10 :]),
                "eyes": p(a[:, 6]),
                "fps": round(json.loads(marker.read_text())[2], 1),
            }
            target.write_text(json.dumps(row))
            print(key, row, flush=True)


ARCHIVE = """
import random, sys, time, json
from pathlib import Path
import torch, numpy as np, cv2
from app.main import WorkerConfig, DittoLiveRuntime, DITTO_PREROLL_FRAMES, RenderIn

class Sink:
    def __init__(self):
        self.i = -DITTO_PREROLL_FRAMES
    def __call__(self, frame_rgb, fmt='rgb'):
        if 0 <= self.i < 200:
            img = cv2.resize(frame_rgb, (640,800), interpolation=cv2.INTER_AREA)
            assert cv2.imwrite(f'{self.i:03}.jpg',img[:,:,::-1],[cv2.IMWRITE_JPEG_QUALITY,94])
        self.i += 1
    def close(self):
        pass

config=WorkerConfig.from_env()
runtime=DittoLiveRuntime(config)
print('CONFIG',config.config_path,config.sampling_timesteps,flush=True)
for name in ['old','07','k04']:
    runtime._register_avatar(name,Path(name+'.png').resolve())
    for i,seed in [(1,42),(3,91)]:
        random.seed(seed)
        torch.manual_seed(seed)
        np.random.seed(seed)
        sink=Sink()
        t=time.monotonic()
        runtime._run_blocking(RenderIn(avatar_id=name,turn_id='probe'),Path(str(i)+'.wav'),sink)
        duration=time.monotonic()-t
        print('DONE',name,i,sink.i,duration,flush=True)
        assert sink.i>=200
        folder=Path(f'{name}-{i}')
        folder.mkdir(exist_ok=True)
        for j in range(200):
            f=Path(f'{j:03}.jpg')
            f.replace(folder/f)
        (folder/'time').write_text(json.dumps([0,duration,200/duration]))
"""


def archives(extra=False):
    container = "empathic-avatar-avatar-worker-trt10-1"
    indices = (5,) if extra else (1, 3)
    for rev in ("0deea69",) if extra else ("0deea69", "a696d2f"):
        d = "/tmp/gv710review/" + rev

        def docker(*args):
            subprocess.run(["docker", *args], check=True)

        docker("exec", container, "mkdir", "-p", d)
        tree = out / rev / "app"
        tree.mkdir(parents=True, exist_ok=True)
        files = (
            subprocess.check_output(
                ["git", "ls-tree", "-r", "--name-only", rev, "workers/avatar/app"]
            )
            .decode()
            .splitlines()
        )
        for file in files:
            if file.endswith(".py"):
                (tree / Path(file).name).write_bytes(
                    subprocess.check_output(["git", "show", rev + ":" + file])
                )
        script = ARCHIVE.replace("[(1,42),(3,91)]", "[(5,123)]") if extra else ARCHIVE
        (tree.parent / "run.py").write_text(script, "utf8")
        docker("cp", str(tree.parent) + "/.", container + ":" + d)
        for name, path in images.items():
            docker("cp", str(path), container + ":" + d + "/" + name + ".png")
        for i in indices:
            docker("cp", str(out / f"{i}.wav"), container + ":" + d + "/")
        docker(
            "exec",
            "-w",
            d,
            "-e",
            "PYTHONPATH=" + d + ":/opt/ditto",
            container,
            "python",
            "-u",
            "run.py",
        )
        for name in images:
            for i in indices:
                key = f"{name}-{i}-{rev}"
                folder = out / key
                folder.mkdir(exist_ok=True)
                docker("cp", container + ":" + d + f"/{name}-{i}/.", str(folder))
                series.encode(
                    "review/" + key,
                    (
                        cv2.imread(str(folder / f"{j:03}.jpg"))[:, :, ::-1]
                        for j in range(200)
                    ),
                    out / f"{i}.wav",
                )
                (out / (key + ".time")).write_bytes((folder / "time").read_bytes())


def flash_trials():
    for i, seed in [(1, 42), (3, 91)]:
        wav = f"review{i}.wav"
        subprocess.run(
            ["docker", "cp", str(out / f"{i}.wav"), "genava07flash:/study/" + wav],
            check=True,
        )
        for mode in (
            ("partial",)
            if "partial" in sys.argv
            else ("lite", "pro")
            if "standard" in sys.argv
            else ("lite", "pro", "fast")
        ):
            key = f"07-{i}-{mode}"
            if (out / (key + ".time")).exists():
                continue
            start = time.monotonic()
            subprocess.run(
                [
                    "docker",
                    "exec",
                    "-e",
                    "HF_HUB_OFFLINE=1",
                    "-e",
                    f"FLASHHEAD_LOSSY_ACCEL={int(mode in ('fast', 'partial'))}",
                    "genava07flash",
                    "python",
                    "-u",
                    *(
                        [
                            "-c",
                            "import runpy; import flash_head.src.pipeline.flash_head_pipeline as p; p.USE_FP8_GEMM=False; runpy.run_path('generate_video.py',run_name='__main__')",
                        ]
                        if mode == "partial"
                        else ["generate_video.py"]
                    ),
                    "--ckpt_dir",
                    "models/SoulX-FlashHead-1_3B",
                    "--wav2vec_dir",
                    "models/wav2vec2-base-960h",
                    "--model_type",
                    "lite" if mode == "lite" else "pro",
                    "--cond_image",
                    "07.png",
                    "--audio_path",
                    wav,
                    "--audio_encode_mode",
                    "stream",
                    "--base_seed",
                    str(seed),
                    "--save_file",
                    "/study/" + key + ".mp4",
                ],
                check=True,
            )
            duration = time.monotonic() - start
            path = out / (key + ".mp4")
            import shutil

            shutil.copyfile(Path("artifacts/flash") / path.name, path)
            cap = cv2.VideoCapture(str(path))
            size = cap.get(7)
            assert cap.get(5) == 25
            cap.release()
            print(key, size, duration, flush=True)
            if size >= 200:
                (out / (key + ".time")).write_text(
                    json.dumps([0, duration, size / duration])
                )


def web_compare():
    import importlib.util
    import threading

    import room
    import uvicorn
    from playwright.sync_api import sync_playwright

    # Isolate the web path, without warming the production language or ASR model.
    original = room.HTML

    code = Path(studio.__file__).read_text("utf8")
    code = (
        code[: code.index("        def prime():")]
        + "        warm = []\n"
        + code[code.index("        engine = await asyncio.to_thread(Engine)") :]
    )
    patch = out / "web_harness.py"
    patch.write_text(code, "utf8")
    spec = importlib.util.spec_from_file_location("web_harness", patch)
    sandbox = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sandbox)
    sandbox.PORT = 4198
    sandbox.reply = lambda *args: "많이 부담되죠. 마음을 편하게 먹어요."
    audio, anchors = fixture(3)
    sandbox.speak = lambda *args: (audio, studio.lips(audio, anchors))
    server = uvicorn.Server(
        uvicorn.Config(sandbox.app, host="127.0.0.1", port=sandbox.PORT)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        variants = [
            ("base", 320, 0),
            ("large", 640, 0),
            ("mild", 640, 0.35),
        ]
        retest = "retest" in sys.argv
        if retest:
            cases = variants[:2] + [
                ("middle", 480, 0),
                ("decode", 640, 0),
                ("ema", 640, 0.35),
            ]
            variants = [
                (k + str(i), w, g)
                for i, seq in enumerate([cases, cases[::-1]])
                for k, w, g in seq
            ]
        for mode, width, gain in variants:
            for _ in range(150):
                if server.started and not sandbox.lock.locked():
                    break
                time.sleep(0.2)
            assert server.started and not sandbox.lock.locked()
            sandbox.Engine = lambda width=width, gain=gain, mode=mode: Replay(
                images["07"], width, 91, gain, 0.25 if mode.startswith("ema") else 1
            )
            room.HTML = original.replace(
                'width="320" height="400"', f'width="{width}" height="{width * 5 // 4}"'
            )
            if mode.startswith("decode"):
                assert "+jpg" in room.HTML
                room.HTML = room.HTML.replace("+jpg", "+jpg;img.decode().catch(()=>{})")
            page = browser.new_page(
                viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
            )
            errors = []
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
            page.add_init_script("""window.log=[]; const paint=CanvasRenderingContext2D.prototype.drawImage;
   CanvasRenderingContext2D.prototype.drawImage=function(...a){paint.apply(this,a);
   queueMicrotask(()=>window.log.push([performance.now(),Number(this.canvas.dataset.frame)]))}""")
            page.goto("http://127.0.0.1:4198/")
            page.wait_for_function("window.log.length>40")
            for i in range(2):
                page.fill("#text", "내일 발표가 걱정돼요")
                page.locator("#send").tap()
                page.wait_for_function(
                    "document.querySelector('#sub').textContent.length>0"
                )
                page.wait_for_timeout(1050)
                if i == 0:
                    page.locator("#stop").tap()
                    page.wait_for_timeout(250)
                    assert not page.inner_text("#sub")
                else:
                    if not retest:
                        page.screenshot(path=str(out / (mode + "web.png")))
                    page.wait_for_timeout(4500)
                    assert not page.inner_text("#sub")
            page.locator('[data-g="ack"]').tap()
            page.wait_for_timeout(3400)
            trace = np.array(page.evaluate("window.log"))
            gaps = np.diff(trace[:, 0])
            report = {
                "frames": len(trace),
                "miss": int(np.maximum(np.diff(trace[:, 1]) - 1, 0).sum()),
                "gap": np.percentile(gaps, [50, 95, 99, 100]).tolist(),
                "errors": errors,
            }
            print(mode, report, flush=True)
            (out / (mode + ".web")).write_text(json.dumps(report))
            page.close()
            time.sleep(2)
        browser.close()
    server.should_exit = True
    thread.join(15)


def summarize():
    """Separate utterance-level diagnostics from the common two-sentence totals."""
    rows = []
    for target in sorted(out.glob("*-*-*.json")):
        name, index, mode = target.stem.split("-")
        audio, anchors = fixture(int(index))
        a = np.loadtxt(target.with_suffix(".txt"))
        assert a.shape == (200, 7)
        centers = [
            40 + round(sec * 25)
            for ch, sec, q in anchors
            if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17)
        ]
        lip = a[:, 2]
        row = json.loads(target.read_text())
        assert row["missing"] == 0
        row["shift"] = [
            sum(
                int(
                    min(lip[k + d - 3 : k + d]) < 1.5
                    and max(lip[k + d : k + d + 4]) > 2
                )
                for k in centers
            )
            for d in range(-3, 4)
        ]
        assert row["hits"] == row["shift"][3]
        end = 40 + len(audio) // 640
        b = a[40 : min(end, 144)]
        span = np.percentile(b, 95, axis=0) - np.percentile(b, 5, axis=0)
        row.update(
            name=name,
            index=index,
            mode=mode,
            horizontal=round(float(span[0] * np.median(b[:, 5])), 3),
            vertical=round(float(span[1] * np.median(b[:, 5])), 3),
            angle_range=round(float(span[3]), 3),
            opening=round(float(np.percentile(b[:, 2], 95)), 3),
            early_open=int((a[:35, 2] > 1.5).sum()),
            closed_eye_frames=int((b[:, 6] < np.percentile(a[:, 6], 90) * 0.48).sum()),
        )
        rows.append(row)
    (out / "summary.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    series.guard()
    out.mkdir(exist_ok=True, parents=True)
    if "summary" in sys.argv:
        summarize()
        sys.exit(0)
    if "web" in sys.argv:
        web_compare()
        sys.exit(0)
    if "flash" in sys.argv:
        flash_trials()
    elif "archives" in sys.argv:
        archives("extra" in sys.argv)
    else:
        render("recovery" in sys.argv)
    measure()
