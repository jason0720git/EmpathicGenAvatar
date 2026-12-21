"""Two sets of four scripted scenes; only guest PCM predictions control the arms."""

import json
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
from hear import root, signal
from study import align, bridge, ease, portrait, r, take

keys = [
    "onyx_6",
    "coral_5",
    "coral_10",
    "onyx_11",
    "onyx_0",
    "coral_1",
    "coral_8",
    "coral_9",
]
length = [150] * 8
onsets = [40] * 8


def timeline(mode, row):
    if mode == "raw":
        return row["raw"], 39 + row["stop"] - row["start"] + 2
    return row["fusion"], 40 + int(np.ceil((row.get("wait", 600) + row["ms"]) / 40))


def media(i):
    folder = root if i >= 4 else root.parent / "gv13"
    name = "s" + str(i % 4)
    stop = 46 if i % 2 else 98

    def get(t):
        return cv2.resize(
            cv2.imread(str(folder / name / f"{40 * t}.jpg")),
            (512, 640),
            interpolation=cv2.INTER_AREA,
        )

    for t in range(length[i]):
        if t < stop:
            yield get(15 + t)
        else:
            f = get(114 + abs((t - stop) % 100 - 50))
            yield (
                bridge(get(14 + stop), f, float(ease((t - stop + 1) / 6)))
                if t < stop + 5
                else f
            )


def layout():
    texts = []
    parts = []
    cases = json.loads(Path("scripts/gv14/cases.json").read_bytes())
    for i, key in enumerate(keys):
        g = "guest_" + key
        folder = root if i >= 4 else root.parent / "gv13"
        with wave.open(str(folder / ("s" + str(i % 4)) / "voice.wav")) as f:
            v = np.frombuffer(f.readframes(74400), "<i2").astype(float)
        row = json.loads((root / g / "asr.json").read_bytes())[1]
        u = signal(g)[row["start"] - 1 :].flatten()
        a = np.zeros(length[i] * 640)
        if i % 2:
            v = v[: 36 * 640]
            v[-1280:] *= np.linspace(1, 0, 1280)
        a[6400 : 6400 + len(v)] = v
        add = a[40 * 640 :]
        add[: len(u)] += u[: len(add)]
        texts.append(
            {"offset": sum(length[:i]), "count": length[i], "text": cases[g][0]}
        )
        parts.append(a)
    with wave.open(str(root / "speech.wav"), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes((np.concatenate(parts) * 0.5).astype("<i2").tobytes())
    (root / "plan.json").write_text(json.dumps(texts))


def render(modes):
    layout()
    a, x = take("uplift", 86)
    b, y = take("whole", 150)
    c, z = take("rest", 150)
    enc = {
        k: r.encoder(root / (k + ".mp4"), 432, 768, root / "speech.wav") for k in modes
    }
    for i, key in enumerate(keys):
        folder = root / ("guest_" + key)
        rows = {
            k: json.loads(
                (
                    folder
                    / (
                        k + ".json"
                        if k in ("whisper", "gpu", "recheck")
                        else "asr.json"
                    )
                ).read_bytes()
            )[0 if k in ("whisper", "gpu", "recheck") else 1]
            for k in modes
        }
        actions = {k: timeline(k, row) for k, row in rows.items()}
        print(i, actions, flush=True)
        for t, f in enumerate(media(i)):
            cache = {}
            for k in modes:
                decision, end = actions[k]
                resume = end if decision == "keep" else 999
                j = min(t, 41) + max(0, t - resume - 7)
                weight = max(
                    float(ease((t - 41) / 13)) * (1 - float(ease((t - resume) / 9))),
                    float(ease((j - 84) / 13)),
                )
                j = min(85, j)
                # No label-dependent choice of listening take or response.
                responsive = k == "react" and t >= end
                rest = responsive and decision == "keep" and t >= resume + 55
                keyframe = (j, weight, rest)
                if keyframe not in cache:
                    bg, track = b[t], y[t]
                    if rest:
                        u = float(ease((t - resume - 55) / 17))
                        target = (1 - u) * track + u * z[t]
                        bg = (
                            bridge(
                                align(bg, track, target), align(c[t], z[t], target), u
                            )
                            if u < 1
                            else c[t]
                        )
                        track = target
                    anchor = (1 - weight) * x[j] + weight * track
                    frame = (
                        a[j]
                        if weight == 0
                        else bg
                        if weight == 1
                        else bridge(
                            align(a[j], x[j], anchor), align(bg, track, anchor), weight
                        )
                    )
                    frame = frame.copy()
                    mix = np.linspace(0, 1, 50)[:, None, None]
                    frame[506:556] = frame[506:556] * (1 - mix) + a[0][506:556] * mix
                    frame[556:] = a[0][556:]
                    cache[keyframe] = frame, anchor
                frame, anchor = cache[keyframe]
                if responsive and decision == "cancel":
                    anchor = anchor.copy()
                    anchor[1] += 0.005 * np.exp(-(((t - end - 18) / 6) ** 2))
                enc[k].stdin.write(portrait(frame, f, anchor).tobytes())
    for e in enc.values():
        e.stdin.close()
        assert e.wait() == 0


if __name__ == "__main__":
    render(sys.argv[1:])
