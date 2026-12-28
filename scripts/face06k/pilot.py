"""Offline 07 matched portrait study. Run from repository root via ResearchHub."""

import json
import subprocess as sp
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d as smooth

p = Path("artifacts/face06k")
j = Path("artifacts/face06j")
worker = "empathic-avatar-avatar-worker-trt10-1"
remote = "/tmp/gv06i07"


def host(modes):
    def run(*args):
        sp.run(args, check=True)

    run(sys.executable, "scripts/face02/policy.py", "guard")
    run("docker", "exec", worker, "mkdir", "-p", remote)
    folder = j / "level2"
    if modes == "BE":
        folder = p / "full"
        folder.mkdir(exist_ok=True)
        beats = []
        with wave.open(str(folder / "long.wav"), "wb") as w:
            for idx in range(3):
                src = j / f"level{idx}"
                beats.extend(json.loads((src / "beats.json").read_bytes()))
                with wave.open(str(src / "long.wav")) as r:
                    if not idx:
                        w.setparams(r.getparams())
                    w.writeframes(r.readframes(r.getnframes()))
        (folder / "beats.json").write_text(json.dumps(beats))
    (p / "pilot.py").write_bytes(Path(__file__).read_bytes())
    for f in (
        p / "07.png",
        p / "pilot.py",
        folder / "long.wav",
        folder / "beats.json",
        "scripts/face06e/live.py",
        "scripts/face06j/korean.py",
    ):
        run("docker", "cp", str(f), worker + ":" + remote + "/")
    for mode in modes:
        run(
            "docker",
            "exec",
            "-e",
            "PYTHONPATH=/worker:/opt/ditto",
            worker,
            "python",
            "-u",
            remote + "/pilot.py",
            mode,
        )
        run(
            "docker",
            "cp",
            worker + ":" + remote + "/" + mode + ".npy",
            str(folder if modes == "BE" else p),
        )
    run(sys.executable, "scripts/face06k/score.py", modes)


def render(mode):
    import time

    from core.atomic_components import motion_stitch
    from korean import lip_gate, trajectory
    from live import Live, Sink, seed_everything
    from PIL import Image

    class Portrait(Live):
        def source_index(self, j):
            return 0

    root = Path(__file__).parent
    Image.open(root / "07.png").convert("RGB").resize(
        (320, 400), Image.Resampling.LANCZOS
    ).save(root / "input.png")
    with wave.open(str(root / "long.wav")) as w:
        a = (
            np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
            / 32768
        )
    beats = json.loads((root / "beats.json").read_bytes())
    n = len(a) // 640
    assert n in (1170, 3510) and len(beats) * 117 == n
    t = np.arange(n)
    listening = (t // 117) % 2 == 0
    pitch = np.where(listening, 1.1, -0.55)
    yaw = np.repeat([1, -1, 2, -1, -2, 0, 1, -1, -2, 1] * (n // 1170), 117).astype(
        float
    )
    roll = np.where(listening, 1.1, -0.6)
    if mode != "A":
        pitch, yaw, roll = [smooth(v, 5) for v in (pitch, yaw, roll)]
    for peak in [i + k for i in range(0, n, 1170) for k in (88, 327, 797, 1018)]:
        u = t - peak
        pitch += 2.6 * np.exp(
            -0.5 * (u / (3 if mode == "A" else np.where(u < 0, 5, 8))) ** 2
        )
    pitch += 0.46 * np.sin(t * 0.087)
    yaw += 0.73 * np.sin(t * 0.052)
    roll += 0.38 * np.cos(t * 0.064)
    _, seal, speech = trajectory(a, beats)
    motion_stitch.ctrl_vad = lip_gate
    track = {
        i: {
            "delta_pitch": float(pitch[i]),
            "delta_yaw": float(yaw[i]),
            "delta_roll": float(roll[i]),
            "vad_alpha": float(min(speech[i], 1 - seal[i] if mode in "CDE" else 1)),
        }
        for i in range(n)
    }
    if mode == "E":
        release = np.zeros(n)
        for b, beat in enumerate(beats):
            for ch, sec, q in beat["anchors"]:
                if q >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                    k = b * 117 + round(sec * 25)
                    release = np.maximum(
                        release, np.exp(-0.5 * ((t - k - 2) / 1.15) ** 2)
                    )
        for i, value in enumerate(release):
            exp = np.zeros((21, 3), np.float32)
            exp[19, 1] = 0.012 * value * (1 - seal[i])
            exp[20, 1] = -0.35 * exp[19, 1]
            track[i]["delta_exp"] = exp.reshape(1, 63)
    seed_everything(42)
    sdk = Portrait(
        "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
    )
    sdk.use_vowel = False
    sdk.motion = []
    sdk.length = n
    sdk.lead = 4 if mode == "D" else 2
    sink = Sink(root / (mode + ".npy"), n)
    sdk.setup(
        str(root / "input.png"),
        str(root / "tmp.mp4"),
        frame_sink=sink,
        online_mode=True,
        N_d=n,
        overlap_v2=70,
        relative_d=False,
        sampling_timesteps=5,
        use_d_keys=("exp",),
        delta_eye_open_n=92,
        overall_ctrl_info={},
    )
    sdk.setup_Nd(N_d=n, ctrl_info=track)
    buf = np.pad(a, (1920, 12800))
    sink.t = time.perf_counter()
    for i in range(0, ((n + 11) // 10) * 6400, 3200):
        sdk.run_chunk(buf[i : i + 6480])
    sdk.close()
    assert len(sink.times) == n
    print(mode, n, sink.times[-1], flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1 or sys.argv[1] in ("follow", "full"):
        host("ABC" if len(sys.argv) == 1 else ("BE" if sys.argv[1] == "full" else "DE"))
    else:
        render(sys.argv[1])
