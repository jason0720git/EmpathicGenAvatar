"""07 gesture admission and conversation tests."""

import shutil
import subprocess
import sys
from pathlib import Path

import trials as t
from series import guard

root = Path("artifacts/gv07")
out = root / "r78"
out.mkdir(exist_ok=True)


def generate():
    src = Path("scripts/gv07/control.py").read_text()
    code = (
        src[: src.index("    prompts =")]
        + """
    prompts={
        "slowPalm78":"She very slowly lifts one relaxed hand from below the frame over one full second. A single subtle greeting with fingertips well below shoulder height, palm facing camera, fingers together, then slowly lowers her hand over one second.",
        "softHeart78":"Her shoulders breathe gently. Her right hand slowly glides up to rest briefly over her heart with fingers together, then gradually descends out of view. Her head remains upright and still."
    }
    seeds=[780,781]
"""
        + src[src.index("    for i, (name, action)") :]
    )
    p = Path("artifacts/flash")
    shutil.copy(root / "room/level.png", p / "upright78.png")
    (p / "wan78.py").write_text(code.replace('"07.png"', '"upright78.png"'))
    subprocess.run(["docker", "start", "genava07flash"], check=True)
    try:
        subprocess.run(
            [
                "docker",
                "exec",
                "-e",
                "HF_HUB_OFFLINE=1",
                "genava07flash",
                "python",
                "-u",
                "wan78.py",
                "wan",
            ],
            check=True,
        )
        for n in ["slowPalm78", "softHeart78"]:
            shutil.copy(p / (n + ".mp4"), out)
    finally:
        subprocess.run(["docker", "stop", "genava07flash"], check=True)


def web():
    t.web(out, repeats=23)


def emage():
    import json
    import wave

    import numpy as np
    import torch
    from scipy.ndimage import gaussian_filter1d

    sys.path.insert(0, "scripts/gesture_lab")
    from compare import (
        EmageAudioModel,
        EmageVAEConv,
        EmageVQModel,
        EmageVQVAEConv,
    )

    torch.set_num_threads(6)

    def cpu(cls, k):
        path = Path("artifacts/gv04") / k
        model = cls(cls.config_class(**json.loads((path / "config.json").read_bytes())))
        model.load_state_dict(
            torch.load(
                path / "pytorch_model.bin", map_location="cpu", weights_only=True
            )
        )
        return model.eval()

    model = cpu(EmageAudioModel, "emage_audio")
    vq = EmageVQModel(
        **{
            p + "_model": cpu(EmageVAEConv if p == "global" else EmageVQVAEConv, p)
            for p in ("face", "upper", "hands", "lower", "global")
        }
    ).eval()
    results = []
    for i in range(5):
        with wave.open(str(root / "fresh" / f"take{i}.wav")) as f:
            from scipy.signal import resample_poly

            x = resample_poly(
                np.frombuffer(f.readframes(f.getnframes()), "<i2").astype("float32")
                / 32768,
                16000,
                f.getframerate(),
            )[:74400]
        a = torch.tensor(np.pad(x, (0, 74400 - len(x))))[None]
        with torch.inference_mode():
            torch.manual_seed(1234)
            d = model.inference(
                a,
                torch.zeros(1, 1, dtype=torch.long),
                vq,
                masked_motion=None,
                mask=None,
            )
            args = {}
            for p in ("face", "upper", "hands", "lower"):
                use = getattr(model.cfg, "c" + p[0]) > 0
                args[p + "_index"] = d["cls_" + p].argmax(2) if use else None
                args[p + "_latent"] = None if use else d["rec_" + p]
            y = vq.decode(**args, get_global_motion=True, ref_trans=a.new_zeros(1, 3))[
                "motion_axis_angle"
            ]
        angles = y.reshape(y.shape[1], -1).numpy()
        assert np.isfinite(angles).all()
        np.save(out / f"emage{i}.npy", angles)
        arms = angles[:, 48:66].reshape(len(angles), 6, 3)
        results.append(
            [
                float(
                    np.percentile(np.linalg.norm(np.diff(b, n=2, axis=0), axis=2), 95)
                )
                for b in [arms, gaussian_filter1d(arms, 1.5, axis=0)]
            ]
        )
    (out / "arms.json").write_text(json.dumps(results))


def render():
    import base64
    import json
    import wave

    import cv2
    import numpy as np
    import series as s
    import studio

    p = root / "fresh"
    with wave.open(str(p / "long.wav")) as f:
        raw = np.frombuffer(f.readframes(f.getnframes()), np.int16)
    beats = json.loads((p / "beats.json").read_bytes())
    controls = np.zeros((1180, 2))
    for j in range(117, 1170, 234):
        controls[j : j + 117] = studio.lips(
            raw[j * 640 : (j + 117) * 640], beats[j // 117]["anchors"]
        )
    # Five matched high-aperture interruption probes from the prior baseline.
    ref = np.loadtxt(root / "level07.txt")[:, 2]
    cuts = [
        int(j + 15 + np.argmax(ref[j + 15 : j + 78])) for j in range(117, 1170, 234)
    ]
    results = {"cuts": cuts}
    for ramp in [-1, 1, 2, 3]:
        name = "natural78" if ramp < 0 else f"stop78_{ramp}"
        timeline = studio.Timeline()
        z = controls.copy()
        sound = raw.copy()
        if ramp > 0:
            for cut in cuts:
                end = (cut // 117 + 1) * 117
                sound[cut * 640 : end * 640] = 0
                z[cut:end] = 0
                for j in range(ramp - 1):
                    z[cut + j] = controls[cut - 1] * (1 - (j + 1) / ramp)
        timeline.say("fixture", sound, z)
        engine = studio.Engine()
        frames = []
        try:
            for i in range(0, 1180, 10):
                if i % 230 == 0:
                    timeline.gesture(
                        "hand"
                        if i == 0
                        else (
                            "greeting",
                            "ack",
                            "celebrate",
                            "concern",
                            "recall",
                            "welcome",
                        )[i // 230]
                    )
                a, c, l = timeline.batch()
                for (jpg, _), _lab in engine.send(a, c, l):
                    frames.append(
                        cv2.imdecode(np.frombuffer(base64.b64decode(jpg), np.uint8), 1)[
                            :, :, ::-1
                        ]
                    )
        finally:
            engine.close()
        s.encode(name, frames[:1170], p / "both.wav" if ramp < 0 else None)
        metric = s.fresh_score(name)
        lip = np.loadtxt(root / (name + ".txt"))[:, 2]
        metric["steps"] = [np.round(lip[k - 1 : k + 5], 2).tolist() for k in cuts]
        results[name] = metric
        print(name, metric, flush=True)
        (out / "scores.json").write_text(json.dumps(results))
        del frames
    order = np.random.default_rng(78).permutation([0, 9, 10, 12])
    # Use the same silent idle phase for all pose options.
    options = []
    for pitch in order:
        timeline = studio.Timeline()
        timeline.target = timeline.lift = float(pitch)
        engine = studio.Engine()
        try:
            for _ in range(4):
                for (jpg, _), _lab in engine.send(*timeline.batch()):
                    frame = cv2.imdecode(
                        np.frombuffer(base64.b64decode(jpg), np.uint8), 1
                    )
            options.append(frame)
        finally:
            engine.close()
    (out / "order.json").write_text(json.dumps(order.tolist()))
    for i, img in enumerate(options):
        cv2.putText(img, "ABCD"[i], (16, 35), 0, 0.9, (255, 255, 255), 2)
    cv2.imwrite(
        str(out / "poses.png"),
        np.vstack([np.hstack(options[:2]), np.hstack(options[2:])]),
    )


def real():
    import base64
    import json
    import re
    import tarfile
    from importlib import import_module

    import cv2
    import numpy as np
    import series as s
    import soundfile as sf
    import studio

    dialog = import_module("dialog")
    rows = [l.split("\t") for l in (out / "dev.tsv").read_text("utf8").splitlines()]
    pick = {}
    for row in rows:
        if 70400 <= int(row[-2]) <= 134400:
            pick.setdefault(row[0], row)
        if len(pick) == 5:
            break
    assert len(pick) == 5
    selected = {r[1]: i for i, r in enumerate(pick.values())}
    clips = {}
    with tarfile.open(out / "dev.tar.gz", "r|gz") as tar:
        for member in tar:
            name = Path(member.name).name
            if name in selected:
                import io

                x, sr = sf.read(
                    io.BytesIO(tar.extractfile(member).read()), dtype="float32"
                )
                assert sr == 16000
                clips[name] = (np.clip(x, -0.999, 0.999) * 32767).astype(np.int16)
    audio = np.zeros(1180 * 640, np.int16)
    beats = []
    controls = np.zeros((1180, 2))
    for i, row in enumerate(pick.values()):
        k = i * 234
        x = clips[row[1]]
        audio[(k + 9) * 640 : (k + 9) * 640 + len(x)] = x
        piece = audio[k * 640 : (k + 234) * 640]
        z = studio.logits(piece)
        chars = re.sub("[^가-힣]", "", row[3])
        ids = studio.proc.tokenizer(chars).input_ids
        anchors = [
            [ch, sec, q]
            for ch, (sec, q) in zip(
                chars, dialog.align(z, ids, studio.model), strict=True
            )
        ]
        controls[k : k + 234] = studio.lips(piece, anchors)
        beats.extend([{"anchors": anchors}, {"anchors": []}])
    sf.write(out / "fleurs.wav", audio[: 1170 * 640], 16000)
    data = {"files": list(selected)}
    for mode in ["plain78", "ko78"]:
        timeline = studio.Timeline()
        c = controls.copy()
        if mode == "plain78":
            c[:, 0] = 1
            c[:, 1] = 0
        timeline.say("fixture", audio, c)
        engine = studio.Engine()
        frames = []
        try:
            for _ in range(118):
                for (jpg, _), _lab in engine.send(*timeline.batch()):
                    frames.append(
                        cv2.imdecode(np.frombuffer(base64.b64decode(jpg), np.uint8), 1)[
                            :, :, ::-1
                        ]
                    )
        finally:
            engine.close()
        s.encode(mode, frames[:1170], out / "fleurs.wav")
        del frames
        s.study.trace(mode)
        y = np.loadtxt(root / (mode + ".txt"))[:, 2]
        data[mode] = s.lip(y, beats)
        (out / "real.json").write_text(json.dumps(data))
        print(data, flush=True)


def hands():
    from pathlib import Path

    import cv2
    import mediapipe as mp
    import numpy as np

    r = Path("artifacts/gv07")
    v = mp.tasks.vision
    det = v.HandLandmarker.create_from_options(
        v.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(r / "hand.task")),
            num_hands=2,
        )
    )
    for p in [
        r / "roomOffer.mp4",
        r / "r78/slowPalm78.mp4",
        r / "r78/softHeart78.mp4",
        Path("apps/web/public/face05/media/j/gv708-web.mp4"),
    ]:
        cap = cv2.VideoCapture(str(p))
        n = 0
        hits = []
        changes = []
        prev = None
        while True:
            ok, f = cap.read()
            if not ok:
                break
            if f.shape[1] == 1120:
                f = f[103:655, 80:522]
            f = cv2.resize(f, (256, 320))
            a = det.detect(
                mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB),
                )
            )
            if a.hand_landmarks:
                hits.append(n)
            if n:
                changes.append(cv2.absdiff(prev[226:], f[226:]).mean())
            prev = f
            n += 1
        cap.release()
        if n == 0:
            raise FileNotFoundError(p)
        print(
            p,
            n,
            len(hits),
            hits[:3],
            hits[-3:],
            np.percentile(changes, [95, 100]),
            np.argmax(changes),
            flush=True,
        )
    det.close()


if __name__ == "__main__":
    guard()
    {
        "hands": hands,
        "render": render,
        "emage": emage,
        "real": real,
        "web": web,
        "generate": generate,
    }[sys.argv[1]]()
