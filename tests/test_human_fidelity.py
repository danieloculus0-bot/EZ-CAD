"""Objective fidelity measures. All shapes are synthetic with known ground truth;
nothing here is evidence about reconstruction from real photographs."""
import base64
import unittest
import numpy as np
import trimesh
from ezcad.human_fidelity import (SurfaceIndex, _closest_on_triangles, surface_deviation, similarity_transform,
                                  apply_transform, landmark_errors, reprojection_errors, evaluate, execute)


def winding(mesh, p):
    t = mesh.triangles[None]-p[:, None, None]
    a, b, c = t[:, :, 0], t[:, :, 1], t[:, :, 2]
    la, lb, lc = (np.linalg.norm(x, axis=2) for x in (a, b, c))
    det = np.einsum('pfi,pfi->pf', a, np.cross(b, c))
    den = la*lb*lc+np.einsum('pfi,pfi->pf', a, b)*lc+np.einsum('pfi,pfi->pf', b, c)*la+np.einsum('pfi,pfi->pf', c, a)*lb
    return np.arctan2(det, den).sum(1)/(2*np.pi)


def random_rotation(rng):
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q *= np.sign(np.diag(r))
    return q if np.linalg.det(q) > 0 else -q


class ExactDistance(unittest.TestCase):
    def test_matches_brute_force_and_winding_number(self):
        rng = np.random.default_rng(3)
        for mesh in (trimesh.creation.icosphere(2, 30), trimesh.creation.box(extents=[30, 40, 50]), trimesh.creation.torus(30, 10)):
            mesh.vertices *= [1, .7, 1.3]
            p = np.r_[rng.normal(size=(600, 3))*40, mesh.vertices+rng.normal(size=mesh.vertices.shape)*.3]
            d, s, closest, face = SurfaceIndex(mesh).query(p)
            tri = mesh.triangles
            brute = np.full(len(p), np.inf)
            for t in tri:
                q, _ = _closest_on_triangles(p, *(np.repeat(t[i][None], len(p), 0) for i in range(3)))
                brute = np.minimum(brute, np.linalg.norm(q-p, axis=1))
            np.testing.assert_allclose(d, brute, atol=1e-9)
            np.testing.assert_allclose(np.linalg.norm(closest-p, axis=1), d, atol=1e-9)
            # Edge- and vertex-nearest points are signed by pseudonormals, exactly.
            self.assertEqual(int(np.sum((s < 0) != (winding(mesh, p) > .5))), 0)

    def test_known_uniform_offset(self):
        ref = trimesh.creation.icosphere(4, 40.)
        for factor, sign in ((1.05, 1), (.95, -1)):
            cand = ref.copy(); cand.vertices *= factor
            r = surface_deviation(cand, ref, 4000)
            for side in ('accuracy', 'completeness'):
                self.assertAlmostEqual(r[side]['mean_mm'], 2., delta=.02)
                self.assertAlmostEqual(r[side]['mean_signed_mm'], 2.*sign, delta=.02)
                self.assertEqual(r[side]['excess_fraction'], 1. if sign > 0 else 0.)
            self.assertEqual([f['f_score'] for f in r['f_scores']], [0., 1., 1.])
        same = surface_deviation(ref, ref, 2000)
        self.assertLess(same['hausdorff_mm'], 1e-9)
        self.assertEqual(same['f_scores'][0]['f_score'], 1.)

    def test_local_region_dent(self):
        ref = trimesh.creation.icosphere(4, 40.)
        cand = ref.copy(); v = cand.vertices.copy()
        cap = v[:, 2] > 36
        v[cap] *= ((np.linalg.norm(v[cap], axis=1)-3)/np.linalg.norm(v[cap], axis=1))[:, None]
        cand.vertices = v
        self.assertTrue(cand.is_volume)
        regions = {'dent': {'center_mm': [0, 0, 40.], 'radius_mm': 10.}, 'far': {'center_mm': [0, 0, -40.], 'radius_mm': 10.}}
        r = surface_deviation(cand, ref, 20000, regions=regions)
        self.assertLess(r['regions']['dent']['mean_signed_mm'], -2.)
        self.assertGreater(r['regions']['dent']['completeness']['max_missing_mm'], 2.9)
        self.assertLess(abs(r['regions']['far']['mean_signed_mm']), 1e-9)
        self.assertAlmostEqual(r['hausdorff_mm'], 3., delta=.01)

    def test_rejects_invalid(self):
        ref = trimesh.creation.icosphere(2, 10.)
        open_mesh = ref.copy(); open_mesh.update_faces(np.arange(len(ref.faces)-1))
        with self.assertRaises(ValueError):surface_deviation(open_mesh, ref, 1000)
        with self.assertRaises(ValueError):surface_deviation(ref, ref, 5)
        with self.assertRaises(ValueError):surface_deviation(ref, ref, 1000, regions={'x': {'center_mm': [0, 0], 'radius_mm': 1}})
        with self.assertRaises(ValueError):surface_deviation(ref, ref, 1000, tolerances_mm=(-1,))


class Correspondence(unittest.TestCase):
    def test_similarity_recovery_and_guards(self):
        rng = np.random.default_rng(5)
        src = {str(i): p for i, p in enumerate(rng.uniform(-50, 50, (10, 3)))}
        R = random_rotation(rng); t = np.array([5., -7, 30])
        dst = {k: 1.7*R@p+t for k, p in src.items()}
        T = similarity_transform(src, dst)
        self.assertAlmostEqual(T['scale'], 1.7, places=10)
        np.testing.assert_allclose(T['rotation'], R, atol=1e-10)
        self.assertLess(T['residual_max'], 1e-9)
        rigid = similarity_transform(src, dst, allow_scale=False)
        self.assertEqual(rigid['scale'], 1.); self.assertGreater(rigid['residual_rms'], 1.)
        mirrored = similarity_transform(src, {k: p*[-1, 1, 1] for k, p in src.items()})
        self.assertAlmostEqual(np.linalg.det(mirrored['rotation']), 1.)
        self.assertGreater(mirrored['residual_rms'], 1.)
        with self.assertRaises(ValueError):similarity_transform({str(i): [i, 2*i, 0] for i in range(5)}, {str(i): [i, 0, 0] for i in range(5)})
        with self.assertRaises(ValueError):similarity_transform(src, dst, ['0', '1'])

    def test_landmarks_and_reprojection(self):
        truth = {'a': [0, 0, 0.], 'b': [10, 0, 0.], 'c': [0, 10, 0.], 'd': [0, 0, 10.]}
        est = {**truth, 'd': [0, 0, 13.]}
        r = landmark_errors(est, {**truth, 'e': [1, 1, 1]}, ['a', 'b', 'c'])
        self.assertEqual(r['alignment']['max_mm'], 0.); self.assertEqual(r['held_out']['max_mm'], 3.)
        self.assertEqual(r['missing'], ['e'])
        K = np.array([[1000., 0, 320], [0, 1000, 240], [0, 0, 1]]); P = K@np.column_stack([np.eye(3), [0, 0, 500.]])
        obs = {k: ((P[:, :3]@np.array(p)+P[:, 3])[:2]/(P[:, :3]@np.array(p)+P[:, 3])[2]+[3, 4]).tolist() for k, p in truth.items()}
        rep = reprojection_errors(truth, [P.tolist()], [obs])
        self.assertAlmostEqual(rep['rms_px'], 5.); self.assertEqual(rep['observations'], 4)

    def test_alignment_then_measurement_recovers_unknown_similarity(self):
        rng = np.random.default_rng(8)
        ref = trimesh.creation.icosphere(3, 40.); ref.vertices *= [1, .8, 1.2]
        marks = {str(i): ref.vertices[i*37] for i in range(12)}
        R = random_rotation(rng); s = .013; t = np.array([.4, -.2, 1.])
        cand = ref.copy(); cand.vertices = s*ref.vertices@R.T+t
        moved = {k: s*R@p+t for k, p in marks.items()}
        moved['3'] = moved['3']+[.05, 0, 0]  # held-out landmark error, in candidate units
        align = [str(i) for i in range(0, 12, 2)]
        r = evaluate(cand, ref, moved, marks, align, True, samples=3000)
        self.assertLess(r['surface']['chamfer_mean_mm'], 1e-8)
        self.assertAlmostEqual(r['landmarks']['held_out']['max_mm'], .05/s, places=6)
        self.assertLess(r['landmarks']['alignment']['max_mm'], 1e-9)
        self.assertFalse(r['candidate_modified'])
        np.testing.assert_allclose(cand.vertices, s*ref.vertices@R.T+t)
        np.testing.assert_allclose(apply_transform(r['alignment'], moved['0']), marks['0'], atol=1e-9)

    def test_api_with_mesh_bodies(self):
        from ezcad.hybrid import load_body
        ref = trimesh.creation.icosphere(3, 40.)
        body = {'source': base64.b64encode(ref.export(file_type='stl')).decode(), 'format': 'stl', 'size_mm': 80,
                'tx': 0, 'ty': 0, 'tz': 0, 'rx': 0, 'ry': 0, 'rz': 0}
        placed, _ = load_body(body)
        marks = {str(i): placed.vertices[i*41].tolist() for i in range(8)}
        r = execute({'candidate': body, 'reference': {**body, 'size_mm': 80}, 'candidate_landmarks': marks,
                     'reference_landmarks': marks, 'alignment_labels': sorted(marks), 'allow_scale': False, 'samples': 2000})
        self.assertLess(r['surface']['hausdorff_mm'], 1e-9)
        self.assertEqual(r['candidate_sha256'], r['reference_sha256'])
        with self.assertRaises(ValueError):execute({'candidate': body})
        with self.assertRaises(ValueError):execute({'candidate': body, 'reference': body, 'samples': 10})


class DownsampleAlignment(unittest.TestCase):
    def test_downsampled_mask_stays_on_projection(self):
        # A disk silhouette centred on a projected 3D point must stay centred on
        # the same point after the resize transform used for the hull. Plain
        # INTER_NEAREST is biased by about half an output pixel.
        from ezcad.human_generate import _downsample
        X = np.array([3., -2, 0])
        for w, h in ((2000, 1600), (1499, 2000)):  # equal-scale and padded branches
            K = np.array([[1800., 0, (w-1)/2], [0, 1800., (h-1)/2], [0, 0, 1]])
            P = K@np.column_stack([np.eye(3), [0, 0, 600.]])
            q = P@np.r_[X, 1]; c = q[:2]/q[2]
            yy, xx = np.indices((h, w))
            mask = (xx-c[0])**2+(yy-c[1])**2 <= 400**2
            small, Q = _downsample({'gray': np.zeros((h, w), np.uint8), 'mask': mask}, P)
            self.assertLessEqual(max(small.shape), 1024)
            q = Q@np.r_[X, 1]; expected = q[:2]/q[2]
            ys, xs = np.nonzero(small)
            self.assertLess(np.linalg.norm([xs.mean()-expected[0], ys.mean()-expected[1]]), .1)


class SyntheticHeadFidelity(unittest.TestCase):
    """End-to-end on an analytic synthetic head with known cameras (no real person)."""

    @classmethod
    def setUpClass(cls):
        from tools.synthetic_head import scene
        cls.prepared = scene(spacing=2., noise_px=.3, seed=0)

    def test_exact_camera_hull_floor(self):
        from tools.synthetic_head import run_exact
        stage, r, reference, truth, views = run_exact(64, prepared=self.prepared)
        s = r['surface']; g = s['regions']
        self.assertEqual(len(stage['hull_views']), 12)
        self.assertLess(r['landmarks']['held_out']['max_mm'], 1e-9)
        self.assertLess(r['reprojection']['max_px'], 1e-6)
        # With exact cameras a visual hull contains the true solid up to
        # voxelization (pitch here is about 6.3 mm at resolution 64).
        self.assertLess(s['completeness']['max_missing_mm'], 3.)
        self.assertGreater(s['completeness']['excess_fraction'], .9)
        self.assertLess(s['chamfer_mean_mm'], 1.5)
        self.assertGreater(s['f_scores'][2]['f_score'], .94)
        # Concavities cannot be carved by silhouettes and are reported as excess,
        # while silhouette-rim regions stay close to the truth.
        for k in ('eye_socket_l', 'eye_socket_r'):
            self.assertGreater(g[k]['mean_signed_mm'], 2.5, k)
        # Ears are partly carvable from side silhouettes; coherence/carving view
        # selection (human_generate._select) reduced their excess from ~3 mm to
        # ~2 mm. They must still be reported as excess, never as missing.
        for k in ('ear_l', 'ear_r'):
            self.assertGreater(g[k]['mean_signed_mm'], 1., k)
        for k in ('forehead', 'crown', 'mouth_chin'):
            self.assertLess(abs(g[k]['mean_signed_mm']), 1., k)
        self.assertGreater(g['back_of_head']['mean_signed_mm'], 1.5)

    def test_full_estimated_pipeline(self):
        from tools.synthetic_head import run_pipeline, STABLE
        result, r, reference, truth, views = run_pipeline(64, prepared=self.prepared)
        rec = result['reconstruction']
        self.assertEqual(sorted(rec['alignment_landmarks']), sorted(k for k in rec['alignment_landmarks'] if k in STABLE))
        self.assertGreaterEqual(len(rec['accepted_pose_views']), 12)
        self.assertFalse(result['scale_calibrated'])
        held = r['landmarks']['held_out']
        self.assertGreaterEqual(held['count'], 10)
        self.assertLess(held['rms_mm'], 1.5)
        self.assertLess(r['reprojection']['rms_px'], 1.5)
        s = r['surface']
        self.assertLess(s['chamfer_mean_mm'], 2.5)
        self.assertGreater(s['f_scores'][2]['f_score'], .88)
        self.assertLess(abs(s['volume_ratio']-1), .12)
        self.assertGreater(s['regions']['eye_socket_l']['mean_signed_mm'], 1.5)

    def test_seeded_method_falls_back_to_reconstruction(self):
        # No neural seed engine or 468-point face model in the test
        # environment: the seeded request must still return a printable model
        # from photo reconstruction and say why the seed was not used.
        from ezcad.human_generate import execute
        from tools.synthetic_head import png, STABLE
        reference, truth, views = self.prepared
        result = execute({'operation': 'human_generate', 'allow_estimate': True, 'method': 'seeded',
                          'images': [png(v['mask'], i) for i, v in enumerate(views)],
                          'observations': [v['observations'] for v in views],
                          'neutral_indices': list(range(len(views))), 'stable_labels': list(STABLE),
                          'resolution': 64, 'dense_detail': False})
        rec = result['reconstruction']
        self.assertEqual(rec['method_used'], 'reconstruction')
        self.assertIn('seed_failure', rec)
        self.assertEqual(rec['method'], 'local_photo_camera_hull_dense_pipeline')
        self.assertTrue(result['quality']['watertight'])


if __name__ == '__main__':
    unittest.main()
