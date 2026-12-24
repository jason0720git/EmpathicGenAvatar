"""Show all six unvoiced LongCat attempts without changing their speed."""

from export import media, title, out, Path


def bank():
    names = [
        "G00   자료 안내",
        "G01   다짐",
        "G02   보류",
        "G03   놀람",
        "G04   예비",
        "G05   예비",
    ]
    sources = [Path("artifacts/face06c") / f"G{i:02d}.mp4" for i in range(6)]
    filters = [
        f"[{i}:v]scale=240:300,pad=240:338:0:38:0x102a31,{title(name,12,8,16)}[s{i}]"
        for i, name in enumerate(names)
    ]
    filters.append(
        "".join(f"[s{i}]" for i in range(6))
        + "xstack=inputs=6:layout=0_0|240_0|480_0|0_338|240_338|480_338[v]"
    )
    media.ff(
        *[a for f in sources for a in ("-i", f)],
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[v]",
        "-an",
        "-crf",
        15,
        "-movflags",
        "faststart",
        out / "bank.mp4",
    )
    media.stills("bank", [21, 43, 58, 79])


if __name__ == "__main__":
    bank()
