import numpy as np
from assessment import assessment
from evaluate import report
from hear import combine
from movie import timeline


def test_decision_cannot_precede_asr():
    row = {"raw": "cancel", "fusion": "keep", "ms": 121, "start": 5, "stop": 19}
    assert timeline("raw", row) == ("cancel", 55)
    assert timeline("fusion", row) == ("keep", 59)
    assert timeline("whisper", dict(row, ms=3000)) == ("keep", 130)


def test_missing_asr_preserves_acoustics():
    for decision in ["keep", "cancel"]:
        assert combine("", decision) == decision
    assert combine("네, 그런데", "keep") == "cancel"
    assert combine("맞아요", "cancel") == "keep"


def test_failed_late_correction_is_not_hidden():
    base = {"lift": [40, 0], "delayed": [40, 0]}
    assert assessment(base, {"lift": [40, 0], "delayed": [40, 35]}) == [2]
    assert not assessment(base, base)


def test_swapped_words_break_a_perfect_cue():
    rows = {}
    for v in ["coral", "onyx"]:
        for i in range(12):
            word = "아니요" if i % 2 else "네"
            rows[f"guest_{v}_{i}"] = [
                {
                    "size": 15,
                    "snr": s,
                    "text": word,
                    "raw": "cancel",
                    "ms": 1,
                    "word": combine(word, "cancel"),
                    "fusion": combine(word, "cancel"),
                }
                for s in [None, 10]
            ]
    result = report(rows, [15])["all-None-15"]
    assert result["fusion"] == [12, 12] and result["swap"] == [0, 0]
    assert np.allclose(result["ms"], [1, 1])
