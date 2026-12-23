import unittest
import numpy as np
from jobs import calibrate
from tune import correct


class GazeTest(unittest.TestCase):
    def test_chunk_boundary(self):
        x = np.zeros((29, 14))
        x[3:15, [5, 12, 13]] = [0.75, 0.4, 1]
        out = correct(x, "K04", "sad1")
        state = [0.0, 0.0]
        chunks = [
            correct(x[i : i + 4], "K04", "sad1", state) for i in range(0, len(x), 4)
        ]
        np.testing.assert_allclose(out, np.vstack(chunks))
        self.assertLess(out[10, 4], -0.2)
        self.assertLess(out[10, 5], 0.3)
        self.assertLess(abs(out[-1, 4]), 0.01)
        self.assertLess(out[-1, 13], 0.02)

    def test_calibration(self):
        a = np.zeros((167, 19))
        a[:15, 18] = 0.5
        a[30:-35, 18] = 0.46
        self.assertAlmostEqual(calibrate(a), 0.28)
        a[:, 11] = 1
        with self.assertRaises(ValueError):
            calibrate(a)


if __name__ == "__main__":
    unittest.main()
