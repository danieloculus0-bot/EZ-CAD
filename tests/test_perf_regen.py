"""PERF-1 exact cache regressions; no wall-clock claims until CI measures them."""
import copy
import math
import unittest
from unittest.mock import patch

import cadquery as cq
from ezcad import kernel
from ezcad.topology import prism_context, persistent_reference


def plate(thickness=10):
    return dict(version=1, units='in', features=[
        dict(id='s', type='sketch', kind='rectangle', plane='XY',
             x=0, y=0, w=80, h=40),
        dict(id='e', type='extrude', sketch='s', distance=thickness),
        dict(id='h', type='hole', plane='XY', x=25, y=0, diameter=4,
             start='surface', extent='through_all')])


class RebuildCache(unittest.TestCase):
    def setUp(self):
        kernel.clear_rebuild_cache()
        self.addCleanup(kernel.clear_rebuild_cache)

    def test_exact_hit_and_changed_dimension_miss(self):
        with patch.object(kernel, '_rebuild_resolved',
                          wraps=kernel._rebuild_resolved) as cold:
            a = kernel.rebuild(plate())
            b = kernel.rebuild(copy.deepcopy(plate()))
            self.assertEqual(cold.call_count, 1)
            c = kernel.rebuild(plate(12))
            self.assertEqual(cold.call_count, 2)
        self.assertIsNot(a, b)
        for shape, height in [(a, 10), (b, 10), (c, 12)]:
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(), (80*40-math.pi*4)*height, places=5)

    def test_geometry_and_references_match_uncached(self):
        model = plate()
        cold = kernel.rebuild(model, projection_receipts={}, holes={})
        kernel.rebuild(model)
        warm = kernel.rebuild(model)
        self.assertAlmostEqual(cold.Volume(), warm.Volume(), places=7)
        self.assertEqual(len(cold.Faces()), len(warm.Faces()))
        self.assertEqual(len(cold.Edges()), len(warm.Edges()))
        for selector in ('Faces', 'Edges'):
            def refs(shape):
                context = prism_context(model['features'], shape)
                return [persistent_reference(e, context)
                        for e in getattr(shape, selector)()]
            self.assertEqual(refs(cold), refs(warm))

    def test_cached_shape_isolated_from_mutating_callers(self):
        original = kernel.rebuild(plate())
        expected = original.Center().x
        original.move(cq.Location(cq.Vector(100, 0, 0)))
        first_hit = kernel.rebuild(plate())
        self.assertAlmostEqual(first_hit.Center().x, expected, places=6)
        first_hit.move(cq.Location(cq.Vector(-100, 0, 0)))
        self.assertAlmostEqual(kernel.rebuild(plate()).Center().x, expected, places=6)

    def test_receipt_requests_bypass_cache(self):
        model = plate()
        kernel.rebuild(model)
        projections, holes = {}, {}
        with patch.object(kernel, '_rebuild_resolved',
                          wraps=kernel._rebuild_resolved) as cold:
            kernel.rebuild(model, projection_receipts=projections, holes=holes)
            self.assertEqual(cold.call_count, 1)
        self.assertIn('s', projections)
        self.assertIn('h', holes)

    def test_failed_rebuild_never_cached(self):
        invalid = plate(-100)
        invalid['features'][1]['distance'] = 0
        with patch.object(kernel, '_rebuild_resolved',
                          wraps=kernel._rebuild_resolved) as cold:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    kernel.rebuild(invalid)
            self.assertEqual(cold.call_count, 2)

    def test_lru_bounded_and_recent_entry_retained(self):
        # Count actual cold executions; a minimal solid avoids timing flakiness.
        solid = cq.Workplane('XY').box(1, 1, 1).val()
        with patch.object(kernel, '_rebuild_resolved', return_value=solid) as cold:
            for thickness in range(1, 33):
                kernel.rebuild(plate(thickness))
            kernel.rebuild(plate(1))
            kernel.rebuild(plate(33))
            kernel.rebuild(plate(1))
            self.assertEqual(cold.call_count, 33)
            kernel.rebuild(plate(2))
            self.assertEqual(cold.call_count, 34)
            self.assertEqual(len(kernel._REBUILD_CACHE), 32)

    def test_external_and_non_native_documents_not_eligible(self):
        for feature in ('component', 'imported_solid', 'faceted_brep',
                        'mesh_body', 'sheet_face', 'surface_patch'):
            model = dict(version=1, features=[dict(id='x', type=feature)])
            self.assertIsNone(kernel._rebuild_cache_key(model))


if __name__ == '__main__':
    unittest.main()
