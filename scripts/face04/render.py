import sys, json, hashlib, subprocess, wave
import numpy as np
from stream import guard, dest, base, short, src
from control import fit, replay

worker = "empathic-avatar-avatar-worker-trt10-1"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(keys):
    guard()
    assets = base / "apps/api/app/assets"
    sources = {
        "neutral": assets / "sera-k04-neutral.png",
        "original": assets / "keep-K04.png",
    }
    cases = json.loads((base / "scripts/face01/cases.json").read_bytes())
    proj = fit([base / "artifacts/face02" / k for k in cases if k.endswith("0")])
    jobs = []
    for k in keys:
        seq = json.loads((dest / (k + ".json")).read_bytes())
        wav = dest / (k + ".wav")
        with wave.open(str(wav)) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), "<i2")
        rows, times = replay(np.load(dest / (k + ".npz"))["motion"], pcm, seq, proj)
        assert np.isfinite(rows).all() and len(rows) * 640 == len(pcm)
        for m in ["control", "fit"] + (["original"] if k in short[:2] else []):
            s = "original" if m == "original" else "neutral"
            jobs.append(
                dict(
                    key=k,
                    mode=m,
                    source=s,
                    id=k + "-" + m,
                    sha=sha(wav),
                    portrait=sha(sources[s]),
                    track=rows if m == "fit" else np.zeros_like(rows).tolist(),
                    controller_ms=np.percentile(times, 95) * 1000,
                    plan=seq[0][2],
                )
            )
    subprocess.run(["docker", "exec", worker, "mkdir", "-p", "/tmp/face04"], check=True)

    def cp(a, b):
        subprocess.run(["docker", "cp", str(a), str(b)], check=True)

    for s, p in sources.items():
        cp(p, worker + ":/tmp/face04/" + s + ".png")
    for k in keys:
        cp(dest / (k + ".wav"), worker + ":/tmp/face04/")
    cp(base / "scripts/face04/worker.py", worker + ":/tmp/face04_worker.py")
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
            "/tmp/face04_worker.py",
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
            cp(worker + ":/tmp/face04/" + name, dest)
        if "167 148" in line or "complete " in line:
            print(line, flush=True)
    if process.wait() or ids:
        raise RuntimeError(ids)


if __name__ == "__main__":
    run(sys.argv[1:] or short + ["long"])
