from pathlib import Path

p = Path("artifacts/face06c")
a = (p / "idleE.py").read_text()
i = a.index("    for s, mood in zip(")
j = a.index("        z = pipe.encode_prompt", i)
a = (
    a[:i]
    + """    for s, mood in zip(["calmF","restF"],["a composed neutral resting face","a calm attentive listening expression"]):
        prompt = "Locked-off close-up, video call. A Korean woman with a black bob wearing a mint cardigan sits upright, keeps her head level and still, holds "+mood+" with closed lips and relaxed eyelids, steady soft eye contact. Minimal motion, one slow natural blink, almost imperceptible breathing at shoulders. Fixed background, soft daylight."
"""
    + a[j:]
)
a = (
    a.replace(
        "for s in voices:\n    z = torch.load",
        'for k in range(10):\n    s=["calmF","restF"][k%2]\n    z = torch.load',
    )
    .replace("manual_seed(42)", "manual_seed(102 + k)")
    .replace('root / (s + ".pt"), map_location', 'root / "idleE.pt", map_location')
    .replace('("Long-" + s + ".mp4")', 'f"F{k:02d}.mp4"')
)
assert "for k in range(10)" in a and "F{k:02d}" in a
(p / "calmF.py").write_text(a)
