"""Conservative intent routing with recency, release and intensity constraints."""

import re

RULES = {
    "comfort": r"고생하셨|괜찮아|힘드셨|쉬어도",
    "question": r"어떤 .*세요\?|경험이 .*세요\?|어떻게 .*까요\?",
    "offer": r"같이 .*까요\?|함께 .*까요\?",
    "explain": r"먼저[, ]|그다음|예를 들면|예를 들어",
    "compare": r"반면|다른 하나|비교해|왼쪽.*오른쪽",
    "praise": r"잘하셨어|축하|멋져요",
}


def route(text, bank, history):
    hits = [k for k, v in RULES.items() if re.search(v, text)]
    strong = len(hits) == 1 and not re.search(r"않|아니|말고|지만|[‘“\"']", text)
    intent = hits[0] if strong else None
    recent = [x["new"] for x in history]
    choices = bank["B"].get(intent, [])
    if (
        intent != "praise"
        and history
        and history[-1]["lane"] == "B"
        and (
            history[-1]["intent"] == intent
            or len(history) > 1
            and history[-2]["lane"] == "B"
        )
    ):
        choices = []
    available = [k for k in choices if k not in recent[-5:]]
    lane = "B" if available else "A"
    if not available:
        available = [k for k in bank["A"] if k not in recent[-3:]] or [
            k for k in bank["A"] if k != recent[-1]
        ]
    clip = min(available, key=recent.count)
    return {"new": clip, "lane": lane, "intent": intent}
