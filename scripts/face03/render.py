import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "scripts/face02"))
from policy import guard, out

dest = root / "artifacts/face03"
worker = "empathic-avatar-avatar-worker-trt10-1"
cases = json.loads((root / "scripts/face01/cases.json").read_bytes())


def track(a, end, variant):
    if (
        variant not in ("control", "base", "repeat", "wide", "raw", "soft", "fit")
        or a.shape != (117, 61)
        or not np.isfinite(a).all()
    ):
        raise ValueError("Invalid STEER track")
    if variant in ("base", "control", "repeat"):
        return np.zeros((117, 5))
    raw = variant in ("raw", "wide")
    x = np.degrees(a[:, [53, 54, 55, 57, 56]]).astype(float)
    x -= np.median(x[: max(10, int(end))], axis=0)
    x = gaussian_filter1d(x, 1 if raw else 2.6, axis=0)
    gain = [1, 1, 1, 0.06, -0.045] if raw else [0.42, 0.42, 0.33, 0.025, -0.014]
    cap = np.array([9, 10, 6, 0.55, 0.42] if raw else [3.8, 4, 2.2, 0.22, 0.14])
    t = np.arange(117)
    ramp = np.clip(np.minimum(t / 10, (min(116, end + 14) - t) / 14), 0, 1)
    return cap * np.tanh(x * gain / cap) * (0.5 - 0.5 * np.cos(np.pi * ramp[:, None]))


def make(key, variant):
    if key not in cases:
        raise ValueError(key)
    src = root / "artifacts/face01" / key
    plan = json.loads((src / "ok.json").read_bytes())
    exp = plan["expression"]
    if exp not in ("neutral", "happy", "sad", "angry", "fear", "surprise", "disgust"):
        exp = "base"
    a = np.load(out / key / "output" / f"steer_{exp}.npz")["motion61"]
    with wave.open(str(src / "source.wav")) as w:
        end = w.getnframes() * 25 / w.getframerate()
    with wave.open(str(src / "voice.wav")) as w:
        samples = np.frombuffer(w.readframes(w.getnframes()), "<i2")
        if w.getframerate() != 16000 or len(samples) != 74400:
            raise ValueError("Expected face01 WAV")
    with np.load(out / key / "inputs.npz") as inputs:
        if not np.array_equal(
            np.pad(samples.astype("f") / 32768, (0, 480)), inputs["target_audio"]
        ):
            raise ValueError("STEER received different PCM")
    sha = hashlib.sha256((src / "voice.wav").read_bytes()).hexdigest()
    return {
        "key": key,
        "id": key + "-" + variant,
        "sha": sha,
        "plan": plan,
        "exp": exp,
        "track": track(a, end, variant).tolist(),
    }


def run(keys, variants):
    guard()
    jobs = [make(k, v) for k in keys for v in variants]
    for job in jobs:
        cached = dest / job["id"] / "ok.json"
        if cached.exists() and json.loads(cached.read_bytes()) != job:
            raise ValueError(f"Stale render. Archive before changing inputs: {cached}")
    jobs = [j for j in jobs if not (dest / j["id"] / "ok.json").exists()]
    if not jobs:
        return

    def cp(a, b):
        subprocess.run(["docker", "cp", str(a), str(b)], check=True)

    cp(root / "scripts/face03/worker.py", worker + ":/tmp/face03_worker.py")
    process = subprocess.Popen(
        [
            "docker",
            "exec",
            "-i",
            "-e",
            "PYTHONPATH=/worker",
            worker,
            "python",
            "-u",
            "/tmp/face03_worker.py",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    process.stdin.write(json.dumps(jobs).encode())
    process.stdin.close()
    ids = {j["id"] for j in jobs}
    for raw in process.stdout:
        line = raw.decode(errors="replace").strip()
        if line.startswith("complete "):
            name = line.split()[1]
            ids.remove(name)
            cp(worker + ":/tmp/face03/" + name, dest)
        if "167 148" in line or "complete " in line:
            print(line, flush=True)
    if process.wait() or ids:
        raise RuntimeError(ids)


if __name__ == "__main__":
    run(sys.argv[2:], sys.argv[1].split(","))
