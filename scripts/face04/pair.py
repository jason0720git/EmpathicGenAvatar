import os, sys, subprocess, wave, time, shutil
import imageio_ffmpeg, cv2
import numpy as np
from stream import guard, base, dest, short

sys.path.insert(0, str(base / "scripts/face01"))
from measure import detector, features

web = base / "apps/web/public/face04/media"


def run(keys):
    guard()
    os.chdir(base)
    web.mkdir(exist_ok=True, parents=True)
    assets = base / "apps/api/app/assets"
    for k in ("K01", "K02", "K04", "K06", "K07"):
        shutil.copyfile(assets / f"keep-{k}.png", web / f"{k}.png")
    shutil.copyfile(assets / "sera-k04-neutral.png", web / "neutral.png")
    with detector() as model:
        for k in keys:
            wav = dest / (k + "-pair.wav")
            with wave.open(str(dest / (k + ".wav"))) as w:
                pcm = w.readframes(w.getnframes())
            n = len(pcm) // 1280 + 50
            with wave.open(str(wav), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes(32000) + pcm + bytes(32000))
            for m in ["control", "fit"] + (["original"] if k in short[:2] else []):
                f = dest / (k + "-" + m)
                deadline = time.time() + 600
                while not (f / "ok.json").exists() or not (f / f"{n-1}.jpg").exists():
                    if time.time() > deadline:
                        raise TimeoutError(f)
                    time.sleep(2)
                a = np.array(
                    [features(model, cv2.imread(str(f / f"{i}.jpg"))) for i in range(n)]
                )
                np.save(dest / (f.name + ".npy"), a)
                print(f.name, n, np.round(a.mean(0)[[0, 7, 8, 17]], 3), flush=True)
                if m == "control":
                    continue
                orig = m == "original"
                left, right = ("original", "control") if orig else ("control", "fit")
                scale = "scale=-2:640,crop=512:640" if orig else "scale=512:640"
                cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y"]
                for s in (left, right):
                    cmd += [
                        "-framerate",
                        "25",
                        "-i",
                        str(dest / (k + "-" + s) / "%d.jpg"),
                    ]
                subprocess.run(
                    cmd
                    + [
                        "-i",
                        str(wav),
                        "-filter_complex",
                        f"[0:v]{scale},setsar=1[a];[1:v]scale=512:640,setsar=1[b];[a][b]hstack=inputs=2[v]",
                        "-map",
                        "[v]",
                        "-map",
                        "2:a",
                        "-pix_fmt",
                        "yuv420p",
                        "-preset",
                        "veryfast",
                        "-crf",
                        "16",
                        "-movflags",
                        "+faststart",
                        str(web / (k + ("-source" if orig else "") + ".mp4")),
                    ],
                    check=True,
                )


if __name__ == "__main__":
    run(sys.argv[1:] or short + ["long"])
