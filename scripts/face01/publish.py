"""Export local previews and a checksum manifest. No raw media is tracked."""

import hashlib
import json
import shutil
import wave
from pathlib import Path

from probe import root

here = Path("scripts/face01")
dest = Path("apps/web/public/face01/media")


def put(src, name):
    assert src.stat().st_size > 1000
    shutil.copyfile(src, dest / name)
    return hashlib.sha256(src.read_bytes()).hexdigest()


def publish():
    dest.mkdir(exist_ok=True, parents=True)
    labels = json.loads((here / "labels.json").read_bytes())
    cases = json.loads((here / "cases.json").read_bytes())
    put(root / "sweep.mp4", "sweep.mp4")
    hashes = {}
    rows = []
    for k, (text, stance, exp, _) in cases.items():
        with wave.open(str(root / k / "source.wav")) as w:
            assert w.getnchannels() == 1
            duration = round(w.getnframes() / w.getframerate(), 2)
        hashes[k] = put(root / k / "source.wav", k + ".wav")
        put(root / k / "portrait.mp4", k + ".mp4")
        plain = root / (k + "_plain") / "portrait.mp4"
        if plain.exists():
            put(plain, k + "_plain.mp4")
        rows.append(
            {
                "id": k,
                "label": labels[k[:-1]],
                "text": text,
                "stance": stance,
                "expression": exp,
                "duration": duration,
                "plain": plain.exists(),
            }
        )
    assert len(set(hashes.values())) == len(cases) == 36
    for k in json.loads((root / "targets.json").read_bytes()):
        put(root / "probe" / (k + ".jpg"), k + ".jpg")
    (dest / "index.json").write_text(
        json.dumps(
            {"rows": rows, "controls": json.loads((root / "summary.json").read_bytes())}
        )
    )
    (root / "hashes.json").write_text(json.dumps(hashes))


if __name__ == "__main__":
    publish()
