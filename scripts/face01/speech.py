"""Build shoulder-up speech pairs; 1 s lead and 1.03 s tail from the worker."""

import json
import subprocess
import wave

import cv2
import imageio_ffmpeg
import numpy as np
from measure import detector, features
from probe import root


def export(folder, model):
    wav = folder / "aligned.wav"
    with wave.open(str(folder / "voice.wav")) as f:
        pcm = f.readframes(74400)
    assert len(pcm) == 148800
    with wave.open(str(wav), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(bytes(32000) + pcm + bytes(32960))
    out = folder / "portrait.mp4"
    if not out.exists():
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-y",
                "-framerate",
                "25",
                "-i",
                str(folder / "frames" / "%d.jpg"),
                "-i",
                str(wav),
                "-vf",
                "scale=512:640,crop=512:544:0:0",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-c:a",
                "aac",
                str(out),
            ],
            check=True,
            cwd=None,
        )
    cap = cv2.VideoCapture(str(out))
    assert cap.get(7) == 167
    vals = []
    for i in range(167):
        ok, f = cap.read()
        assert ok
        if 25 <= i < 141 and i % 3 == 0:
            vals.append(features(model, f))
    cap.release()
    return np.array(vals)


if __name__ == "__main__":
    data = {}
    with detector() as model:
        for p in sorted(root.glob("*/ok.json")):
            key = p.parent.name
            frames = p.parent / "frames"
            frames.mkdir(exist_ok=True)
            for i in range(167):
                dst = frames / f"{i}.jpg"
                if not dst.exists():
                    dst.hardlink_to(p.parent / f"{i * 40}.jpg")
            data[key] = export(p.parent, model)
            print(key, flush=True)
    np.savez(root / "speech.npz", **data)
    report = {}
    for k, v in data.items():
        if not k.endswith("_plain"):
            continue
        base = k[:-6]
        assert (root / k / "voice.wav").read_bytes() == (
            root / base / "voice.wav"
        ).read_bytes()
        delta = data[base] - v
        report[base] = {
            "mean": delta.mean(0).round(4).tolist(),
            "jawMAE": round(float(abs(delta[:, -1]).mean()), 4),
        }
    (root / "pairs.json").write_text(json.dumps(report))
