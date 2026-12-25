import numpy as np
from plan import choose, intent, apex, retime


def item(t, k, f, s):
    return dict(at=t, clip=k, family=f, utility=s)


def test_sparse_selection_and_fallback():
    assert not choose([])
    a = item(90, "a", "point", 0.4)
    b = item(100, "b", "show", 1)
    c = item(710, "b", "palm", 0.5)
    d = item(731, "c", "show", 0.4)
    e = item(810, "d", "heart", 0.99)
    assert choose([a, b, c, d, e]) == [b, e]


def test_budget():
    assert len(choose([item(700 * i, i, i, 1) for i in range(15)])) == 4


def test_no_unrelated_motion():
    assert intent("그런 일이 있었군요.") is None
    assert intent("지도를 먼저 보여줄까요?")[2] == "present"


def test_first_arrival():
    h = np.zeros((117, 4))
    h[:, 2] = 400
    h[30:75, 2] = 260
    assert 30 <= apex(h) <= 36


def test_no_reversal_on_integer_grid():
    assert retime(list(range(117)), np.arange(117)) == list(range(117))


def test_reject_lingering_hand_and_occlusion(tmp_path, monkeypatch):
    import plan

    monkeypatch.setattr(plan, "p", tmp_path)
    rule = plan.intent("지도를 먼저")

    def candidate(end, top):
        h = np.full((117, 4), [0, 160, 400, 400])
        h[43:end] = [1, 160, 254, top]
        np.savetxt(tmp_path / "clip.hand", h)
        return plan.event(
            3, "clip", rule, [("먼", 2, 1), ("저", 2.12, 1)], np.ones(117)
        )

    assert candidate(74, 190)
    assert not candidate(117, 190)
    assert not candidate(74, 140)
