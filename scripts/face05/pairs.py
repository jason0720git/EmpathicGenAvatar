import subprocess, shutil, json, wave
from jobs import guard, base, dest, old, assets, short
import imageio_ffmpeg
from measure5 import run

web = base / "apps/web/public/face05/media"


def main():
    guard()
    web.mkdir(exist_ok=True, parents=True)
    for s in ["K01", "K04", "K06"]:
        shutil.copyfile(assets / f"call-{s}.png", web / f"{s}.png")
    for s, k in [("old", "sad1"), ("K04", "sad1"), ("K01", "sad1"), ("K06", "sad1")] + [
        ("K04", k) for k in short + ["long"] if k != "sad1"
    ]:
        name = s + "-" + k
        a = old / "sad1-fit" if s == "old" else dest / (name + "-base")
        b = dest / (name + ("-fix" if s == "old" else "-ramp"))
        import time

        for _ in range(100):
            if (b / "ok.json").exists() and (
                b / ("1219.jpg" if k == "long" else "166.jpg")
            ).exists():
                break
            time.sleep(2)
        aa, bb = [json.loads((p / "ok.json").read_bytes()) for p in (a, b)]
        assert all(aa[t] == bb[t] for t in ("sha", "plan", "portrait"))
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error"]
        for p in (a, b):
            cmd += ["-framerate", "25", "-i", str(p / "%d.jpg")]
        subprocess.run(
            cmd
            + [
                "-i",
                str(old / (k + "-pair.wav")),
                "-filter_complex",
                "[0:v]scale=512:640,setsar=1[a];[1:v]scale=512:640,setsar=1[b];[a][b]hstack=inputs=2[v]",
                "-map",
                "[v]",
                "-map",
                "2:a",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "veryfast",
                "-crf",
                "15",
                "-movflags",
                "+faststart",
                str(web / (name + ".mp4")),
            ],
            check=True,
        )
        run([a.name, b.name])


if __name__ == "__main__":
    main()
