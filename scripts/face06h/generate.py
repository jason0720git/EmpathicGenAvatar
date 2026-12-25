from pathlib import Path

p = Path("artifacts/face06c")
a = (p / "gestureG.py").read_text()
acts = [
    "A small relaxed low hand beat, fingers together.",
    "A slight shift of the shoulders, hands resting low.",
    "A subtle one-hand beat at waist level.",
    "She breathes and moves her forearm a little near her waist.",
    "A short small open palm gesture, elbow close to body.",
    "She presents something with one open palm.",
    "She briefly holds her palm up reassuringly.",
    "She raises two hands slightly, palms up in a small question.",
    "She touches her chest with one hand briefly.",
    "She gestures to the side to explain the alternative.",
    "She moves her open hand down gently to calm someone.",
    "She makes a small welcoming gesture with one palm.",
    "She indicates a small distance between thumb and index.",
    "She gives one small affirmative thumbs up.",
    "She brings her hands together briefly in gratitude.",
]
i = a.index("    for s, mood")
j = a.index("        z = pipe.encode_prompt", i)
a = (
    a[:i]
    + f"    for n,mood in enumerate({acts!r}):\n        s=f'HH{chr(123)}n{chr(125)}'\n"
    + """        prompt = "Fixed camera video call. A Korean woman with bob hair in mint cardigan sits upright, chin level, eyes looking into camera, lips closed in soft warm smile. "+mood+" Small natural motion below the shoulders. Hands rest again by the end. No head tilt or nod. Static background."
"""
    + a[j:]
)
a = (
    a.replace("range(6)", "range(45)")
    .replace(
        's=["openG","heartG","bothG"][k%3]',
        "s=f'HH{k%15}'\n    if (root/f'H{k:02d}.mp4').exists(): continue",
    )
    .replace("210 + k", "434 + k")
    .replace("G{k:02d}", "H{k:02d}")
)
(p / "gesturesH.py").write_text(a)
