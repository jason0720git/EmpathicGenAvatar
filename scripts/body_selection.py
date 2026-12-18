"""Offline selector preflight. A routing hit is not a human preference vote."""

import random
import re

# Keep neutral delivery separate from semantically loaded motions.
RULES = [
    ("sorry", r"죄송|미안|사과드"),
    ("comfort", r"괜찮|힘드|애쓰|걱정|힘들"),
    ("contrast", r"반면|한편|비교|두 가지|첫째|둘째"),
    ("finish", r"정리|요약|마지막|결론"),
    ("greet", r"안녕|반갑|어서 오"),
    ("agree", r"동의|맞아|맞습니다|그렇죠"),
    ("ask", r"까요|세요[?？]|궁금|나요|어때|[?？]"),
    ("explain", r"예를 들|방법|순서|먼저|이유"),
]
CASES = {
    "sorry": ["기다리게 해서 미안해요", "제가 착각했네요. 죄송합니다"],
    "comfort": ["많이 힘드셨겠어요", "정말 애쓰셨어요"],
    "contrast": ["한편 다른 방법도 있어요", "두 가지를 비교할까요?"],
    "finish": ["정리해 드릴게요", "마지막 단계입니다"],
    "greet": ["처음 뵙겠습니다", "어서 오세요"],
    "agree": ["맞습니다", "저도 같은 생각이에요"],
    "ask": ["어떤 게 좋으세요?", "조금 더 이야기해 볼까요"],
    "explain": ["예를 들면 이런 경우예요", "먼저 버튼을 눌러 주세요"],
}


def intent(text, stance=None):
    if stance == "comfort":
        return "comfort"
    return next((key for key, pattern in RULES if re.search(pattern, text)), None)


def rotate(pool, history, rng, avoid=2):
    for count in range(min(avoid, len(history)), 0, -1):
        choices = [k for k in pool if k not in history[-count:]]
        if choices:
            return rng.choice(choices)
    return rng.choice(pool) if pool else None


def preflight():
    pool = ["soft1", "soft2", "soft3"]
    for n in (1, 2):
        rng = random.Random(421)
        history = []
        for _ in range(20):
            history.append(rotate(pool, history, rng, n))
        print(
            "avoid",
            n,
            "previous two recurrence",
            sum(k in history[i - 2 : i] for i, k in enumerate(history) if i >= 2),
            "/18",
        )
        assert all(history[i] != history[i - 1] for i in range(1, 20))
    # With only three takes, excluding two hard-wires a three-step cycle.
    # Penalize the second-most-recent instead, and measure repeated triples.
    for n in (3, 4):
        rng = random.Random(421)
        history = []
        for _ in range(20):
            choices = [k for k in range(n) if k not in history[-1:]]
            history.append(
                rng.choices(
                    choices, weights=[0.3 if k in history[-2:] else 1 for k in choices]
                )[0]
            )
        triples = set(zip(history, history[1:], history[2:]))
        print(
            "weighted",
            n,
            "unique triples",
            len(triples),
            "of 18",
            "two-back",
            sum(history[i - 2] == history[i] for i in range(2, 20)),
        )
        assert len(triples) > 3
    pairs = [(k, intent(v)) for k, values in CASES.items() for v in values]
    print(
        "routing",
        sum(a == b for a, b in pairs),
        "/",
        len(pairs),
        "unmatched",
        sum(b is None for _, b in pairs),
    )
    assert intent("설명할까요?", "comfort") == "comfort"
    assert intent("오늘 날씨가 좋네요") is None
    assert rotate([], [], rng) is None


if __name__ == "__main__":
    preflight()
