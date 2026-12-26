from join import pace
from bridge import bridge
import numpy as np, pytest


def test_whole_body_speed():
    z = np.zeros((117, 13))
    z[52:, 4] = 10
    t = pace(z, 42)
    assert t[0] == 0 and t[42] == 42 and t[-1] == 116
    assert np.all(np.diff(t) > 0) and (np.diff(t) < 0.7).any()


def test_speech_protected():
    with pytest.raises(ValueError):
        bridge(None, None, np.ones((8, 640)))


def test_seam_scope():
    a = np.full((6, 400, 320, 3), 15, np.uint8)
    b = np.full_like(a, 22)
    bridge(a, b, np.zeros((8, 640)))
    assert np.all(a[:-3] == 15) and np.all(b[3:] == 22)
    assert np.abs(int(a[-1, 20, 30, 0]) - int(b[0, 20, 30, 0])) <= 2
