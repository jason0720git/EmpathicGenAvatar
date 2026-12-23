"""Read the recorded wall clock and decoded candidate measurements."""

import numpy as np
import json, wave, cv2
from pathlib import Path

p = Path("artifacts/face06d")
web = Path("apps/web/public/face05/media/d")
for s in ("sad1", "joy1", "doubt1"):
    with wave.open(str(p / f"{s}.wav")) as w:
        rms = np.sqrt(
            np.mean(
                np.frombuffer(w.readframes(74880), np.int16)
                .astype(float)
                .reshape(117, 640)
                ** 2,
                1,
            )
        )
    for m in ("rel", "clean", "soft"):
        f = p / f"{s}-{m}"
        x = np.loadtxt(f.with_suffix(".csv"))
        t = json.loads(f.with_suffix(".json").read_text())
        assert len(t["times"]) == len(x) == 117
        print(
            s,
            m,
            np.round(
                [
                    t["setup"],
                    t["times"][0],
                    max(np.array(t["times"][2:]) - np.arange(115) * 0.04),
                    np.corrcoef(rms[8:-8], x[10:111, 0])[0, 1],
                    np.mean(x[75:, 1]),
                    np.median(x[75:, 0]),
                ],
                3,
            ),
        )
    assert len(list(web.glob(f"{s}-*.mp4"))) == 12
    for path in web.glob(f"{s}-*.mp4"):
        cap = cv2.VideoCapture(str(path))
        assert cap.get(7) == 117 and cap.get(5) == 25
        cap.release()
        assert all(
            cv2.imread(str(web / f"{path.stem}-{i}.png")) is not None
            for i in (12, 43, 78, 110)
        )
