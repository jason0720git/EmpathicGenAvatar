"""Calibration only. A fixed portrait silhouette and one gv08 arm take, not a gesture predictor."""

import json
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

sys.path.append("scripts/gv07")
from render import assets, encoder, read_frames

root = Path("artifacts/gv15")


def masks():
    y, x = np.mgrid[:768, :432]
    # Exclude the crown, jaw edge, opposite shoulder, belt centre, knees and shoes.
    arm = (
        np.clip((y - 143) / 35, 0, 1)
        * np.clip((455 - y) / 19, 0, 1)
        * np.clip((249 - x) / 18, 0, 1)
    )
    arm *= np.clip((np.maximum(y - 203, 181 - x)) / 14, 0, 1)
    face = np.clip((1 - np.hypot((x - 217) / 38, (y - 81) / 44)) / 0.24, 0, 1)
    return arm[:, :, None], face[:148, :, None]


def render():
    base = cv2.resize(
        cv2.imread("apps/web/public/sera-body/sera.png"),
        (432, 768),
        interpolation=cv2.INTER_AREA,
    )
    arm, face = masks()
    frames = list(read_frames(Path("artifacts/gv08/joy/A.mp4")))
    assert len(frames) == 167
    ax, ay, aw, aa = assets["master"]
    x, y, w, a = assets["portrait"]
    mat = cv2.getRotationMatrix2D(
        (512 * x, 640 * y), np.degrees(a - aa), aw * 432 / (w * 512)
    )
    mat[:, 2] += [ax * 432 - 512 * x, ay * 768 - 640 * y]
    for k in json.loads(Path("scripts/gv15/cases.json").read_bytes()):
        p = root / k
        with wave.open(str(p / "voice.wav")) as f:
            raw = f.readframes(74400)
        with wave.open(str(p / "sync.wav"), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes(bytes(32000) + raw + bytes(32960))
        rms = np.pad(np.frombuffer(raw, "<i2").astype(float), (0, 480)).reshape(-1, 640)
        energy = gaussian_filter1d(np.mean(rms * rms, axis=1), 4)
        peak = 25 + int(
            np.argmax(energy * np.exp(-0.5 * ((np.arange(117) - 42) / 20) ** 2))
        )
        peak = int(np.clip(peak, 52, 83))
        enc = encoder(p / "locked.mp4", 432, 768, p / "sync.wav")
        for i in range(167):
            j = int(np.clip(i - peak + 60, 0, 166))
            img = (base * (1 - arm) + frames[j] * arm).astype("uint8")
            src = cv2.resize(
                cv2.imread(str(p / f"{40 * i}.jpg")),
                (512, 640),
                interpolation=cv2.INTER_AREA,
            )
            img[:148] = (
                img[:148] * (1 - face) + cv2.warpAffine(src, mat, (432, 148)) * face
            )
            enc.stdin.write(img.tobytes())
        enc.stdin.close()
        assert enc.wait() == 0
        print(k, peak, flush=True)


if __name__ == "__main__":
    render()
