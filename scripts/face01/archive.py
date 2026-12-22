"""Portable report archive. Read the original checked-in data, never rebuild archived runs."""

import json
import re
import subprocess
import zipfile
from pathlib import Path

from probe import root


def version(path, rev, name):
    return subprocess.check_output(["git", "-C", str(path), "show", rev + ":" + name])


if __name__ == "__main__":
    dest = Path("apps/web/public/face01/media")
    dest.mkdir(exist_ok=True, parents=True)
    rev = "4b96d067fa1a"
    index = version(".", rev, "docs/research-queue.md")
    names = set(re.findall(r"\]\(([-a-zA-Z0-9_.]+\.md)\)", index.decode()))
    names.update(
        [
            "body-study.md",
            "sera-speech-replay-20261218.md",
            "sera-avatar-review-20261216.md",
        ]
    )
    with zipfile.ZipFile(dest / "archive-01-15.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("docs/research-queue.md", index)
        for name in sorted(names):
            if (Path("docs") / name).is_file():
                z.writestr("docs/" + name, version(".", rev, "docs/" + name))
        z.writestr(
            "ResearchHub/GenAva-Video.md",
            version("../ResearchHub", "087d4eedebbf", "프로젝트/GenAva-Video.md"),
        )
        z.writestr(
            "README.txt",
            "GenAva-Video 01-15. Open docs/research-queue.md. Reports only. Source revision "
            + rev
            + ". Raw media and weights remain on DEMO.",
        )
    with zipfile.ZipFile(dest / "face01-wav.zip", "w", zipfile.ZIP_DEFLATED) as z:
        cases = Path("scripts/face01/cases.json")
        z.write(cases, "cases.json")
        z.write("scripts/face01/labels.json", "labels.json")
        for k in json.loads(cases.read_bytes()):
            z.write(root / k / "source.wav", k + ".wav")
    for file in dest.glob("*.zip"):
        with zipfile.ZipFile(file) as z:
            assert z.testzip() is None
            print(file, len(z.namelist()))
