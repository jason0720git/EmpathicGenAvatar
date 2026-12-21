"""Offline selection with conservative Korean patterns and explicit abstention."""

import itertools
import random
import re

patterns = {
    "sorry": r"미안|죄송|사과드|제 실수",
    "comfort": r"힘드셨|고생하셨|속상하셨|쉬어 가|괜찮아요",
    "joy": r"축하|해내셨|합격하셨|해냈네요",
    "ask": r"(?:어떤|어디|무엇|어떻게).{0,30}(?:세요|나요|까요)\?",
    "surprise": r"어머|세상에|놀랍",
    "compare": r"다른 하나|반면|비교|왼쪽.*오른쪽",
}


def choose(text, bank, history, rng):
    hits = [k for k, p in patterns.items() if re.search(p, text)]
    uncertain = re.search(r"아니|않|말고|[‘“\"']|지 마|했지만|다지만", text)
    intent = hits[0] if len(hits) == 1 and not uncertain else "plain"
    for lane in (intent, "daily"):
        options = bank.get(lane, [])
        usable = [clip for clip in options if clip not in history[-2:]]
        if lane == "daily" and (
            not usable or (len(history) >= 3 and rng.random() < 0.35)
        ):
            usable = [clip for clip in options if clip not in history[-1:]]
        if usable:
            clip = rng.choice(usable)
            history.append(clip)
            return {
                "intent": intent,
                "method": "A" if lane == "daily" else "B",
                "clip": clip,
            }
    raise ValueError("Need more than one daily motion")


def plan(cases, bank):
    history = []
    rng = random.Random(810)
    return {k: choose(v[0], bank, history, rng) for k, v in cases.items()}


def test(bank):
    history = []
    rng = random.Random(811)
    for t in [
        "축하하고 싶지 않아요",
        "어떤 경우든 유지됩니다.",
        "‘축하드려요’라고 했어요.",
        "미안해요. 축하해요.",
        "좋아요.",
    ]:
        assert choose(t, bank, history, rng)["method"] == "A"
    for _ in range(50):
        choose("설명을 이어갈게요.", bank, history, rng)
    assert all(a != b for a, b in itertools.pairwise(history))
    assert set(history) == set(bank["daily"])
    assert any(a != b for a, b in zip(history, history[3:]))
    print("daily coverage", len(set(history)), len(bank["daily"]))
