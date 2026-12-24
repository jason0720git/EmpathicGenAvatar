import numpy as np
from quiet import cues


def test_bilabial_precedes_vowel():
    close, rounding, aperture = cues([[("모", 0.4, 1), ("파", 1.0, 0.8)]], 117)
    assert close[8] > 0.98 and close[23] > 0.98
    assert rounding.argmax() == 10 and aperture.argmax() == 25
    assert close[11] < 0.01 and np.max(close) <= 1


def test_missing_or_low_confidence():
    assert not np.any(cues([[("바", 0.24, 0.00001)], []], 234))


def test_segment_offset():
    close, *_ = cues([[], [("바", 0.4, 1)]], 234)
    assert close.argmax() == 125
