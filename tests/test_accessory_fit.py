"""Accessory bodies with shape priors on the anatomical base (synthetic evidence)."""
import unittest
import numpy as np
import trimesh
from ezcad.anatomical_fit import load_base, landmark_points
from ezcad.cranial_prior import frame
from ezcad.accessory_fit import cap, eyeballs, _man, _tri


class AccessoryFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, corr, _ = load_base()
        cls.X = landmark_points(np.asarray(cls.base.vertices), np.asarray(cls.base.faces), corr)
        cls.fr = frame({str(i): cls.X[i] for i in range(468)})

    def test_cap_is_separate_closed_and_clear_of_head(self):
        X, fr = self.X, self.fr
        # Evidence: head plus a thick slab where a brim would be seen.
        slab = trimesh.creation.box((160, 30, 90))
        slab.apply_translation(X[10]+fr['y']*20+fr['z']*55)
        evidence = _tri(_man(self.base)+_man(slab))
        body, receipt = cap(self.base, evidence, X, fr)
        self.assertIsNotNone(body); self.assertTrue(body.is_volume)
        self.assertIn('brim', receipt); self.assertEqual(receipt['brim']['thickness'], 4.)
        overlap = _man(self.base)^_man(body)
        self.assertLess(_tri(overlap).volume if overlap.num_vert() else 0., 1.)
        # The brim plate is thin even though the evidence slab is 30 mm thick.
        self.assertLess(receipt['volume'], _tri(_man(evidence)-_man(self.base)).volume+4e5)

    def test_eyeballs_sit_in_the_eye_openings(self):
        balls, receipt = eyeballs(self.X, self.fr)
        self.assertEqual(len(balls), 2)
        for b, e in zip(balls, receipt['eyes']):
            self.assertTrue(b.is_volume); self.assertTrue(8 < e['radius'] < 16)
        self.assertGreater(balls[1].centroid@self.fr['x'], balls[0].centroid@self.fr['x'])


if __name__ == '__main__':
    unittest.main()
