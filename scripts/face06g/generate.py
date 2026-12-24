from pathlib import Path

p = Path("artifacts/face06c")
a = (p / "calmF.py").read_text()
i = a.index("    for s, mood")
j = a.index("        z = pipe.encode_prompt", i)
a = (
    a[:i]
    + """    for s, mood in zip(["openG","heartG","bothG"],["She lifts one hand from below the frame to mid chest height with a relaxed open palm, makes one small explanatory gesture and lowers it.", "She gently brings one hand to her heart, rests it briefly on her chest then lowers it.", "She briefly raises both hands near her waist in a small palms-up conversational gesture and lowers them."]):
        prompt = "Static camera video call. A Korean woman with bob hair wearing a mint cardigan. "+mood+" Hands clearly visible below her shoulders. She keeps her head straight, her lips closed, soft smile, natural open eyes looking toward the camera. She returns to resting pose. Fixed background."
"""
    + a[j:]
)
a = (
    a.replace("range(10)", "range(6)")
    .replace('["calmF","restF"][k%2]', '["openG","heartG","bothG"][k%3]')
    .replace("102 + k", "210 + k")
    .replace("F{k:02d}", "G{k:02d}")
)
(p / "gestureG.py").write_text(a)
