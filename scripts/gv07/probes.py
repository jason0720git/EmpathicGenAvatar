"""Probe keyword collisions, missed paraphrases and repetition separately."""

import json
from pathlib import Path

from render import intent, selection

probes = {
    "joy": ["진심으로 축하해요.", "결국 해냈네요!"],
    "comfort": ["오늘은 좀 쉬어 가세요.", "얼마나 속상하셨겠어요."],
    "ask": ["어디가 불편하세요?", "마음에 드셨나요?"],
    "sorry": ["죄송합니다.", "제 실수였어요."],
    "compare": ["가격 차이가 커요.", "왼쪽은 작고 오른쪽은 커요."],
    "surprise": ["어머, 벌써 오셨네요!", "정말 그게 사실이에요?"],
    "plain": ["자료를 보내 드릴게요.", "어떤 경우든 계약은 유지됩니다."],
}
pairs = [(k, intent(t), t) for k, examples in probes.items() for t in examples]
print(sum(a == b for a, b, _ in pairs), len(pairs))
for a, b, t in pairs:
    if a != b:
        print(a, b, t)
pool = json.loads(Path("scripts/gv07/accepted.json").read_bytes())
draws = [x["A"] for x in selection(pool).values()]
assert all(c not in draws[max(0, i - 2) : i] for i, c in enumerate(draws))
print(len(set(draws)))
