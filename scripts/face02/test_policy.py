import pytest
from policy import guard


@pytest.mark.parametrize(
    "invalid", ["CC5", "Unity capture", "SERA", "render", "unknown"]
)
def test_reject_criteria(invalid):
    with pytest.raises(ValueError):
        guard(criterion=invalid)


def test_reject_other_source(tmp_path):
    with pytest.raises(ValueError):
        guard(tmp_path / "human.npz")
