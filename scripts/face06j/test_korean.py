import numpy as np
from korean import trajectory, feedback, lip_gate, blink


def test_viseme_axes_and_quiet():
    a = np.tile([-0.08, 0.08], 320 * 117)
    beats = [
        dict(anchors=[("마", 0.48, 1), ("이", 1.0, 1), ("우", 1.6, 1), ("밥", 2.0, 1)])
    ]
    y, s, _ = trajectory(a, beats)
    assert s[10] == 1 and y[12, 0] > 0 and y[25, 0] < 0 and y[25, 1] > 0
    assert y[40, 1] < 0 and s[52:56].max() > 0.6
    assert not trajectory(a * 0, beats)[0].any()
    assert not trajectory(a, [dict(anchors=[])])[1].any()


def test_smile_and_lids_do_not_reset():
    d = {"exp": np.ones((1, 63), "f")}
    src = {"exp": np.zeros((1, 63), "f")}
    m = lip_gate(d, src, 0)["exp"].reshape(21, 3)
    assert m[[1, 2, 3, 7, 11, 13, 15, 16]].min() == 1
    assert not m[[6, 12, 14, 17, 19, 20]].any()


def test_feedback_respects_closure():
    a = np.tile([-0.1, 0.1], 320 * 117)
    x = np.zeros((117, 2))
    assert not feedback(x, a, x, np.ones(117)).any()
    assert np.isclose(np.max(feedback(x, a, x, np.zeros(117))), 2.1)


def test_blink_only_changes_eye_channels():
    src = np.ones((300, 13)) * 0.4
    src[10, 5] = 0.01
    data = [{"exp": np.zeros((1, 63))} for _ in src]
    data[10]["exp"][:] = 0.01
    track = {i: {"delta_exp": np.zeros((1, 63))} for i in range(len(src))}
    blink(track, data, src)
    d = np.stack([v["delta_exp"].reshape(21, 3) for v in track.values()])
    assert d[:, 13].max() > 0 and not d[:, [14, 17, 19, 20]].any()
