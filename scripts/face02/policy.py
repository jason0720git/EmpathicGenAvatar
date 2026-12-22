"""Fail closed. No generated reference images or Unity capture inputs."""

from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = root / "artifacts/face02"
repo = out / "STEER"
partner = repo / "examples/speak_WfYmsNBQwg8/inputs.npz"
rules = "CK+2010:tables1-2"


def guard(source=partner, criterion=rules):
    if (
        criterion != rules
        or Path(source).resolve() != partner.resolve()
        or sha256(Path(source).read_bytes()).hexdigest()
        != "70c54805262de51a6ade9b43c7b16cb86d9ab1380bfee63c6cb2f387cd4baa93"
    ):
        raise ValueError("Unapproved reference. Human evidence only.")

    if (
        sha256((out / "ck.pdf").read_bytes()).hexdigest()
        != "25b32c06ae43c08388c7a232628c575c099bb69376083a4a0ba9df1edefabe4a"
    ):
        raise ValueError("Unexpected human study source")


if __name__ == "__main__":
    guard()
