"""Measure Korean alignment locally with the perception venv. See docs/sera-neutral-body.md."""

import csv
import sys
import cv2
import wave
import json
import math
from pathlib import Path
from app.cog_landmarks import detect_mesh, detector
import numpy as np
from concurrent.futures import ThreadPoolExecutor

root = Path(sys.argv[1]).resolve()
sera = Path("../SERA-Unity")
anchors = list(
    csv.DictReader(
        (
            sera
            / "Research/ConversationalBehavior/Evidence/2026-11-26-marin-ctc-anchors.csv"
        ).open(encoding="utf-8-sig")
    )
)


def metrics(path):
    file = path / "lip.npy"
    if not file.exists():
        with detector() as tracker:
            rows = []
            for jpg in sorted(path.glob("*.jpg")):
                rgb = cv2.imread(str(jpg))[:, :, ::-1]
                mesh, _ = detect_mesh(tracker, rgb)

                def w(i, j):
                    return np.linalg.norm(mesh[i] - mesh[j])

                face = w(33, 263)
                rows.append(
                    [w(13, 14) / w(61, 291), w(61, 291) / face, w(13, 14) / face]
                )
            assert len(rows) == int((path / "ok").read_text())
            np.save(file, np.array(rows))
    return np.load(file)


def calc(path):
    v = metrics(path)
    gap, width, opening = v.T

    def at(x, chan=width):
        return np.interp(x, np.arange(len(chan)) * 0.04, chan)

    name = path.name
    with wave.open(str(root / (name + ".wav"))) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
    audio = np.pad(audio, (0, len(v) * 640 - len(audio))).reshape(-1, 640)
    spectrum = np.abs(np.fft.rfft(audio * np.hanning(640))) ** 2
    energy = np.log1p(spectrum[:, 28:81].sum(axis=1))
    shifts = range(-8, 9)
    rs = [np.corrcoef(energy[8:-8], np.roll(opening, -s)[8:-8])[0, 1] for s in shifts]
    result = {
        "clip": name,
        "n": len(gap),
        "r0": round(rs[8], 3),
        "best_shift": int(np.argmax(rs) - 8),
    }
    if "vowels" in name:
        labels = list(
            csv.DictReader(
                (sera / "Tools/NalaLipSyncLab/VowelLab" / (name + "-anchors.csv")).open(
                    encoding="utf-8-sig"
                )
            )
        )
        widths = {
            k: [at(float(r["nucleus_s"])) for r in labels if r["class"] == k]
            for k in ("rounded", "unrounded")
        }
        result["rounding"] = round(
            (1 - np.mean(widths["rounded"]) / np.mean(widths["unrounded"])) * 100, 2
        )
        result["vowels"] = {
            r.get("word") or r["syllable"]: [
                round(at(float(r["nucleus_s"])), 3),
                round(at(float(r["nucleus_s"]), gap), 3),
            ]
            for r in labels
        }
    else:
        result["bilabial"] = []
        for r in anchors:
            if (
                r["clip"].startswith(name + "-gpt")
                and r["rms_onset_s"]
                and float(r["confidence"]) >= 0.5
            ):
                t = float(r["rms_onset_s"])
                before = gap[math.ceil((t - 0.12) * 25) : math.floor(t * 25) + 1]
                after = gap[math.ceil(t * 25) : math.floor((t + 0.16) * 25) + 1]
                result["bilabial"].append(
                    [
                        r["syllable"],
                        round(t, 3),
                        round(min(before) * 100, 2),
                        round(max(after) * 100, 2),
                    ]
                )
    return result


for k in sys.argv[2:] or ["13", "11"]:
    with ThreadPoolExecutor(3) as pool:
        results = list(
            pool.map(calc, sorted(x.parent for x in (root / k).glob("*/ok")))
        )
    if not results:
        raise ValueError(f"No complete renders under {root / k}")
    print(
        k,
        "count",
        len(results),
        "frames",
        sum(r["n"] for r in results),
        "avg r",
        np.mean([r["r0"] for r in results]),
        "best shift",
        [r["best_shift"] for r in results],
    )
    for r in results[:3]:
        print(r["clip"], r.get("rounding"))
    pairs = sum([r.get("bilabial", []) for r in results], [])
    if len(pairs) != 13:
        raise ValueError("Expected 13 Korean labial anchors")
    close = np.array([x[2] for x in pairs])
    opened = np.array([x[3] for x in pairs])
    print(
        "closure",
        np.median(close),
        "open",
        np.median(opened),
        "closed<=4%",
        sum(close <= 4),
        "closed+reopen",
        sum((close <= 4) & (opened >= 8)),
        len(pairs),
        flush=True,
    )
    (root / (k + ".json")).write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8"
    )
