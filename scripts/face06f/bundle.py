from media import out, keys, cv2, Path, zipfile

zpath = Path("artifacts/H05-06D.zip")
with zipfile.ZipFile(zpath, "w") as z:
    html = (
        Path("apps/web/public/face06f/index.html")
        .read_text(encoding="utf-8")
        .replace("../face05/media/f/", "./")
        .replace('<a href="../face06e/index.html">⑥-C 동기 비교</a>', "")
    )
    z.writestr("index.html", html)
    for name, n in (
        [("minute", 1521), ("long-final", 1170), ("long-soft", 1170), ("reel", 1170)]
        + [(k, 351) for k in ("final", "trial", "models")]
        + [(s + "-" + k, 117) for s in keys for k in ("final", "trial", "models")]
    ):
        f = out / (name + ".mp4")
        c = cv2.VideoCapture(str(f))
        assert c.get(7) == n and c.get(5) == 25
        c.release()
        z.write(f, f.name)
        for i in {
            1521: [925, 1180, 1300, 1430],
            1170: [14, 172, 252, 395, 597, 715, 835, 925, 1070],
            351: [20, 43, 123, 160, 260, 312],
            117: [6, 20, 26, 43, 59, 78, 101],
        }[n]:
            pic = out / f"{name}-{i}.png"
            assert cv2.imread(str(pic)) is not None
            z.write(pic, pic.name)
with zipfile.ZipFile(zpath) as z:
    assert z.testzip() is None
    print(len(z.namelist()))
