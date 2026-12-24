from pathlib import Path

p = Path("artifacts/face06c")
a = (
    Path("scripts/face06c/longcat.py")
    .read_text()
    .replace('["joy1", "sad1"]', '["idleE","listenE"]')
    .replace(
        "delighted, sharing good news with a small smile",
        "silent and composed, lips gently closed together the entire time, relaxed neutral cheeks and jaw, attentive gaze directly at camera",
    )
    .replace(
        "quietly sad, relaxing her smile, speaking softly",
        "listening quietly, mouth stays closed, lips together throughout, eyes attentive, slight shift of posture",
    )
    .replace("one gentle nod", "tiny head balance adjustments")
    .replace(
        'with wave.open(str(root / (s + ".wav")))',
        'with wave.open(str(root / "sad1.wav"))',
    )
    .replace("np.pad(pcm,", "np.pad(np.zeros_like(pcm),")
)
assert all(
    token in a
    for token in (
        "idleE",
        "listenE",
        "np.zeros_like(pcm)",
        "lips together",
        "lips gently closed",
    )
)
(p / "idleE.py").write_text(a)
