import json
from pathlib import Path

from probe import channels, design, limits
from sweep import order


def test_isolated_inputs():
    rows = design()
    assert len(rows) == 234 and len(channels) == 17
    for mode in ("classic", "cog"):
        assert rows[mode + "-return"] == rows[mode + "-zero"]
        for k in channels:
            for i in (4, 8):
                assert len(rows[f"{mode}-{k}_{i}"]) == 2
            if k in limits:
                assert f"{mode}-{k}_-8" in rows


def test_sweep_has_rest_and_no_unknown_command():
    names = list(order())
    assert len(names) == 300
    assert not set(names) - design().keys()
    assert names[0] == names[-1] == "cog-zero"


def test_same_text_and_separate_prompts():
    cases = json.loads(Path("scripts/face01/cases.json").read_bytes())
    labels = json.loads(Path("scripts/face01/labels.json").read_bytes())
    assert len(cases) == 36 and len(labels) == 12
    assert len({cases[k + "0"][0] for k in labels}) == 1
    assert len({cases[k + i][0] for k in labels for i in "12"}) == 24
