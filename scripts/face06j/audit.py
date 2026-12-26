"""Measure exported MP4 frames at CTC events, including the held-out dialogue."""

from pathlib import Path
import cv2, json, numpy as np, mediapipe as mp

p = Path("artifacts/face06j")
records = json.loads((p / "anchors.json").read_bytes())
v = mp.tasks.vision
opt = v.FaceLandmarkerOptions(
    base_options=mp.tasks.BaseOptions(
        model_asset_path="models/perception/face_landmarker.task"
    )
)


def report(a, start):
    vowels = [[], [], []]
    stops = []
    for j in range(start + 1, 30, 2):
        for ch, t, q in records[j]:
            if q < 0.001:
                continue
            c, v = divmod((ord(ch) - 44032) // 28, 21)
            k = j * 117 + round(t * 25)
            if c in (6, 7, 8, 17):
                stops.append(min(a[k - 3 : k, 0]) < 1.5 and max(a[k : k + 4, 0]) > 2)
            for group, keys in zip(vowels, [(0, 2, 4, 6), (18, 20), (8, 12, 13, 17)]):
                if v in keys:
                    group.append(a[k : k + 3, :2].mean(0))
    o, f, r = [np.mean(group, axis=0) for group in vowels]
    print(start, len(stops), sum(stops), np.round([o[0] - f[0], f[1] - r[1]], 3))


def audit(det, key):
    cap = cv2.VideoCapture(f"apps/web/public/face05/media/j/{key}.mp4")
    assert cap.get(7) == 3510 and cap.get(5) == 25
    vals = np.full((3510, 2), np.nan)
    indices = set()
    for j in range(1, 30, 2):
        for ch, t, q in records[j]:
            if q < 0.001:
                continue
            k = j * 117 + round(t * 25)
            indices.update(range(k - 3, k + 4))
    for i in range(len(vals)):
        assert cap.grab()
        if i not in indices:
            continue
        frame = cap.retrieve()[1][50:]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pts = det.detect(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ).face_landmarks[0]
        for j, (u, w) in enumerate(((13, 14), (61, 291))):
            vals[i, j] = np.hypot(
                320 * (pts[u].x - pts[w].x), 400 * (pts[u].y - pts[w].y)
            )
    cap.release()
    return vals


if __name__ == "__main__":
    for mode in ["baseline", "front", "art", "tuned"]:
        a = np.vstack([np.loadtxt(p / f"{mode}{i}.csv") for i in range(3)])
        idle = np.arange(3510) // 117 % 2 == 0
        print(
            mode,
            np.percentile(abs(a[idle, 2]), [50, 95]),
            sum(a[:, 3] < 0.17),
            np.percentile(a[idle, 0], [50, 95]),
        )
        report(a, 0)
        report(a, 20)
    with v.FaceLandmarker.create_from_options(opt) as det:
        for key in ["base", "final"]:
            vals = audit(det, key)
            print(key)
            report(vals, 0)
            report(vals, 20)
