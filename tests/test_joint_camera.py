"""Shared-intrinsics bundle adjustment (ezcad.joint_camera) and its use in auto_camera.

All fixtures are synthetic: random point sets and the parametric head from
tools/synthetic_head.py, observed by known cameras. No real person or photo.
"""
import unittest
import cv2
import numpy as np
from ezcad.auto_camera import auto_bootstrap, _K
from ezcad.joint_camera import refine, shared_eligible


def ring_views(focals, noise=0., seed=0, dims=(800, 600)):
    rng = np.random.default_rng(42)
    xyz = rng.uniform([-35, -40, -20], [35, 40, 20], (30, 3))
    keys = [f'{i:02d}' for i in range(30)]
    noise_rng = np.random.default_rng(seed)
    views = []
    for i, f in enumerate(focals):
        q = cv2.projectPoints(xyz, np.array([.08*np.sin(i), -.55+1.1*i/max(1, len(focals)-1), .04*np.cos(i)]),
                              np.array([8*np.sin(i), 7*np.cos(i), 230.+i]), _K(f, *dims), None)[0].reshape(-1, 2)
        q += noise_rng.normal(0, noise, q.shape)
        views.append({'dimensions': list(dims), 'observations': {k: p.tolist() for k, p in zip(keys, q)}})
    return views, keys


def head(noise, seed):
    from tools.synthetic_head import scene, STABLE
    _, truth, views = scene(2., noise, seed)
    return [{'dimensions': [600, 800], 'observations': v['observations']} for v in views], list(STABLE), views


class SharedEligibility(unittest.TestCase):
    def test_requires_one_image_size_and_agreeing_priors(self):
        views, _ = ring_views([700.]*4)
        self.assertEqual(shared_eligible(views), (True, None))
        views[1]['dimensions'] = [600, 800]
        self.assertFalse(shared_eligible(views)[0])
        views, _ = ring_views([700.]*4)
        views[0]['focal_px_prior'] = 700.; views[1]['focal_px_prior'] = 800.
        self.assertEqual(shared_eligible(views)[1], 'metadata focal priors disagree')
        views[1]['focal_px_prior'] = 710.
        self.assertTrue(shared_eligible(views)[0])


class SharedFocal(unittest.TestCase):
    def test_exact_fixed_zoom_recovers_focal(self):
        views, keys = ring_views([650.]*20)
        result = auto_bootstrap(views, keys, [], [], 1.)
        self.assertEqual(result['camera_model'], 'shared_intrinsics')
        self.assertEqual(sum(v['accepted'] for v in result['camera_estimates']), 20)
        for v in result['camera_estimates']:
            self.assertEqual(v['focal_method'], 'shared_intrinsics_bundle_adjustment')
            self.assertLess(abs(v['focal_px']-650.)/650., 1e-3)
        self.assertFalse(result['intrinsics_calibrated'])
        self.assertFalse(result['scale_calibrated'])

    def test_varying_zoom_falls_back_to_independent_views(self):
        # One focal cannot explain these views; the shared model must not be
        # forced on them.
        views, keys = ring_views([650.+15*i for i in range(20)])
        result = auto_bootstrap(views, keys, [], [], 1.)
        self.assertEqual(result['camera_model'], 'per_view')
        self.assertIsNotNone(result['shared_focal_fallback'])
        with self.assertRaises(ValueError):
            auto_bootstrap(views, keys, [], [], 1., shared_focal=True)

    def test_opt_out_and_disagreeing_metadata_use_per_view_path(self):
        views, keys = ring_views([650.]*8)
        self.assertEqual(auto_bootstrap(views, keys, [], [], 1., shared_focal=False)['camera_model'], 'per_view')
        views[0]['focal_px_prior'] = 600.; views[1]['focal_px_prior'] = 700.
        result = auto_bootstrap(views, keys, [], [], 1.)
        self.assertEqual(result['camera_model'], 'per_view')
        self.assertEqual(result['shared_focal_fallback'], 'metadata focal priors disagree')
        with self.assertRaises(ValueError):
            auto_bootstrap(views, keys, [], [], 1., shared_focal='yes')

    def test_inconsistent_view_is_rejected_without_biasing_focal(self):
        focals = [650.]*12
        focals[5] = 900.   # one photograph from a different zoom setting
        views, keys = ring_views(focals, noise=.2, seed=3)
        solution, reason = refine(views, keys, 1.)
        self.assertIsNone(reason)
        self.assertFalse(solution['view_reports'][5]['accepted'])
        self.assertEqual(sum(r['accepted'] for r in solution['view_reports'].values()), 11)
        self.assertLess(abs(solution['focal_px']-650.)/650., .01)


class HeadSizedSubject(unittest.TestCase):
    """Head-sized subjects make per-view focal fitting ill-conditioned."""

    def test_focal_and_all_views_at_low_noise(self):
        views, stable, truth = head(.3, 2)
        result = auto_bootstrap(views, stable, list(range(len(views))))
        self.assertEqual(result['camera_model'], 'shared_intrinsics')
        accepted = [v for v in result['camera_estimates'] if v['accepted']]
        self.assertEqual(len(accepted), len(views))
        focal = accepted[0]['focal_px']
        self.assertLess(abs(focal-1000.), 30.)
        std = result['shared_focal']['focal_std_px']
        self.assertIsNotNone(std)
        self.assertTrue(0 < std < 100)

    def test_detector_level_noise_now_initializes(self):
        # 1 px landmark noise with the default 2 px threshold. The previous
        # per-view initialization failed every seed of this case.
        views, stable, _ = head(1., 3)
        with self.assertRaises(ValueError):
            auto_bootstrap(views, stable, list(range(len(views))), shared_focal=False)
        result = auto_bootstrap(views, stable, list(range(len(views))))
        self.assertEqual(result['camera_model'], 'shared_intrinsics')
        self.assertGreaterEqual(sum(v['accepted'] for v in result['camera_estimates']), 9)
        self.assertLess(abs(result['shared_focal']['focal_px']-1000.)/1000., .05)


class NoiseAdaptiveHeldOut(unittest.TestCase):
    def test_correct_side_views_are_not_rejected_at_detector_noise(self):
        # Seed 3, 1 px noise: with an absolute 2 px held-out test five correctly
        # posed views (including both 70-degree side views' neighbours) were
        # rejected, leaving the back of the head uncarved.
        views, stable, _ = head(1., 3)
        result = auto_bootstrap(views, stable, list(range(len(views))))
        shared = result['shared_focal']
        self.assertTrue(.8 < shared['noise_sigma_px'] < 1.3)   # true noise is 1 px per axis
        accepted = {v['view'] for v in result['camera_estimates'] if v['accepted']}
        self.assertGreaterEqual(len(accepted), 12)
        for v in result['camera_estimates']:
            self.assertGreaterEqual(v['held_out_limit_px'], 2.)
        # The held-out limit scales with measured noise, so a clean low-noise
        # capture keeps the caller's tolerance as its limit.
        views, stable, _ = head(.3, 0)
        result = auto_bootstrap(views, stable, list(range(len(views))))
        self.assertTrue(all(v['held_out_limit_px'] == 2. for v in result['camera_estimates']))


class HeadPipeline(unittest.TestCase):
    def test_full_photo_pipeline_geometry_at_detector_noise(self):
        # End to end: estimated cameras -> silhouette hull -> exported GLB,
        # scored against the exact synthetic reference.
        from tools.synthetic_head import scene, run_pipeline, summary
        result, report, *_ = run_pipeline(128, prepared=scene(2., 1., 0))
        s = summary(report)
        self.assertLess(s['chamfer_mean_mm'], 1.3)
        self.assertGreater(s['f_scores'][5.], .97)
        self.assertEqual(len(result['reconstruction']['accepted_pose_views']), 14)
        selection = result['reconstruction']['hull_view_selection']
        self.assertEqual(selection['method'], 'leave_one_out_silhouette_coherence_and_greedy_carving')
        self.assertEqual(selection['selected'], result['reconstruction']['hull_views'])

    def test_back_of_head_carved_when_side_views_survive(self):
        from tools.synthetic_head import scene, run_pipeline, summary
        result, report, *_ = run_pipeline(128, prepared=scene(2., 1., 3))
        s = summary(report)
        self.assertLess(s['chamfer_mean_mm'], 2.)        # 2.54 mm before this pass
        self.assertLess(s['hausdorff_mm'], 20.)          # 27.7 mm before this pass


if __name__ == '__main__':
    unittest.main()
