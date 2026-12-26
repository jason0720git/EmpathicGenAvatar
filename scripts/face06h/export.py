"""Assemble two-channel comparisons on a single video clock. Never publish source media."""

import sys, cv2, numpy as np, subprocess, json, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06f"))
from media import ff, title, pcm, offset, audio, get_ffmpeg_exe

p = Path("artifacts/face06h")
out = Path("apps/web/public/face05/media/h")
out.mkdir(exist_ok=True, parents=True)


def video(
    name,
    cols,
    count=3,
    directory=out,
    shots=None,
    crf=14,
    source_dir=p,
    extra_labels=None,
):
    labels = {
        "E": "⑥-E 방식",
        "F": "⑥-F 1차",
        "R": "⑥-F 재보정",
        "T": "고개만 보정",
        "J": "⑥-G 1차",
        "K": "⑥-G 속도",
        "L": "⑥-G 2차",
    }
    labels.update(extra_labels or {})
    w = len(cols) * 320
    vf = ",".join(
        [f"pad={w}:450:0:50:0x102a31"]
        + [
            title(labels[k], j * 320 + 20, 13, 19, "0x8be7d3" if k != "E" else "white")
            for j, k in enumerate(cols)
        ]
    )
    dst = directory / f"{name}.mp4"
    with subprocess.Popen(
        [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-s",
            f"{w}x400",
            "-pix_fmt",
            "rgb24",
            "-framerate",
            "25",
            "-i",
            "-",
            "-i",
            str(source_dir / "both.wav"),
            "-t",
            str(46.8 * count),
            "-vf",
            vf,
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(crf),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "faststart",
            str(dst),
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        for j in range(count):
            data = [
                np.load(source_dir / f"{key}{j}.npy", mmap_mode="r") for key in cols
            ]
            assert all(x.shape == (1170, 400, 320, 3) for x in data)
            for rows in zip(*data):
                proc.stdin.write(np.hstack(rows).tobytes())
        proc.stdin.close()
        assert not proc.wait()
    cap = cv2.VideoCapture(str(dst))
    assert cap.get(7) == 1170 * count and cap.get(5) == 25
    actual = audio(dst)
    source = pcm(source_dir / "both.wav")
    for i in range(count * 10):
        k = slice(i * 74880, (i + 1) * 74880)
        assert abs(offset(actual[k], source[k])) < 1
    for i, _ in (timeline() if shots is None else shots):
        if i >= count * 1170:
            continue
        cap.set(1, i)
        ok, img = cap.read()
        assert ok and cv2.imwrite(str(directory / f"{name}-{i}.png"), img)
    cap.release()


def timeline():
    cues = json.loads((p / "F.json").read_bytes())["cues"]
    ids = {
        74: "첫 경청",
        168: "긴장에 대한 답변",
        655: "지도 소개 직전",
        1170: "첫 구간 연결",
        1258: "시선 복귀",
        1982: "공감하는 표정",
        2676: "사진에 대한 설명",
        3178: "축하 직전 숙임",
        3275: "손을 내린 뒤",
        3420: "마무리",
    }
    for e in cues.values():
        ids[e["at"]] = "손짓 · " + e["focus"].replace("많은곳", "많은 곳").replace(
            "장만", "두세 장만"
        )
    return sorted(ids.items())


def bundle():
    (out / "timing.js").write_text(
        "window.timeline=" + json.dumps(timeline(), ensure_ascii=False), encoding="utf8"
    )
    page = (
        Path("apps/web/public/face06h/index.html")
        .read_text(encoding="utf8")
        .replace("../face05/media/h/", "./")
        .replace("timing.js?v=full2", "timing.js")
        .replace("../face06g/index.html?v=review", "original.mp4")
    )
    archive = p.parent / "H05-06F.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("index.html", page)
        z.write(out / "timing.js", "timing.js")
        import shutil

        for i in range(0, 45, 5):
            path = p / f"grid{i}.jpg"
            shutil.copy(path, out / path.name)
            z.write(path, path.name)
        z.write(out.parent / "g/review.mp4", "original.mp4")
        for name in ("base", "compare", "final", "pose", "refine"):
            dst = out / f"{name}.mp4"
            z.write(dst, dst.name)
            for i, _ in timeline():
                pic = out / f"{name}-{i}.png"
                assert cv2.imread(str(pic)) is not None
                z.write(pic, pic.name)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        print(len(z.namelist()))


if __name__ == "__main__":
    for t in sys.argv[1:]:
        if t == "bundle":
            bundle()
        else:
            video(
                t,
                {
                    "compare": "ER",
                    "base": "E",
                    "pose": "ET",
                    "final": "R",
                    "refine": "FR",
                }[t],
            )
