"""GV05. Keep native-rate filtering separate from offline 15 Hz evaluation."""

import json
import time
import wave
from itertools import product

import numpy as np
from analyze import arms, models, root, sample, skeleton, speed
from scipy.spatial.transform import Rotation as R

dest = root.with_name("gv05")
counts = {"exact": 70, "conversation": 96, "silent": 70, "pause0": 78, "pause1": 78}


def pcm(k):
    if k == "silent":
        return np.zeros(74400)
    with wave.open(str((dest if k.startswith("pause") else root) / (k + ".wav"))) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768


def gate(x, fps, n, db, flat=False):
    if db is None:
        return np.ones(n)
    out = []
    level = 0.0
    for i in range(n):
        end = i * 16000 // fps
        part = x[max(0, end - 640) : end]
        active = float(bool(len(part)) and np.mean(part**2) > 10 ** (db / 10))
        if flat and active:
            power = np.abs(np.fft.rfft(part * np.hanning(len(part)))) ** 2 + 1e-15
            active = float(np.exp(np.log(power).mean()) / power.mean() < 0.40)
        level += (active - level) * (
            1 - np.exp(-1 / (fps * (0.085 if active else 0.065)))
        )
        out.append(level)
    return np.asarray(out)


def process(a, x, fps, tau, db, flat=False, limit=False):
    q = a.reshape(-1, 22, 3).copy()
    g = gate(x, fps, len(a), db, flat)
    prev = R.from_rotvec(q[0, arms])
    for i in range(1, len(a)):
        raw = R.from_rotvec(q[i, arms])
        delta = (prev.inv() * raw).as_rotvec()
        seconds = abs(tau) / 1000
        if tau < 0:
            rate = np.rad2deg(np.linalg.norm(delta, axis=1)) * fps
            seconds = seconds / (1 + rate[:, None] / 120)
        alpha = 1 if not tau else 1 - np.exp(-1 / (fps * seconds))
        step = delta * alpha * g[i]
        if limit:
            prior = R.from_rotvec(a[i - 1].reshape(22, 3)[arms])
            bound = (prior.inv() * raw).magnitude() + np.deg2rad(25) / fps
            step *= np.minimum(
                1, bound / np.maximum(1e-12, np.linalg.norm(step, axis=1))
            )[:, None]
        prev = prev * R.from_rotvec(step)
        q[i, arms] = prev.as_rotvec()
    return q.reshape(-1, 66)


def metrics(a, b):
    va, vb = [np.linalg.norm(x, axis=2) for x in (a, b)]
    p, q = [np.linalg.norm(np.diff(x, axis=0), axis=2) for x in (a, b)]
    sims = []
    for lag in range(5):
        u = a[: len(a) - lag].ravel()
        v = b[lag:].ravel()
        sims.append(u @ v / max(1e-10, np.linalg.norm(u) * np.linalg.norm(v)))
    return {
        "retain": vb.mean() / va.mean(),
        "p95": np.percentile(q, 95) / np.percentile(p, 95),
        "lag_ms": np.argmax(sims) * 1000 / 15,
        "peak_at": (np.argmax(p) // 6 + 1) / 15,
    }


def passes(d):
    return (
        0.75 <= d["retain"] <= 1.1
        and d["p95"] <= 0.85
        and d["lag_ms"] <= 80
        and d["silent"] <= 0.30
    )


def read(name, k):
    folder = dest if k.startswith("pause") else root
    a = np.load(folder / f"{name}-{k}-0.npy")
    if folder == root:
        for i in range(1, 5):
            np.testing.assert_allclose(
                a, np.load(root / f"{name}-{k}-{i}.npy"), atol=1e-6
            )
    assert np.isfinite(a).all()
    return a, pcm(k)


def motion(a, fps, k):
    return speed(sample(a, fps, counts[k]))


def explore(name):
    fps = models[name]
    a, x = read(name, "exact")
    s, z = read(name, "silent")
    va = motion(a, fps, "exact")
    vs = motion(s, fps, "silent")
    rows = []
    for tau, db in product([0, 30, 55, 85, -55, -85], [None, -45, -35]):
        b = process(a, x, fps, tau, db, flat=False)
        t = process(s, z, fps, tau, db)
        d = metrics(va, motion(b, fps, "exact"))
        d.update(tau=tau, db=db, silent=metrics(vs, motion(t, fps, "silent"))["retain"])
        d["passed"] = bool(passes(d))
        rows.append(d)
    pool = [r for r in rows if r["passed"]] or rows
    chosen = min(pool, key=lambda r: (r["p95"], r["db"] or 0))
    return {"rows": rows, "fixed": chosen}


def check(name, choice):
    fps = models[name]
    result = {}
    views = {}
    for k in ("exact", "conversation", "pause0", "pause1"):
        a, x = read(name, k)
        args = (fps, choice["tau"], choice["db"])
        costs = []
        for _ in range(7):
            start = time.perf_counter()
            b = process(a, x, *args)
            costs.append((time.perf_counter() - start) * 1000 / len(a))
        n = len(a) // 2
        np.testing.assert_allclose(
            b[:n], process(a[:n], x[: n * 16000 // fps], *args), atol=1e-7
        )
        np.testing.assert_array_equal(a[:, :48], b[:, :48])
        va, vb = [motion(y, fps, k) for y in (a, b)]
        d = metrics(va, vb)
        d["ms_per_frame"] = np.median(costs)
        if k.startswith("pause"):
            t = (np.arange(len(va)) + 0.5) / 15
            quiet = (t >= 2.3) & (t < 2.9)
            resume = (t >= 3.2) & (t < 3.6)
            u, v = [np.linalg.norm(y, axis=2) for y in (va, vb)]
            d["quiet"] = v[quiet].mean() / u[quiet].mean()
            d["resume"] = v[resume].max() / u[resume].max()
            d["passed"] = bool(d["quiet"] <= 0.30 and d["resume"] <= 1.25)
        else:
            d["passed"] = bool(passes(dict(d, silent=choice["silent"])))
        result[k] = d
        views[k] = [skeleton(sample(y, fps, counts[k])) for y in (a, b)]
    return result, views


if __name__ == "__main__":
    candidates = {m: explore(m) for m in models}
    (dest / "selection.json").write_text(json.dumps(candidates, allow_nan=False))
    views = {}
    results = {}
    for m, c in candidates.items():
        chosen = c["fixed"]
        results[m], views[m] = check(m, chosen)
        print(m, chosen["tau"], chosen["db"], sum(r["passed"] for r in c["rows"]))
        for k, d in results[m].items():
            print(k, *[round(float(x), 3) for x in d.values()])
    (dest / "results.json").write_text(json.dumps(results, allow_nan=False))
    (dest / "poses.json").write_text(json.dumps(views, allow_nan=False))
