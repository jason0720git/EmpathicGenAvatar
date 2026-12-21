import numpy as np
from study import schedule, smooth_path, stream


def test_future_audio_cannot_change_past():
    a = np.zeros((130, 640))
    a[40:49] = 900
    b = a.copy()
    b[49:] = 900
    for lag in [0, 3, 6, 10]:
        for pad in [0, 8]:
            assert smooth_path(a, lag, pad)[:49] == smooth_path(b, lag, pad)[:49]
    assert list(stream(a))[-1] == (41, 53, "keep")
    assert list(stream(b))[-1] == (41, 55, "cancel")
    assert list(stream(b, 6))[-1] == (47, 61, "cancel")


def test_no_jump_back():
    a = np.zeros((130, 640))
    a[40:] = 900
    for lag in [0, 3, 6, 10]:
        p = schedule(len(a), stream(a, lag), "wait")
        assert min(np.diff(p)) >= 0
        assert p[-1] == (41 + lag if lag < 6 else 85)
    assert list(stream(a * 0))[-1] == (None, None, "none")
    assert smooth_path(a, 6, 8)[-1][1] == 1
