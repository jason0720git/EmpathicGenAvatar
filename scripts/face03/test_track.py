import numpy as np
import pytest
from render import track


def test_mouth_and_blink_do_not_enter_layer():
    a = np.zeros((117, 61))
    a[:, :53] = np.random.default_rng(0).normal(size=(117, 53))
    a[:, 59:] = 1
    assert not track(a, 85, "fit").any()


def test_soft_bounds_and_rest():
    a = np.random.default_rng(0).normal(size=(117, 61))
    x = track(a, 70, "fit")
    assert (np.abs(x) <= [3.8, 4, 2.2, 0.22, 0.14]).all()
    assert not x[0].any() and not x[84:].any()
    assert x[30:60].any()
    assert not track(a, 70, "control").any()


@pytest.mark.parametrize("bad", [np.full((117, 61), np.nan), np.zeros((116, 61))])
def test_invalid_tracks(bad):
    with pytest.raises(ValueError):
        track(bad, 60, "fit")
