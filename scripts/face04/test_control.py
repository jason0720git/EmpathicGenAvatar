import unittest
import numpy as np
from control import replay


class CausalTest(unittest.TestCase):
    def test_future_and_bounds(self):
        rng = np.random.default_rng(73)
        motion = rng.normal(size=(120, 61))
        pcm = np.full(120 * 640, 4000, np.int16)
        pcm[:6400] = 0
        pcm[-16000:] = 0
        proj = (np.zeros(50), rng.normal(size=(50, 6)))

        def play():
            return np.array(
                replay(motion, pcm, [("care2", 120, dict(expression="sad"))], proj)[0]
            )

        x = play()
        motion[60:] = 0
        pcm[60 * 640 :] = 0
        np.testing.assert_array_equal(play()[:60], x[:60])
        self.assertTrue((x[:10, -1] == 0).all())
        self.assertLess(x[-1, -1], 0.001)
        v = np.diff(x[:, :3], axis=0)
        self.assertLessEqual(abs(v).max(), 0.38001)
        self.assertLessEqual(abs(np.diff(v, axis=0)).max(), 0.06801)
        self.assertGreater(x[16:22, 3].max(), 0.08)
        self.assertLess(abs(x[-1, 3]), 0.08)


if __name__ == "__main__":
    unittest.main()
