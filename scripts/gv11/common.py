"""Same calibrated portrait and PCM across conditions."""

import json
import sys
import wave

import cv2
import numpy as np
from mine import cases, root

sys.path.extend(["scripts", "scripts/gv08", "scripts/gv07"])
from gv08 import compose as previous
from gv08.compose import r


def layout():
    parts = []
    pcm = []
    offset = 0
    for key in cases:
        with wave.open(str(root / key / "voice.wav")) as f:
            raw = f.readframes(74400)
        assert len(raw) == 148800
        s = np.frombuffer(raw, "<i2").astype(float)
        level = np.sqrt(np.mean(np.pad(s, (0, 480)).reshape(117, 640) ** 2, axis=1))
        hot = np.flatnonzero(level > max(level) * 0.02)
        first = 0 if not parts else 17
        # Keep a longer pause for listening after a question. Never trim voiced samples.
        end = min(
            167,
            max(
                25 + int(hot[-1]) + (43 if key in ("ask", "check", "offer") else 19),
                112,
            ),
        )
        if key == "close":
            end = 167
        assert end > hot[-1] + 26
        pcm.append((bytes(32000) + raw + bytes(32960))[1280 * first : 1280 * end])
        parts.append(
            {
                "key": key,
                "offset": offset,
                "first": first,
                "end": end,
                "count": end - first,
                "voiced": [int(hot[0]) + 25 - first, int(hot[-1]) + 25 - first],
            }
        )
        offset += end - first
    with wave.open(str(root / "speech.wav"), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(b"".join(pcm))
    (root / "layout.json").write_text(json.dumps(parts))
    return parts


def cache_faces():
    for part in layout():
        key = part["key"]
        path = root / key / "faces.npy"
        if not path.exists():
            # Directly use the speech frames in the worker timebase.
            arr = np.stack(
                [
                    cv2.resize(
                        cv2.imread(str(root / key / f"{40 * i}.jpg")),
                        (512, 640),
                        interpolation=cv2.INTER_AREA,
                    )
                    for i in range(part["first"], part["end"])
                ]
            )
            np.save(path, arr)
        print(key, part["count"], flush=True)


yy, xx = np.mgrid[:640, :512]
mask = np.clip((0.98 - np.hypot(xx - 257, yy - 222) / 242) / 0.30, 0, 1).astype(
    "float32"
)


def portrait(img, face, anchor):
    img = cv2.resize(img, (432, 768))
    x, y, width, angle = r.assets["portrait"]
    ax, ay, aw, aa = anchor
    mat = cv2.getRotationMatrix2D(
        (512 * x, 640 * y), np.degrees(angle - aa), aw * 432 / (width * 512)
    )
    mat[:, 2] += [ax * 432 - 512 * x, ay * 768 - 640 * y]
    blend = cv2.warpAffine(mask, mat, (432, 240))[:, :, None]
    img[:240] = img[:240] * (1 - blend) + cv2.warpAffine(face, mat, (432, 240)) * blend
    return img


def baseline(part, clip):
    path = previous.path_for(clip)
    with wave.open(str(root / part["key"] / "voice.wav")) as f:
        raw = np.frombuffer(f.readframes(74400), "<i2").astype(float)
    level = np.sqrt(np.mean(np.pad(raw, (0, 480)).reshape(117, 640) ** 2, axis=1))
    frames, anchors, *_ = previous.schedule(
        list(r.read_frames(path)), r.get_track(path), level
    )
    span = slice(part["first"], part["end"])
    return frames[span], anchors[span]


if __name__ == "__main__":
    cache_faces()
