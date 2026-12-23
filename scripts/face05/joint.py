"""Measure concurrent STEER -> controls -> Ditto over a pipe, with prerecorded WAV."""

from jobs import base, worker, guard, dest, old, track
import subprocess, json, time, wave
import numpy as np
from tune import correct
from control import Controller, fit
from stream import run


def main():
    guard()
    cases = json.loads((base / "scripts/face01/cases.json").read_bytes())
    c = Controller(
        fit([base / "artifacts/face02" / k for k in cases if k.endswith("0")])
    )
    seq = json.loads((old / "long.json").read_bytes())
    labels = [(k, plan["expression"]) for k, n, plan in seq for _ in range(n)]
    with wave.open(str(old / "long.wav")) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    job = track("long", "K04", "base")
    job.update(track=[None] * len(labels), id="joint", separate=True)
    subprocess.run(
        [
            "docker",
            "cp",
            str(base / "scripts/face04/worker.py"),
            worker + ":/tmp/pipe.py",
        ],
        check=True,
    )
    state = [0.0, 0.0]

    def push(i, block):
        nonlocal proc
        if block is None:
            proc = subprocess.Popen(
                [
                    "docker",
                    "exec",
                    "-i",
                    "-e",
                    "PYTHONPATH=/worker",
                    worker,
                    "python",
                    "-u",
                    "/tmp/pipe.py",
                    "face05",
                    "pipe",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            print(json.dumps(job), file=proc.stdin, flush=True)
            for line in proc.stdout:
                if line.strip() == "ready-to-stream":
                    return
            raise RuntimeError("worker unavailable")
        rows = []
        for j, a in enumerate(block, i):
            k, e = labels[j]
            rms = np.sqrt(
                np.mean((pcm[j * 640 : (j + 1) * 640].astype(float) / 32768) ** 2)
            )
            rows.append(c.step(j, a, rms, e, k.startswith(("doubt", "care"))))
        print(
            json.dumps(correct(rows, "K04", "long", state).tolist()),
            file=proc.stdin,
            flush=True,
        )

    proc = None
    try:
        run(["long"], push, dest)
        proc.stdin.close()
        print(proc.stdout.read()[-250:])
        assert proc.wait() == 0
        subprocess.run(
            ["docker", "cp", worker + ":/tmp/face05/joint", str(dest)], check=True
        )
        print(
            "joint seconds",
            json.loads((dest / "joint/ok.json").read_bytes())["elapsed"],
        )
    finally:
        if proc and proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    main()
