from pathlib import Path
import subprocess, json, wave, sys, hashlib
import numpy as np, cv2, mediapipe as mp
from imageio_ffmpeg import get_ffmpeg_exe

p = Path("artifacts/face06d")
web = Path("apps/web/public/face05/media/d")
web.mkdir(parents=True, exist_ok=True)
v = mp.tasks.vision
det = v.FaceLandmarker.create_from_options(
    v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path="models/perception/face_landmarker.task"
        ),
        output_face_blendshapes=True,
    )
)


def measures(a):
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=a.copy()))
    b = np.array([(pt.x * 320, pt.y * 400) for pt in r.face_landmarks[0]])
    vals = {z.category_name: z.score for z in r.face_blendshapes[0]}
    return [
        np.linalg.norm(b[13] - b[14]),
        (vals["mouthSmileLeft"] + vals["mouthSmileRight"]) / 2,
        b[1, 1] - b[[33, 263], 1].mean(),
        b[468, 0] - b[[33, 133], 0].mean(),
        vals["browInnerUp"],
    ]


def ff(*args, data=None):
    return subprocess.check_output(
        [get_ffmpeg_exe(), "-loglevel", "error", "-y", *map(str, args)], input=data
    )


def save(s, m, a):
    dst = web / f"{s}-{m}.mp4"
    ff(
        "-f",
        "rawvideo",
        "-s",
        f"{a.shape[2]}x400",
        "-pix_fmt",
        "rgb24",
        "-r",
        25,
        "-i",
        "-",
        "-i",
        p / (s + ".wav"),
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        14,
        "-preset",
        "veryfast",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        dst,
        data=a.tobytes(),
    )
    for i in [12, 43, 78, 110]:
        cv2.imwrite(str(web / f"{s}-{m}-{i}.png"), a[i, :, :, ::-1])
    return hashlib.sha256(
        ff("-i", dst, "-map", "0:a", "-c", "copy", "-f", "adts", "-")
    ).hexdigest()


for s in sys.argv[1:] or ["sad1", "joy1", "doubt1"]:
    src = "sad1" if s == "joy1" else "joy1"
    group = {
        "src": np.frombuffer(
            ff("-i", p / f"Long-{src}.mp4", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"),
            np.uint8,
        ).reshape(117, 400, 320, 3)
    }
    with wave.open(str(p / (s + ".wav"))) as w:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(w.readframes(74880), np.int16)
                .astype(float)
                .reshape(117, 640)
                ** 2,
                axis=1,
            )
        )
    hashes = set()
    for m in ["src", "rel", "abs", "rig", "fast", "clean", "soft"]:
        prefix = p / f"{s}-{m}"
        if m != "src":
            if not prefix.with_suffix(".npy").exists():
                raise FileNotFoundError(prefix)
            group[m] = np.load(prefix.with_suffix(".npy"))
        a = group[m]
        hashes.add(save(s, m, a))
        f = p / f"{s}-{m}.csv"
        np.savetxt(f, [measures(frame) for frame in a])
        x = np.loadtxt(f)
        if m == "src":
            ref = x

        cor = [
            np.corrcoef(rms[8:-8], x[8 + i : 109 + i, 0])[0, 1] for i in range(-8, 9)
        ]
        print(
            s,
            m,
            np.round(
                [
                    cor[8],
                    np.argmax(cor) - 8,
                    max(cor),
                    np.corrcoef(ref[:, 0], x[:, 0])[0, 1],
                    np.median(x[-12:, 0]),
                    x[:, 1].mean(),
                    *np.max(abs(x[:, 2:] - ref[:, 2:]), axis=0),
                ],
                3,
            ),
            flush=True,
        )
    hashes.add(save(s, "all", np.concatenate(list(group.values()), axis=2)))
    if "soft" in group:
        for m in ("pair", "final", "compare", "release"):
            keys = (
                ["rel", "fast", "clean"]
                if m == "compare"
                else (
                    ["src", "clean", "soft"]
                    if m == "release"
                    else ["src", "rel", "soft"]
                )
            )
            frames = np.concatenate([group[k] for k in keys], axis=2)
            if m in ("final", "release"):
                frames = np.concatenate([frames[2:], frames[[-1] * 2]])
            hashes.add(save(s, m, frames))
    assert len(hashes) == 1
