from gesture_policy import schedule


def test_rest_short_repeat():
    assert list(
        schedule(
            [
                (0, 50, "explain"),
                (117, 50, "surprise"),
                (234, 50, "explain"),
                (351, 6, "commit"),
                (468, 50, "relief"),
                (585, 60, "commit"),
            ]
        )
    ) == ["G00", None, None, None, None, "G01"]


def test_three_reviewed_actions():
    assert list(
        schedule([(0, 40, "explain"), (702, 65, "surprise"), (1053, 43, "commit")])
    ) == ["G00", "G03", "G01"]
