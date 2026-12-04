"""Feature-based camera refinement: synthetic textured head with known cameras."""
import unittest
import cv2
import numpy as np
from tools import synthetic_head as sh
from ezcad.human_generate import _load
from ezcad.feature_bundle import refine


def _perturb(K, R, t, rng):
    dR = cv2.Rodrigues(rng.normal(0, np.radians(.6), 3))[0]
    K2 = K.copy(); K2[0, 0] *= 1.03; K2[1, 1] *= 1.03
    return K2, K2@np.column_stack([dR@R, t+rng.normal(0, 3., 3)])


def _rms(P, Ptrue, X):
    a = X@P[:, :3].T+P[:, 3]; b = X@Ptrue[:, :3].T+Ptrue[:, 3]
    return float(np.sqrt(np.mean(np.sum((a[:, :2]/a[:, 2:]-b[:, :2]/b[:, 2:])**2, axis=1))))


class FeatureBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref, cls.truth, cls.views = sh.scene(noise_px=.5, seed=4)
        cls.rows = _load(sh.photos(cls.ref, cls.views, seed=4), None)

    def test_refines_perturbed_cameras_and_registers_a_dropped_view(self):
        rng = np.random.default_rng(0); dropped = 6
        cams = {i: _perturb(v['K'], v['R'], v['t'], rng) for i, v in enumerate(self.views) if i != dropped}
        X = np.asarray(self.ref.vertices)[::40]
        before = np.mean([_rms(P, self.views[i]['P'], X) for i, (_, P) in cams.items()])
        out, receipt = refine([r['gray'] for r in self.rows], [r['mask'] for r in self.rows], cams,
                              {i: v['observations'] for i, v in enumerate(self.views)}, list(sh.STABLE), [dropped])
        self.assertTrue(receipt['accepted'])
        self.assertIn(dropped, receipt['registered_views'])
        # Compare against truth up to the landmark frame: reprojected surface
        # points must move toward the true cameras for the perturbed views.
        after = np.mean([_rms(out[i][1], self.views[i]['P'], X) for i in cams])
        self.assertLess(after, .5*before)
        self.assertLess(_rms(out[dropped][1], self.views[dropped]['P'], X), 3.)
        a, b = receipt['held_out_feature_median_px']
        self.assertLess(b, .9*a)

    def test_featureless_images_keep_original_cameras(self):
        cams = {i: (v['K'], v['P']) for i, v in enumerate(self.views)}
        flat = [np.full_like(r['gray'], 120) for r in self.rows]
        with self.assertRaisesRegex(ValueError, 'Too few consistent feature tracks'):
            refine(flat, [r['mask'] for r in self.rows], cams, {i: v['observations'] for i, v in enumerate(self.views)}, list(sh.STABLE))


if __name__ == '__main__':
    unittest.main()
