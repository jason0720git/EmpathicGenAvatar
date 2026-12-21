"""Routing, timing and regression guards. No model downloads."""

import json

import numpy as np
from contact import ease
from mine import cases, here
from policy import route

bank = json.loads((here / "bank.json").read_bytes())


def test_context():
    for t in (
        "잘하셨어요. 그런데 괜찮아요?",
        "축하하지 않겠습니다",
        "‘잘하셨어요’",
        "먼저가 아니에요",
        "오늘은 화요일입니다.",
    ):
        assert route(t, bank, [])["lane"] == "A"
    for t, k in [
        ("한쪽은 빠르고 다른 하나는 조용합니다.", "compare"),
        ("예를 들어 보겠습니다.", "explain"),
        ("어떤 방법을 원하세요?", "question"),
        ("저랑 같이 해 볼까요?", "offer"),
        ("정말 잘하셨어요.", "praise"),
        ("고생하셨습니다.", "comfort"),
    ]:
        assert route(t, bank, [])["intent"] == k


def test_repetition():
    for line in ["첫 문장입니다.", "어떤 방법을 원하세요?", "정말 잘하셨어요."]:
        history = []
        for _ in range(40):
            pick = route(line, bank, history)
            assert pick["new"] not in [v["new"] for v in history[-3:]]
            history.append(pick)


def test_easing():
    assert (ease(np.array([-1.0, 0.0, 0.5, 1.0, 2.0])) == [0, 0, 0.5, 1, 1]).all()


def test_dialog():
    history = []
    for text, *_ in cases.values():
        history.append(route(text, bank, history))
    assert len({x["new"] for x in history}) == 12
    assert {x["lane"] for x in history} == {"A", "B"}
