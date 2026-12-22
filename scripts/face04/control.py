"""Causal 25 Hz layer. Units are degrees, normalized eye offsets and muscle intensities."""

import numpy as np
from time import perf_counter

names = ["happy", "sad", "surprise", "angry", "fear", "disgust"]
# Brow inner, outer, down, lid widen, lid narrow, cheek, smile, frown
actions = np.array(
    [
        [0.09, 0, 0, 0, 0.18, 0.58, 0.48, 0],
        [0.8, 0, 0.15, 0, 0.1, 0, 0, 0.4],
        [0.65, 0.65, 0, 0.62, 0, 0, 0, 0],
        [0, 0, 0.7, 0, 0.38, 0, 0, 0.2],
        [0.62, 0.38, 0.2, 0.34, 0, 0, 0, 0.14],
        [0, 0, 0.44, 0, 0.33, 0.32, 0, 0.22],
    ]
)


def fit(folders):
    def read(f, e):
        return np.load(f / "output" / ("steer_" + e + ".npz"))["motion61"][:, :50].mean(
            0
        )

    center = np.mean([read(f, "neutral") for f in folders], axis=0)
    offsets = np.array(
        [np.mean([read(f, e) for f in folders], axis=0) - center for e in names]
    )
    return center, offsets.T @ np.linalg.inv(offsets @ offsets.T + np.eye(6) * 0.5)


class Controller:
    def __init__(self, projection):
        self.center, self.proj = projection
        self.pos = np.zeros(3)
        self.vel = np.zeros(3)
        self.face = np.zeros(8)
        self.eye = np.zeros(2)
        self.rest = None
        self.energy = 0.0
        self.gate = 0.0
        self.silence = 0
        self.age = 0
        self.last_glance = -100
        self.anchor = np.zeros(2)
        self.rng = np.random.default_rng(42)
        self.next_fix = 0

    def step(self, i, a, rms, expression, question):
        if self.rest is None:
            self.rest = a[53:59].copy()
        self.age += 1
        active = rms > 0.007
        self.silence = 0 if active else self.silence + 1
        self.gate = 1.0 if active else self.gate * (0.95 if self.silence < 4 else 0.68)
        target = np.clip((20 * np.log10(rms + 1e-6) + 48) / 31, 0, 1)
        self.energy += (target - self.energy) * (0.42 if active else 0.17)
        self.rest += 0.04 * (a[53:59] - self.rest)
        motion = np.degrees(a[53:59] - self.rest)
        weight = (
            min(1, self.age / 10)
            * (0.14 + 0.86 * self.energy)
            * (0.9 ** max(0, self.silence - 6))
        )
        goal = np.tanh(motion[:3] * [0.18, 0.15, 0.13]) * [3.2, 3.0, 1.7] * weight
        # Discrete damped spring with bounded acceleration and velocity.
        accel = 0.09 * (goal - self.pos) - 0.52 * self.vel
        self.vel = np.clip(self.vel + np.clip(accel, -0.068, 0.068), -0.38, 0.38)
        self.pos += self.vel
        if question and active and i - self.last_glance > 80:
            self.last_glance = i
        elapsed = i - self.last_glance
        glance = np.sin(np.pi * elapsed / 15) ** 2 if 0 <= elapsed < 15 else 0
        if i >= self.next_fix:
            self.anchor = self.rng.uniform(-0.023, 0.023, 2)
            self.next_fix = i + self.rng.integers(9, 23)
        aim = (
            self.anchor
            + [0.24 * glance, -0.09 * glance]
            + np.tanh(motion[[4, 3]] / 7) * [0.115, -0.06] * weight
        )
        self.eye += 0.46 * (aim - self.eye)
        score = np.clip((a[:50] - self.center) @ self.proj, 0, 1)
        if expression in names:
            j = names.index(expression)
            confidence = score[j]
            score *= 0.12
            score[j] = 0.15 + 0.85 * confidence
        else:
            score *= 0.14
        desired = (score @ actions) * weight
        desired[4] += np.clip((np.mean(a[59:61]) - 0.22) * 0.4, 0, 0.12) * weight
        self.face += 0.28 * (desired - self.face)
        return np.r_[self.pos, self.eye, self.face, self.gate].tolist()


def replay(motion, pcm, seq, projection):
    control = Controller(projection)
    rows = []
    times = []
    for k, n, plan in seq:
        for _ in range(n):
            t = perf_counter()
            i = len(rows)
            rms = np.sqrt(
                np.mean((pcm[i * 640 : (i + 1) * 640].astype(float) / 32768) ** 2)
            )
            rows.append(
                control.step(
                    i,
                    motion[i],
                    rms,
                    plan["expression"],
                    k.startswith(("doubt", "care")),
                )
            )
            times.append(perf_counter() - t)
    return rows, times
