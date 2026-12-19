"""Sample the final mux, hiding method order and retaining clip endpoints."""

import cv2
from measure import cases, root

for k in cases:
    cap = cv2.VideoCapture(str(root / k / "paired/review.mp4"))
    rows = []
    lips = []
    for i in range(167):
        ok, v = cap.read()
        assert ok
        if i in (22, 36, 55, 79, 102, 124, 152):
            rows.append(cv2.resize(v, (486, 288), interpolation=cv2.INTER_AREA))
        if i in range(30, 139, 9):
            lips.append(
                cv2.hconcat([v[46:145, x + 171 : x + 261] for x in (0, 432, 864)])
            )
    cap.release()
    cv2.imwrite(str(root / (k + "-paired.jpg")), cv2.vconcat(rows))
    cv2.imwrite(str(root / (k + "-faces.jpg")), cv2.vconcat(lips))
