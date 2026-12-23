import os, sys, cv2
import numpy as np
from jobs import guard, base, old, dest

sys.path.insert(0, str(base / "scripts/face01"))
from measure import detector, features

os.chdir(base)


class Probe:
    def __init__(self, model):
        self.model = model

    def detect(self, im):
        self.r = self.model.detect(im)
        return self.r

    def read(self, im):
        a = features(self, im)
        p = np.array([[q.x, q.y] for q in self.r.face_landmarks[0]]) * im.shape[1::-1]
        ratios = []
        for top, bot, c in [(159, 145, 468), (386, 374, 473)]:
            axis = p[bot] - p[top]
            ratios.append((p[c] - p[top]) @ axis / (axis @ axis))
        return np.r_[a, np.mean(ratios)]


def run(paths):
    guard()
    with detector() as d:
        probe = Probe(d)
        for name in paths:
            path = (old if name.startswith("sad1-") else dest) / name
            cache = dest / (name + ".npy")
            if (
                not cache.exists()
                or cache.stat().st_mtime < (path / "ok.json").stat().st_mtime
            ):
                files = sorted(path.glob("*.jpg"), key=lambda p: int(p.stem))
                assert len(files) == (1220 if "long" in name else 167)
                data = np.array([probe.read(cv2.imread(str(f))) for f in files])
                np.save(cache, data)
            a = np.load(cache)
            v = a[30:-35]
            v = v[v[:, 11] < 0.25]
            print(
                name,
                np.round(
                    [
                        a[:15, 18].mean(),
                        *np.percentile(v[:, 18], [5, 50]),
                        v[:, 0].mean(),
                        v[:, 13].mean(),
                        v[:, 15].mean(),
                        v[:, 17].mean(),
                    ],
                    3,
                ),
                flush=True,
            )


if __name__ == "__main__":
    run(sys.argv[1:])
