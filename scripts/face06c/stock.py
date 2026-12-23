from pathlib import Path
import cv2

p = Path("artifacts/face06c")
cap = cv2.VideoCapture(str(p / "stock.mp4"))
assert cap.get(5) == 25
out = cv2.VideoWriter(
    str(p / "crop.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 25, (560, 700)
)
for i in range(117):
    ok, a = cap.read()
    assert ok
    h, w = a.shape[:2]
    x = int(w * 0.52 - h * 0.4)
    out.write(
        cv2.resize(a[:, x : x + int(0.8 * h)], (560, 700), interpolation=cv2.INTER_AREA)
    )
out.release()
for s in ["joy1", "sad1"]:
    (p / ("Real-" + s + "-1.input.mp4")).write_bytes((p / "crop.mp4").read_bytes())
    (p / ("Fixed-" + s + "-1.input.mp4")).write_bytes((p / "crop.mp4").read_bytes())
