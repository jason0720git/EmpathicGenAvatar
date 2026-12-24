"""⑥-E worker adapter for the ⑥-D chunk runner. Preserve ⑥-C eyes/smile."""

from pathlib import Path
import json
from alignment import cues

p = Path("/tmp/f06g")


def moderate(track, s, m):
    assert s == "long" and m == "body"
    anchors = json.loads((p / "anchors.json").read_text())
    plan = json.loads((p / "plan.json").read_text())
    close, _, _ = cues([anchors[k] for k, _, _ in plan], len(track))
    for i, k in track.items():
        k["vad_alpha"] *= float(1 - 0.62 * close[i])
        k["delta_exp"].reshape(21, 3)[20, 1] *= 1 - 0.5 * close[i]
    return track
