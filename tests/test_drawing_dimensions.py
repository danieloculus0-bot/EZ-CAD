import unittest
import cadquery as cq
from ezcad.drawing_dimensions import resolve_dimensions


class DrawingDimensionTests(unittest.TestCase):
    def test_regenerate_and_tolerance(self):
        spec = [{'id':'d1','component_id':'a','axis':'X','plus':.005,'minus':.002}]
        pose = {'a':cq.Workplane('XY').box(25.4,12.7,6.35).val()}
        first = resolve_dimensions(pose,spec)[0]
        self.assertEqual(first['label'],'1.000 +0.005/-0.002')
        pose['a'] = cq.Workplane('XY').box(50.8,12.7,6.35).val()
        self.assertAlmostEqual(resolve_dimensions(pose,spec)[0]['nominal_in'],2)
        self.assertEqual(spec[0]['id'],'d1')

    def test_assembly_extent_includes_placement(self):
        box = cq.Workplane('XY').box(25.4,12.7,6.35).val()
        pose = {'a':box,'b':box.translate((50.8,0,0))}
        result = resolve_dimensions(pose,[{'id':'d','axis':'X'}])[0]
        self.assertAlmostEqual(result['nominal_in'],3)
        self.assertEqual(result['label'],'3.000 (REF)')

    def test_reject_stale_and_invalid_tolerance(self):
        pose = {'a':cq.Workplane('XY').box(25.4,12.7,6.35).val()}
        for spec in ({'id':'d','axis':'X','component_id':'missing'},
                     {'id':'d','axis':'X','minus':2},
                     {'id':'d','axis':'X','plus':float('nan')}):
            with self.assertRaises(ValueError):
                resolve_dimensions(pose,[spec])
