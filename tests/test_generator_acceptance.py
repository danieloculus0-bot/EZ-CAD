"""Generator acceptance harness: metrics proven on analytic perturbations.

All candidates here are synthetic. No neural model or weights are involved.
"""
import math
import unittest

import numpy as np
import trimesh

from ezcad import generator_acceptance as ga

SAMPLES = 2048


def evaluate(candidate, reference, **kw):
    kw.setdefault('samples', SAMPLES)
    return ga.evaluate(candidate, reference, **kw)['metrics']


def to_glb(mesh):
    """Export a CAD Z-up mesh as GLB in glTF Y-up, like EZ-CAD GLB export."""
    m = mesh.copy()
    m.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    return m.export(file_type='glb')


class Corpus(unittest.TestCase):
    def test_corpus_frozen_and_analytic(self):
        entries = ga.corpus()
        self.assertEqual(set(entries), set(ga.CORPUS_FINGERPRINTS))
        for name, entry in entries.items():
            with self.subTest(name=name):
                mesh = entry['mesh']
                self.assertEqual(entry['fingerprint'], ga.CORPUS_FINGERPRINTS[name])
                topo = ga.topology(mesh)
                self.assertTrue(topo['watertight'])
                self.assertTrue(topo['winding_consistent'])
                self.assertTrue(topo['is_volume'])
                self.assertEqual(topo['components'], 1)
                self.assertEqual(topo['boundary_edges'], 0)
                self.assertEqual(topo['nonmanifold_edges'], 0)
                self.assertEqual(topo['degenerate_faces'], 0)
                self.assertEqual(topo['euler_number'], 2 - 2 * entry['genus'])
                tol = entry['discretization_rel_tol']
                self.assertGreater(topo['volume_mm3'], 0)
                self.assertLessEqual(abs(topo['volume_mm3'] / entry['analytic_volume_mm3'] - 1), tol)
                self.assertLessEqual(abs(topo['area_mm2'] / entry['analytic_area_mm2'] - 1), tol)
        box = entries['box_100x60x40']['mesh']
        self.assertEqual(box.volume, 240000.0)
        self.assertEqual(box.area, 24800.0)

    def test_corpus_independent_of_library_generators(self):
        # Rebuilding gives identical bytes; it does not use trimesh.creation.
        self.assertEqual(ga.mesh_fingerprint(ga.make_uv_sphere(50.0)),
                         ga.CORPUS_FINGERPRINTS['sphere_r50'])
        v = ga.make_uv_sphere(50.0).vertices
        np.testing.assert_allclose(np.linalg.norm(v, axis=1), 50.0, rtol=0, atol=1e-12)


class Distances(unittest.TestCase):
    def test_pruned_distance_equals_brute_force(self):
        mesh = ga.make_cylinder(30.0, 80.0, 24)
        rng = np.random.Generator(np.random.PCG64(7))
        points = np.concatenate([rng.uniform(-60, 120, (300, 3)),
                                 ga.sample_surface(mesh, 100, 3) + rng.normal(0, .5, (100, 3)),
                                 [[0, 0, 40], [500, 0, 0], [30, 0, 0]]])
        fast, closest = ga.SurfaceDistance(mesh).query(points, return_points=True)
        tri = mesh.triangles
        brute = np.array([np.linalg.norm(trimesh.triangles.closest_point(
            tri, np.repeat(p[None], len(tri), 0)) - p, axis=1).min() for p in points])
        np.testing.assert_allclose(fast, brute, rtol=0, atol=1e-10)
        np.testing.assert_allclose(np.linalg.norm(closest - points, axis=1), fast, atol=1e-10)

    def test_rms_radius_closed_form(self):
        mesh = ga.corpus()['box_100x60x40']['mesh']
        dense = ga.sample_surface(mesh, 50_000, 11)
        c = ga.surface_centroid(mesh.vertices, mesh.faces)
        estimate = math.sqrt(((dense - c) ** 2).sum(axis=1).mean())
        self.assertAlmostEqual(ga.rms_radius(mesh.vertices, mesh.faces) / estimate, 1, delta=3e-3)
        np.testing.assert_allclose(c, [0, 0, 20], atol=1e-12)
        sphere = ga.make_uv_sphere(50.0)
        self.assertAlmostEqual(ga.rms_radius(sphere.vertices, sphere.faces), 50.0, delta=0.05)

    def test_sampling_deterministic(self):
        mesh = ga.corpus()['torus_R40_r12']['mesh']
        np.testing.assert_array_equal(ga.sample_surface(mesh, 100, 5), ga.sample_surface(mesh, 100, 5))
        self.assertFalse(np.array_equal(ga.sample_surface(mesh, 100, 5), ga.sample_surface(mesh, 100, 6)))


class Metrics(unittest.TestCase):
    def test_identity(self):
        m = evaluate(ga.corpus()['torus_R40_r12']['mesh'], 'torus_R40_r12', alignment='none')
        d = m['deviation']
        self.assertLess(d['chamfer_l1_mm'], 1e-9)
        self.assertLess(d['hausdorff_mm'], 1e-9)
        self.assertTrue(all(r['completeness'] == 1 and r['accuracy'] == 1 for r in d['coverage']))
        self.assertEqual(m['physical_scale']['status'], 'physical_match')
        self.assertTrue(m['physical_scale']['physical_scale_verified'])
        self.assertAlmostEqual(m['volume']['relative_error_vs_reference_mesh'], 0, places=12)

    def test_concentric_sphere_offset_gives_analytic_chamfer(self):
        for offset in (0.5, 2.0, 5.0):
            with self.subTest(offset=offset):
                m = evaluate(ga.make_uv_sphere(50.0 + offset), 'sphere_r50', alignment='none',
                             thresholds_mm=[offset / 2, offset * 1.5])
                d = m['deviation']
                # Facets of equally tessellated concentric spheres are offset by
                # offset*cos(half facet angle); error < 0.1% of the offset.
                self.assertAlmostEqual(d['chamfer_l1_mm'], offset, delta=1e-3 * offset)
                self.assertAlmostEqual(d['chamfer_rms_mm'], offset, delta=1e-3 * offset)
                self.assertAlmostEqual(d['hausdorff_mm'], offset, delta=1e-3 * offset)
                self.assertEqual([r['completeness'] for r in d['coverage']], [0.0, 1.0])
                self.assertEqual([r['accuracy'] for r in d['coverage']], [0.0, 1.0])
                ps = m['physical_scale']
                self.assertEqual(ps['status'], 'physical_mismatch')
                self.assertAlmostEqual(ps['rms_radius_ratio'], (50 + offset) / 50, places=12)
                self.assertFalse(ps['physical_scale_verified'])
        # Within a 1% scale tolerance a 0.25 mm offset still matches physically.
        m = evaluate(ga.make_uv_sphere(50.25), 'sphere_r50', alignment='none')
        self.assertEqual(m['physical_scale']['status'], 'physical_match')

    def test_scale_normalization(self):
        m = evaluate(ga.make_uv_sphere(52.0), 'sphere_r50', scale='rms_radius')
        self.assertAlmostEqual(m['alignment']['scale_factor'], 50 / 52, places=12)
        self.assertLess(m['deviation']['chamfer_l1_mm'], 1e-9)
        self.assertEqual(m['physical_scale']['status'], 'normalized_not_physical')
        self.assertFalse(m['physical_scale']['physical_scale_verified'])
        half = ga.corpus()['box_100x60x40']['mesh'].copy()
        half.apply_scale(0.5)
        half.apply_translation([7, 8, 9])
        m = evaluate(half, 'box_100x60x40', scale='longest_extent')
        self.assertAlmostEqual(m['alignment']['scale_factor'], 2.0, places=12)
        self.assertLess(m['deviation']['chamfer_l1_mm'], 1e-9)
        self.assertAlmostEqual(m['physical_scale']['rms_radius_ratio'], 0.5, places=12)

    def test_translation_and_axis_rotation_recovered(self):
        moved = ga.corpus()['box_100x60x40']['mesh'].copy()
        moved.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
        moved.apply_translation([12, -30, 4])
        fixed = evaluate(moved, 'box_100x60x40', alignment='none')
        centered = evaluate(moved, 'box_100x60x40', alignment='centroid')
        axes = evaluate(moved, 'box_100x60x40', alignment='axes')
        self.assertGreater(fixed['deviation']['chamfer_l1_mm'], 5)
        self.assertGreater(centered['deviation']['chamfer_l1_mm'], 1)
        self.assertLess(axes['deviation']['chamfer_l1_mm'], 1e-9)
        search = axes['alignment']['rotation_search']
        self.assertEqual(search['trials'], 24)
        self.assertAlmostEqual(np.linalg.det(search['rotation_matrix']), 1)
        # Input mesh is never modified by alignment.
        self.assertGreater(abs(moved.bounds[0][0] - (-50)), 1)

    def test_icp_recovers_small_rotation(self):
        tilted = ga.corpus()['box_100x60x40']['mesh'].copy()
        tilted.apply_transform(trimesh.transformations.rotation_matrix(math.radians(8), [.3, .2, 1]))
        axes = evaluate(tilted, 'box_100x60x40', alignment='axes')
        icp = evaluate(tilted, 'box_100x60x40', alignment='axes_icp')
        self.assertGreater(axes['deviation']['chamfer_l1_mm'], 1)
        self.assertLess(icp['deviation']['chamfer_l1_mm'], 0.02)
        self.assertTrue(icp['alignment']['icp']['accepted'])
        self.assertAlmostEqual(icp['alignment']['icp']['determinant'], 1, places=9)

    def test_missing_top_face_completeness_is_analytic(self):
        box = ga.corpus()['box_100x60x40']['mesh']
        top = [i for i, f in enumerate(box.faces) if np.all(box.vertices[f][:, 2] == 40)]
        self.assertEqual(len(top), 2)
        opened = trimesh.Trimesh(box.vertices, np.delete(box.faces, top, axis=0), process=False)
        tau = 5.0
        m = ga.evaluate(opened, 'box_100x60x40', alignment='none', thresholds_mm=[tau],
                        samples=4096)['metrics']
        row = m['deviation']['coverage'][0]
        # Top-face points farther than tau from the rim are uncovered.
        expected = 1 - (100 - 2 * tau) * (60 - 2 * tau) / 24800
        self.assertAlmostEqual(row['completeness'], expected, delta=0.02)
        self.assertEqual(row['accuracy'], 1.0)
        self.assertGreater(m['deviation']['hausdorff_mm'], 28)
        self.assertLessEqual(m['deviation']['hausdorff_mm'], 30 + 1e-9)
        topo = m['candidate']['topology']
        self.assertFalse(topo['watertight'])
        self.assertEqual(topo['boundary_edges'], 4)
        self.assertEqual(topo['euler_number'], 1)
        self.assertIsNone(topo['volume_mm3'])
        self.assertIsNone(m['volume']['candidate_aligned_mm3'])

    def test_extra_component_lowers_accuracy(self):
        box = ga.corpus()['box_100x60x40']['mesh']
        stray = ga.make_box((10, 10, 10))
        stray.apply_translation([300, 0, 0])
        both = trimesh.util.concatenate([box, stray])
        m = ga.evaluate(both, 'box_100x60x40', alignment='none', thresholds_mm=[1.0],
                        samples=4096)['metrics']
        self.assertEqual(m['candidate']['topology']['components'], 2)
        row = m['deviation']['coverage'][0]
        self.assertEqual(row['completeness'], 1.0)
        self.assertAlmostEqual(row['accuracy'], 1 - 600 / 25400, delta=0.01)
        self.assertGreater(m['deviation']['hausdorff_mm'], 200)

    def test_flipped_winding_detected_distance_unsigned(self):
        box = ga.corpus()['box_100x60x40']['mesh']
        faces = box.faces.copy()
        faces[:3] = faces[:3, ::-1]
        flipped = trimesh.Trimesh(box.vertices, faces, process=False)
        m = evaluate(flipped, 'box_100x60x40', alignment='none')
        topo = m['candidate']['topology']
        self.assertTrue(topo['watertight'])
        self.assertFalse(topo['winding_consistent'])
        self.assertFalse(topo['is_volume'])
        self.assertLess(m['deviation']['chamfer_l1_mm'], 1e-9)

    def test_deterministic_and_input_unchanged(self):
        mesh = ga.make_uv_sphere(51.0, 40, 20)
        before = mesh.vertices.copy()
        a = ga.evaluate(mesh, 'sphere_r50', alignment='axes', samples=512)
        b = ga.evaluate(mesh, 'sphere_r50', alignment='axes', samples=512)
        self.assertEqual(a['metrics'], b['metrics'])
        self.assertEqual(a['metrics_sha256'], b['metrics_sha256'])
        np.testing.assert_array_equal(before, mesh.vertices)
        self.assertFalse(a['actual_neural_inference'])
        c = ga.evaluate(mesh, 'sphere_r50', alignment='axes', samples=600)
        self.assertNotEqual(a['metrics_sha256'], c['metrics_sha256'])

    def test_rejects_invalid_input(self):
        box = ga.corpus()['box_100x60x40']['mesh']
        bad = trimesh.Trimesh(box.vertices.copy(), box.faces, process=False)
        bad.vertices[0, 0] = np.nan
        cases = [lambda: ga.evaluate(bad, 'box_100x60x40'),
                 lambda: ga.evaluate(box, 'no_such_shape'),
                 lambda: ga.evaluate(box, box, alignment='free'),
                 lambda: ga.evaluate(box, box, scale='bbox'),
                 lambda: ga.evaluate(box, box, samples=0),
                 lambda: ga.evaluate(box, box, thresholds_mm=[0]),
                 lambda: ga.evaluate(box, box, scale_tolerance=2),
                 lambda: ga.load_mesh(b'x' * 10, 'step')]
        for i, case in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                case()


class GateAndBenchmark(unittest.TestCase):
    def test_gate(self):
        ok = ga.evaluate(ga.corpus()['box_100x60x40']['mesh'], 'box_100x60x40', samples=SAMPLES)
        self.assertTrue(ga.gate(ok)['passed'])
        far = ga.evaluate(ga.make_uv_sphere(55.0), 'sphere_r50', samples=SAMPLES)
        result = ga.gate(far)
        self.assertFalse(result['passed'])
        failed = {c['check'] for c in result['checks'] if not c['passed']}
        self.assertEqual(failed, {'chamfer_l1_mm', 'completeness', 'accuracy'})
        normalized = ga.evaluate(ga.make_uv_sphere(55.0), 'sphere_r50', scale='rms_radius',
                                 samples=SAMPLES)
        self.assertTrue(ga.gate(normalized)['passed'])
        strict = ga.gate(normalized, {'require_physical_scale': True})
        self.assertFalse(strict['passed'])
        self.assertEqual([c['check'] for c in strict['checks'] if not c['passed']], ['physical_scale'])

    def test_benchmark_glb_timing_and_determinism(self):
        box = ga.corpus()['box_100x60x40']['mesh']
        glb = to_glb(box)
        report = ga.benchmark(lambda: glb, 'box_100x60x40', repeats=3, alignment='none',
                              samples=SAMPLES)
        runtime = report['runtime']
        self.assertEqual(runtime['repeats'], 3)
        self.assertEqual(len(runtime['generator_wall_s']), 3)
        self.assertTrue(all(t >= 0 for t in runtime['generator_wall_s']))
        self.assertLessEqual(runtime['generator_min_s'], runtime['generator_median_s'])
        self.assertLessEqual(runtime['generator_median_s'], runtime['generator_max_s'])
        self.assertGreater(runtime['metric_wall_s'], 0)
        self.assertTrue(runtime['deterministic_output'])
        # GLB Y-up is converted back to CAD Z-up on load: no pose error.
        self.assertLess(report['metrics']['deviation']['chamfer_l1_mm'], 1e-5)
        outputs = iter([box, ga.make_box((100, 60, 41))])
        varied = ga.benchmark(lambda: next(outputs), 'box_100x60x40', repeats=2,
                              samples=256)
        self.assertFalse(varied['runtime']['deterministic_output'])
        with self.assertRaises(ValueError):
            ga.benchmark(lambda: glb, 'box_100x60x40', repeats=0)

    def test_cli_self_test(self):
        from tools.generator_benchmark import self_test
        result = self_test(samples=1024)
        self.assertTrue(result['passed'], result)
        self.assertFalse(result['actual_neural_inference'])


if __name__ == '__main__':
    unittest.main()
