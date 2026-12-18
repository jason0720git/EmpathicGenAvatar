"""Sample Unity at Ditto's 25 Hz PTS. Retain the exact matched image and raw controls."""
import argparse
import hashlib
import json
from pathlib import Path
import wave

import numpy as np
from scipy.signal import resample_poly


def write_wav(path, pcm, rate):
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, rate, 0, "NONE", ""))
        writer.writeframes(pcm.astype("<i2").tobytes())


def prepare(source, output):
    rows = [json.loads(line) for line in (source/"trace.jsonl").read_text().splitlines()]
    names = (source/"names.txt").read_text(encoding="utf-8-sig").splitlines()
    [path] = source.glob("*-playout.wav")
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        if (wav.getnchannels(), wav.getsampwidth(), rate % 25) != (1, 2, 0):
            raise ValueError("Expected mono PCM16 with integral samples per frame")
        original = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    cursor = np.array([r["sample"]-r["queue"] for r in rows])
    if np.any(np.diff(cursor)<0) or rows[-1]["sdk"] <= 0 or any(r["mode"] != 7 for r in rows):
        raise ValueError("Invalid speaker clock or missing SDK")
    # Ignore the first second of camera warmup, keep the pre-turn idle reference.
    step = rate//25
    start = max(0, cursor[0]+rate)
    n = (min(len(original), cursor[-1])-start)//step
    pcm = original[start:start+n*step]
    resampled = resample_poly(pcm.astype(float), 16000, rate).round().clip(-32768,32767).astype("<i2")
    assert len(resampled) == n*640
    output.mkdir(exist_ok=True, parents=True)
    write_wav(output/"original.wav", pcm, rate)
    write_wav(output/"speech.wav", resampled, 16000)
    targets = start + np.arange(n)*step
    indices = np.array([np.abs(cursor-t).argmin() for t in targets])
    error = (cursor[indices]-targets)*1000/rate
    if np.abs(error).max()>40:
        raise ValueError("Missing capture interval")
    frames = []
    for i, idx in enumerate(indices):
        row = rows[idx]
        if len(row["weights"]) != len(names):
            raise ValueError("Mesh layout changed")
        row.update(source_index=int(idx), time_ms=i*40, error_ms=error[i],
                   level=float(np.sqrt(np.mean((pcm[i*step:(i+1)*step]/32768.)**2))))
        frames.append(row)
    data = dict(rate=rate, start_sample=int(start), source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                pcm_sha256=hashlib.sha256(resampled.tobytes()).hexdigest(), names=names, frames=frames)
    (output/"clip.json").write_text(json.dumps(data, allow_nan=False), encoding="utf8")
    print(n, "frames, ms abs sync error p50/p95/max", np.percentile(np.abs(error),[50,95,100]))
    for turn in sorted({r["turn"] for r in frames}):
        group = [r for r in frames if r["turn"]==turn]
        print(turn, len(group), "active",sum(r["level"]>=.005 for r in group), "stances", sorted({r["stance"] for r in group}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    prepare(args.source, args.output)
