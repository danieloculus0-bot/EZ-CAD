"""Analytic and synthetic checks for reference-based single-view fidelity metrics.

All fixtures are generated in code with known geometry; no neural inference.
"""
import contextlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

from ezcad import single_view_fidelity as svf


def box(extents, offset=(0, 0, 0)):
    mesh = trimesh.creation.box(extents=extents)
    mesh.apply_translation(offset)
    return mesh


def flange(bore=12):
    # Same stepped flange as tools/engineering_fixture.py; bore=0 plugs it.
    inner = [[bore, 0]] if bore else [[0, 0]]
    profile = inner + [[40, 0], [40, 8], [25, 8], [25, 30], [bore, 30], inner[0]]
    return trimesh.creation.revolve(profile, sections=96)


class Rasterization(unittest.TestCase):
    def test_pixel_aligned_box_counts_are_exact_per_view(self):
        mesh = box([40, 20, 10])
        for yaw, el, expected in ((-90, 90, 40 * 20), (-90, 0, 40 * 10), (0, 0, 20 * 10)):
            mask = svf.render_silhouette(mesh, yaw, el, [0, 0, 0], 128, 128)
            self.assertEqual(int(mask.sum()), expected)
            rows, cols = np.nonzero(mask)
            # Centered object stays centered: 1 mm pixels, symmetric extents.
            self.assertEqual(rows.min() + rows.max(), 127)
            self.assertEqual(cols.min() + cols.max(), 127)

    def test_view_is_not_mirrored(self):
        # A marker block at +X and +Z must appear right and up in the front view,
        # and at +Y must appear up in the top view.
        body = trimesh.util.concatenate([box([40, 40, 10]), box([6, 6, 6], (30, 30, 20))])
        front = svf.render_silhouette(body, -90, 0, [0, 0, 0], 128, 128)
        rows, cols = np.nonzero(front[:, 64 + 25:])
        self.assertTrue(len(rows))
        self.assertTrue((rows < 64 - 15).all())
        top = svf.render_silhouette(body, -90, 90, [0, 0, 0], 128, 128)
        rows, cols = np.nonzero(top[:64 - 25])
        self.assertTrue(len(rows) and (cols + 0 > 64 + 25).all())

    def test_sphere_disc_area_and_winding_independence(self):
        sphere = trimesh.creation.icosphere(subdivisions=5, radius=30)
        mask = svf.render_silhouette(sphere, 17, 23, [0, 0, 0], 100, 400)
        area_mm2 = mask.sum() * (100 / 400) ** 2
        self.assertLess(abs(area_mm2 - math.pi * 30 ** 2) / (math.pi * 30 ** 2), .005)
        flipped = sphere.copy()
        flipped.invert()
        self.assertTrue(np.array_equal(mask, svf.render_silhouette(flipped, 17, 23, [0, 0, 0], 100, 400)))

    def test_clipped_and_offscreen_geometry(self):
        mask = svf.render_silhouette(box([10, 10, 10], (500, 0, 0)), -90, 90, [0, 0, 0], 64, 64)
        self.assertFalse(mask.any())
        mask = svf.render_silhouette(box([200, 10, 10]), -90, 90, [0, 0, 0], 64, 64)
        self.assertTrue(mask[:, 0].any() and mask[:, -1].any())
        self.assertEqual(int(mask.sum()), 64 * 10)

    def test_chunked_rasterization_matches_single_pass(self):
        sphere = trimesh.creation.icosphere(subdivisions=4, radius=30)
        whole = svf.render_silhouette(sphere, 40, 10, [0, 0, 0], 80, 256)
        chunked = svf.render_silhouette(sphere, 40, 10, [0, 0, 0], 80, 256, max_candidates=50)
        self.assertTrue(np.array_equal(whole, chunked))


class Silhouettes(unittest.TestCase):
    def test_shifted_box_iou_is_exact(self):
        ref = svf.render_silhouette(box([40, 20, 10]), -90, 90, [0, 0, 0], 128, 128)
        cand = svf.render_silhouette(box([40, 20, 10], (10, 0, 0)), -90, 90, [0, 0, 0], 128, 128)
        r = svf.silhouette_agreement(cand, ref, 1.0)
        self.assertEqual((r['intersection_px'], r['union_px']), (600, 1000))
        self.assertEqual(r['iou'], .6)
        self.assertEqual(r['precision'], .75)
        self.assertEqual(r['recall'], .75)
        self.assertFalse(r['touches_border'])
        same = svf.silhouette_agreement(ref, ref, 1.0)
        self.assertEqual(same['iou'], 1.0)
        self.assertEqual(same['boundary']['max_px'], 0.0)

    def test_concentric_disc_boundary_distance(self):
        yy, xx = np.mgrid[:200, :200] + .5
        r = np.hypot(xx - 100, yy - 100)
        small, large = r <= 40, r <= 46
        report = svf.silhouette_agreement(small, large, .5)
        self.assertAlmostEqual(report['iou'], 40 ** 2 / 46 ** 2, delta=.01)
        self.assertAlmostEqual(report['boundary']['mean_px'], 6, delta=.6)
        self.assertAlmostEqual(report['boundary']['mean_mm'], report['boundary']['mean_px'] * .5)

    def test_empty_candidate_and_invalid_masks(self):
        ref = np.zeros((32, 32), bool)
        ref[8:20, 8:20] = True
        r = svf.silhouette_agreement(np.zeros_like(ref), ref)
        self.assertEqual((r['iou'], r['precision'], r['recall']), (0.0, 0.0, 0.0))
        self.assertIsNone(r['boundary'])
        with self.assertRaisesRegex(ValueError, 'empty'):
            svf.silhouette_agreement(ref, np.zeros_like(ref))
        with self.assertRaises(ValueError):
            svf.silhouette_agreement(ref, ref[:16])
        with self.assertRaises(ValueError):
            svf.silhouette_agreement(ref.astype(np.uint8), ref)
        with self.assertRaises(ValueError):
            svf.silhouette_agreement(ref, ref, 0)

    def test_lost_through_bore_is_visible_only_where_expected(self):
        ring, plugged = flange(), flange(0)
        report = svf.silhouette_metrics(plugged, ring, size_px=512)
        views = {v['view']: v for v in report['views']}
        # Top view: annulus versus full disc. Revolve tessellation is 96-gonal.
        self.assertAlmostEqual(views['top']['iou'], (40 ** 2 - 12 ** 2) / 40 ** 2, delta=.01)
        # Side views cannot see a vertical bore.
        self.assertEqual(views['front']['iou'], 1.0)
        self.assertEqual(views['right']['iou'], 1.0)
        self.assertEqual(report['min_iou_view'], 'top')


class SurfaceDistance(unittest.TestCase):
    def test_closest_surface_matches_analytic_box_distances(self):
        mesh = box([40, 20, 10])
        points = np.array([[30, 0, 0], [25, 15, 10], [0, 0, 0], [0, 0, 5], [19, 9, 4.5], [-20, -10, -5]], float)
        expected = [10, math.sqrt(75), 5, 0, .5, 0]
        d, q, tri = svf.closest_surface(points, mesh)
        np.testing.assert_allclose(d, expected, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(q - points, axis=1), d, atol=1e-12)
        self.assertTrue(((tri >= 0) & (tri < 12)).all())

    def test_closest_surface_matches_brute_force_on_irregular_mesh(self):
        from trimesh.triangles import closest_point
        rng = np.random.default_rng(5)
        mesh = trimesh.creation.icosphere(subdivisions=3, radius=20)
        mesh.vertices = mesh.vertices * rng.uniform(.7, 1.3, (len(mesh.vertices), 1))
        # Add a large sliver to exercise mixed radius classes.
        mesh = trimesh.util.concatenate([mesh, trimesh.Trimesh([[-60, 0, 0], [60, 0, 0], [0, 1, 30]], [[0, 1, 2]])])
        points = rng.uniform(-50, 50, (60, 3))
        d, _, _ = svf.closest_surface(points, mesh, max_pairs=500)
        tri = mesh.triangles
        brute = [np.linalg.norm(closest_point(tri, np.repeat(p[None], len(tri), 0)) - p, axis=1).min() for p in points]
        np.testing.assert_allclose(d, brute, rtol=0, atol=1e-12)

    def test_concentric_spheres(self):
        outer = trimesh.creation.icosphere(subdivisions=5, radius=50)
        inner = trimesh.creation.icosphere(subdivisions=5, radius=48)
        s = svf.surface_metrics(inner, outer, 2048)
        self.assertAlmostEqual(s['chamfer_l1_mm'], 2, delta=.05)
        self.assertAlmostEqual(s['chamfer_l2_mm2'], 4, delta=.2)
        self.assertLess(s['hausdorff_sampled_mm'], 2.2)
        self.assertEqual(s['f_score']['1']['f_score'], 0)
        self.assertEqual(s['f_score']['5']['f_score'], 1)
        self.assertGreater(s['normal_consistency'], .999)
        self.assertGreater(s['normal_consistency_oriented'], .999)

    def test_identity_inversion_and_determinism(self):
        mesh = flange()
        original = mesh.vertices.copy()
        same = svf.surface_metrics(mesh, mesh, 1024)
        self.assertLess(same['chamfer_l1_mm'], 1e-9)
        self.assertTrue(all(v['f_score'] == 1 for v in same['f_score'].values()))
        self.assertEqual(same, svf.surface_metrics(mesh, mesh, 1024))
        flipped = mesh.copy()
        flipped.invert()
        inverted = svf.surface_metrics(flipped, mesh, 1024)
        self.assertGreater(inverted['normal_consistency'], .99)
        self.assertLess(inverted['normal_consistency_oriented'], -.99)
        self.assertTrue(np.array_equal(original, mesh.vertices))

    def test_f_score_monotonic_and_detects_plugged_bore(self):
        ring, plugged = flange(), flange(0)
        s = svf.surface_metrics(plugged, ring, 4096, (.5, 2, 6, 13))
        scores = [s['f_score'][k]['f_score'] for k in ('0.5', '2', '6', '13')]
        self.assertEqual(scores, sorted(scores))
        # Analytic expectations for the 96-gon fixture. Candidate points on the
        # two plug discs lie 12 - r from the bore wall, so beyond 2 mm for r < 10.
        n = 96
        plug_far = 2 * (n / 2) * 10 ** 2 * math.sin(2 * math.pi / n)
        expected_precision = 1 - plug_far / plugged.area
        # Reference bore-wall points at height z lie min(z, 30 - z) from the
        # plug discs, so all but 4 of its 30 mm are beyond 2 mm.
        bore_wall = n * 2 * 12 * math.sin(math.pi / n) * 30
        expected_recall = 1 - bore_wall * 26 / 30 / ring.area
        self.assertAlmostEqual(s['f_score']['2']['precision'], expected_precision, delta=.01)
        self.assertAlmostEqual(s['f_score']['2']['recall'], expected_recall, delta=.015)
        self.assertEqual(s['f_score']['13']['precision'], 1.0)
        # Farthest points: plug centre (12 mm from the bore wall) and bore-wall
        # mid-height (13 mm from the candidate's 25 mm neck wall).
        self.assertGreater(s['accuracy_candidate_to_reference']['max_mm'], 10)
        self.assertLessEqual(s['accuracy_candidate_to_reference']['max_mm'], 12 + 1e-9)
        self.assertGreater(s['completeness_reference_to_candidate']['max_mm'], 12.5)
        self.assertLessEqual(s['completeness_reference_to_candidate']['max_mm'], 13 + 1e-9)


class Report(unittest.TestCase):
    def test_compare_is_deterministic_and_non_mutating(self):
        cand, ref = flange(0), flange()
        a, b = cand.vertices.copy(), ref.vertices.copy()
        r1 = svf.compare(cand, ref, 1024, size_px=128)
        r2 = svf.compare(cand, ref, 1024, size_px=128)
        self.assertEqual(json.dumps(r1, sort_keys=True), json.dumps(r2, sort_keys=True))
        json.dumps(r1, allow_nan=False)
        self.assertTrue(np.array_equal(a, cand.vertices) and np.array_equal(b, ref.vertices))
        self.assertEqual(r1['method'], 'single_view_fidelity_v1')
        self.assertEqual(len(r1['silhouettes']['views']), len(svf.DEFAULT_VIEWS))
        self.assertFalse(any(v['touches_border'] for v in r1['silhouettes']['views']))

    def test_validation(self):
        mesh = box([1, 2, 3])
        for bad in (True, 10, 20001, 2048.0):
            with self.assertRaises(ValueError):
                svf.surface_metrics(mesh, mesh, bad)
        for bad in ((), (0,), (1, 1), (float('nan'),), (True,), tuple(range(1, 10))):
            with self.assertRaises(ValueError):
                svf.surface_metrics(mesh, mesh, 256, bad)
        broken = mesh.copy()
        broken.vertices[0] = [np.nan, 0, 0]
        with self.assertRaises(ValueError):
            svf.surface_metrics(broken, mesh, 256)
        flat = trimesh.Trimesh([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]], process=False)
        with self.assertRaisesRegex(ValueError, 'surface area'):
            svf.surface_metrics(flat, mesh, 256)
        for views in ((), [('a', 0, 0), ('a', 1, 1)], [('a', 0, 91)], [('a', float('inf'), 0)], [('a', 0)]):
            with self.assertRaises(ValueError):
                svf.silhouette_metrics(mesh, mesh, views, 64)
        for size in (8, 4096, 64.0):
            with self.assertRaises(ValueError):
                svf.render_silhouette(mesh, 0, 0, [0, 0, 0], 10, size)
        with self.assertRaises(ValueError):
            svf.closest_surface([[0, 0, np.inf]], mesh)

    def test_self_test(self):
        result = svf.self_test()
        self.assertFalse(result['actual_neural_inference'])
        self.assertEqual(result['shifted_box_iou'], .6)


class AcceptanceIntegration(unittest.TestCase):
    def test_reference_metrics_with_fixture_views_and_orientation(self):
        from tools.accept_triposr import axis_orientation_fidelity, fixture_views, reference_metrics
        from tools.engineering_fixture import generate
        from ezcad.hybrid import load_body
        import base64
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'fixture'
            generate(out)
            views = fixture_views(out / 'fixture.json')
            self.assertEqual(views, [('fixture_input', 35, 32), ('fixture_held_out', 125, 20)])
            raw = (out / 'reference.stl').read_bytes()
        reference, _ = load_body({'format': 'stl', 'source': base64.b64encode(raw).decode(), 'size_mm': 100})
        # Candidate: the reference lying on its side, then CAD-normalized again.
        lying = reference.copy()
        lying.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
        lying.apply_translation(-lying.bounds.mean(axis=0) + [0, 0, lying.extents[2] / 2])
        orientation = axis_orientation_fidelity(lying, reference, 1024)
        report = reference_metrics(lying, reference, 1024, views, orientation)
        fixed, aligned = report['fixed_axes'], report['orientation_aligned']
        names = [v['view'] for v in fixed['silhouettes']['views']]
        self.assertEqual(names[-2:], ['fixture_input', 'fixture_held_out'])
        self.assertLess(fixed['silhouettes']['mean_iou'], .8)
        self.assertGreater(aligned['silhouettes']['min_iou'], .99)
        self.assertLess(aligned['surface']['chamfer_l1_mm'], .05)
        self.assertGreater(fixed['surface']['chamfer_l1_mm'], 5)
        self.assertEqual(reference_metrics(reference, reference, 512, views)['fixed_axes']['silhouettes']['min_iou'], 1.0)

    def test_reconstruct_receipt_wiring_with_synthetic_engine_output(self):
        # The engine call is replaced by a synthetic GLB of the reference itself,
        # posed in glTF Y-up. This checks receipt wiring and axis handling only;
        # it is not neural inference.
        import argparse
        import base64
        import hashlib
        from unittest.mock import patch
        import tools.accept_triposr as acceptance
        from tools.engineering_fixture import generate, fixture_mesh
        mesh = fixture_mesh()
        mesh.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
        glb = mesh.export(file_type='glb')
        digest = hashlib.sha256(glb).hexdigest()
        raw = b'synthetic source bytes'
        result = {'glb': base64.b64encode(glb).decode(), 'artifact_sha256': digest,
                  'source_sha256': hashlib.sha256(raw).hexdigest(), 'quality': {'volume_mm3': 1.0},
                  'input_preparation': {'extraction': {'synthetic': True}}}
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / 'fixture'
            generate(fixture)
            args = argparse.Namespace(reference=fixture / 'reference.stl', samples=1024, fixture=fixture / 'fixture.json')
            with patch.object(acceptance, 'execute', return_value=result), contextlib.redirect_stdout(io.StringIO()):
                receipt = acceptance.reconstruct(args, {'source_revision': 'synthetic', 'checkpoint_sha256': 'synthetic'},
                                                 raw, 'cpu', 128, Path(tmp) / 'out')
            saved = json.loads((Path(tmp) / 'out' / 'receipt.json').read_text())
        metrics = receipt['reference_metrics']
        self.assertEqual(saved['reference_metrics'], json.loads(json.dumps(metrics)))
        fixed = metrics['fixed_axes']
        self.assertEqual([v['view'] for v in fixed['silhouettes']['views']][-2:], ['fixture_input', 'fixture_held_out'])
        self.assertGreater(fixed['silhouettes']['min_iou'], .99)
        self.assertLess(fixed['surface']['chamfer_l1_mm'], .05)
        self.assertEqual(fixed['surface']['f_score']['1']['f_score'], 1.0)
        self.assertIn('orientation_aligned', metrics)

    def test_fixture_views_rejects_non_orthographic(self):
        from tools.accept_triposr import fixture_views
        self.assertEqual(fixture_views(None), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.json'
            path.write_text(json.dumps({'input_camera': {'yaw_deg': 0, 'elevation_deg': 0, 'projection': 'perspective'}}))
            with self.assertRaises(ValueError):
                fixture_views(path)


if __name__ == '__main__':
    unittest.main()
