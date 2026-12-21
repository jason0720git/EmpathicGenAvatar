import wave

import numpy as np
import run
from cycle import feedback


def test_feedback():
    row = {"early": [0, 105], "boundary": [70, 80], "late": [8, 8], "peak": 4, "shoeRange": [3]}
    result = feedback([row, row, dict(row, late=[1, 10]), row, row])
    assert result["decision"] == "hold" and len(result["flags"]) == 2


def test_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "root", tmp_path)
    monkeypatch.setattr(run, "read", lambda k: np.full(74400, 1000.0))
    parts = run.layout()
    with wave.open(str(tmp_path / "channels.wav")) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 640, 2)
    assert len(data) == 1036
    assert np.all(data[38] > 0)
    for i, cut in run.cuts.items():
        t = parts[i]["offset"] + cut
        assert np.all(data[t] > 0)
        assert not data[t + 5, :, 0].any()
        assert data[t + 5, :, 1].all()
