from export import out, cv2, Path
import zipfile

target = Path("artifacts/H05-neutral.zip")
with zipfile.ZipFile(target, "w") as z:
    html = (
        Path("apps/web/public/face06e/index.html")
        .read_text(encoding="utf-8")
        .replace("../face05/media/e/", "./")
        .replace('<a href="../face06d/index.html">이전 교차 더빙</a>', "")
        .replace(
            "history.replaceState(null,'','?v='+key)",
            "if(location.protocol!='file:')history.replaceState(null,'','?v='+key)",
        )
    )
    z.writestr("index.html", html)
    for name, count in [
        ("long", 1170),
        ("source", 117),
        ("control", 234),
        ("final", 351),
        ("trial", 351),
        ("tune", 351),
    ] + [
        (s + "-" + m, 117)
        for s in ["sad1", "joy1", "doubt1"]
        for m in ["final", "trial", "tune"]
    ]:
        f = out / (name + ".mp4")
        c = cv2.VideoCapture(str(f))
        assert c.get(5) == 25 and c.get(7) == count, (name, c.get(7))
        c.release()
        z.write(f, f.name)
        shots = list(out.glob(name + "-*.png"))
        assert len(shots) == (
            8 if "-" in name else 4 if name in ("long", "source", "control") else 0
        )
        for pic in shots:
            assert cv2.imread(str(pic)) is not None
            z.write(pic, pic.name)
with zipfile.ZipFile(target) as z:
    assert z.testzip() is None
    print(len(z.namelist()))
