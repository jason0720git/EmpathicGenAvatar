"""Export chapter stills, review videos and a self-contained local bundle."""

from pathlib import Path
import json, sys, zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06h"))
from export import video

dest = Path("apps/web/public/face05/media/i")
dest.mkdir(parents=True, exist_ok=True)
shots = [
    (129, "처음이면 · 입술 닫힘"),
    (867, "지도를 먼저"),
    (1170, "첫 연결부"),
    (1304, "그분들이라면"),
    (1564, "놀람"),
    (1781, "고생 많았겠어요"),
    (2010, "공감"),
    (2340, "두 번째 연결부"),
    (2499, "두세 장만"),
    (2510, "고개 기울기"),
    (2525, "어깨 복귀"),
    (2969, "두 장이면 · 입술 닫힘"),
    (3221, "축하"),
    (3472, "마무리"),
]
modes = dict(compare="RL", final="L", first="RJ", refine="JL", base="R")


def bundle():
    page = Path("apps/web/public/face06i/index.html").read_text(encoding="utf8")
    page = page.replace("../face05/media/i/", "./").replace(
        "../face06h/index.html?v=compare", "?v=base"
    )
    archive = Path("artifacts/H05-06G.zip")
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("index.html", page)
        z.write(dest / "timing.js", "timing.js")
        for k in modes:
            for suffix in [".mp4"] + [f"-{i}.png" for i, l in shots]:
                z.write(dest / (k + suffix), k + suffix)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None


if __name__ == "__main__":
    (dest / "timing.js").write_text(
        "window.timeline=" + json.dumps(shots, ensure_ascii=False), encoding="utf8"
    )
    for name in sys.argv[1:]:
        if name == "bundle":
            bundle()
        else:
            video(name, modes[name], directory=dest, shots=shots, crf=9)
