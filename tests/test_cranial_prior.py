"""Anatomical envelope: bounds only the unobserved back of the head."""
import unittest
import numpy as np
from ezcad.cranial_prior import envelope, frame

# Synthetic landmark layout (mm): x subject's left, y up, z forward.
ANCHORS = {'127': [-70., 10, 20], '356': [70., 10, 20], '10': [0., 70, 85], '152': [0., -95, 70], '1': [0., -20, 115]}


class CranialPrior(unittest.TestCase):
    def test_front_unconstrained_back_bounded(self):
        field, receipt = envelope(ANCHORS)
        self.assertEqual(receipt['evidence'], 'inferred')
        pts = np.array([[0., -20, 200], [0., 0, 60],       # in front of the temples: never constrained
                        [0., 10, -60], [0., 10, -400],      # behind: inside the cranium, then far outside
                        [300., 10, -60]])
        v = field(pts)
        self.assertTrue(np.isinf(v[0]) and np.isinf(v[1]))
        self.assertGreater(v[2], 0); self.assertLess(v[3], 0); self.assertLess(v[4], 0)
        self.assertAlmostEqual(receipt['cranial_breadth']/receipt['bitemporal_width'], 1.10)

    def test_mirrored_layout_keeps_forward_direction(self):
        mirrored = {k: [-p[0], p[1], p[2]] for k, p in ANCHORS.items()}
        self.assertGreater(frame(mirrored)['z'][2], .9)

    def test_missing_landmarks_refuse(self):
        field, receipt = envelope({k: v for k, v in ANCHORS.items() if k != '10'})
        self.assertIsNone(field); self.assertEqual(receipt['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
