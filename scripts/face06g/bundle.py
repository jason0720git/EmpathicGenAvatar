from pathlib import Path
from zipfile import ZipFile
import cv2
from export import out

with ZipFile("artifacts/H05-06E.zip", "w") as z:
    html = Path("apps/web/public/face06g/index.html").read_text(encoding="utf8")
    z.writestr(
        "index.html",
        html.replace("../face05/media/g/", "./").replace(
            '<a href="../face06f/index.html">⑥-D 비교</a>', ""
        ),
    )
    for name in (
        "review",
        "compare",
        "head",
        "gesture",
        "methods",
        "solo",
        "relief",
        "range",
        "bank",
    ):
        f = out / (name + ".mp4")
        cap = cv2.VideoCapture(str(f))
        n = {"bank": 117, "relief": 180, "range": 180}.get(name, 1170)
        assert cap.get(7) == n and cap.get(5) == 25
        cap.release()
        z.write(f, f.name)
        pics = list(out.glob(name + "-*.png"))
        assert len(pics) == {"bank": 4, "relief": 6, "range": 6, "head": 6}.get(
            name, 11
        )
        for pic in pics:
            assert cv2.imread(str(pic)) is not None
            z.write(pic, pic.name)
with ZipFile("artifacts/H05-06E.zip") as z:
    assert not z.testzip()
    print(len(z.namelist()))
