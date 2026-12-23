import sys, json, hashlib, subprocess, wave
from pathlib import Path
import numpy as np

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(base / "scripts/face04"))
from stream import guard, dest as old, short

dest = base / "artifacts/face05"
assets = base / "apps/api/app/assets"
worker = "empathic-avatar-avatar-worker-trt10-1"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def calibrate(a):
    if a.shape != (167, 19) or not np.isfinite(a).all():
        raise ValueError("invalid calibration")
    active = a[30:-35]
    iris = active[active[:, 11] < 0.25, 18]
    if len(iris) < 20:
        raise ValueError("too few open eyes")
    return float(np.clip(7 * (np.median(a[:15, 18]) - np.median(iris)), 0.15, 0.36))


def track(k, s, m):
    if (
        k not in short + ["long"]
        or s not in ("old", "K04", "K01", "K06")
        or m not in ("base", "fix", "ramp", "nogaze", "noface", "down")
    ):
        raise ValueError((k, s, m))
    data = json.loads((old / (k + "-fit/ok.json")).read_bytes())
    x = np.array(data["track"])
    if m == "nogaze":
        x[:, 3:5] = 0
    if m == "noface":
        x[:, 5:13] = 0
    if m == "down":
        x[:, 4] = -0.28 * x[:, -1]
    if m in ("fix", "ramp"):
        from tune import correct

        if m == "ramp":
            a = np.load(dest / f"{s}-sad1-base.npy")
            depth = calibrate(a)
            x = correct(x, s, k, depth=depth)
        else:
            x = correct(x, s, k)
    return dict(
        key=k,
        mode="fit",
        source=s,
        id=s + "-" + k + "-" + m,
        sha=data["sha"],
        portrait=sha(
            assets / ("sera-k04-neutral.png" if s == "old" else f"call-{s}.png")
        ),
        track=x.tolist(),
        plan=data["plan"],
        ramp=m == "ramp",
        separate=m in ("fix", "down", "ramp"),
    )


def run(specs):
    guard()
    dest.mkdir(parents=True, exist_ok=True)
    jobs = [track(*spec.split(":")) for spec in specs]
    keys = set(j["key"] for j in jobs)
    sources = {
        s: assets / ("sera-k04-neutral.png" if s == "old" else f"call-{s}.png")
        for s in set(j["source"] for j in jobs)
    }
    subprocess.run(["docker", "exec", worker, "mkdir", "-p", "/tmp/face05"], check=True)

    def cp(a, b):
        subprocess.run(["docker", "cp", str(a), str(b)], check=True)

    for s, p in sources.items():
        cp(p, worker + ":/tmp/face05/" + s + ".png")
    for k in keys:
        cp(old / (k + ".wav"), worker + ":/tmp/face05/")
    cp(base / "scripts/face04/worker.py", worker + ":/tmp/face05_worker.py")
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
            "/tmp/face05_worker.py",
            "face05",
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
            cp(worker + ":/tmp/face05/" + name, dest)
        if "167 148" in line or "complete " in line:
            print(line, flush=True)
    if process.wait() or ids:
        raise RuntimeError(ids)


if __name__ == "__main__":
    run(sys.argv[1:])
