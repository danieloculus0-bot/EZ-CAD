import copy
import unittest
import cadquery as cq
from ezcad.drawing_export import execute
from ezcad.drawing_hole_references import references, resolve_reference
from test_drawing_native_export import model


class DrawingHoleReferencesTests(unittest.TestCase):
    def test_live_diameter_and_feature_identity(self):
        part=model()
        before=copy.deepcopy(part)
        first=resolve_reference(part,'h')
        self.assertAlmostEqual(first['diameter_in'],4/25.4,places=8)
        self.assertEqual(part,before)
        part['features'][-1]['diameter']=5
        second=resolve_reference(part,'h')
        self.assertAlmostEqual(second['diameter_in'],5/25.4,places=8)
        self.assertEqual(first['feature_id'],second['feature_id'])
        self.assertEqual(first['center_mm'],second['center_mm'])
        result=execute({'model':part,'format':'HOLE_DIMENSION_REFERENCES'})
        self.assertEqual(result['references'],[second])
        self.assertEqual(result['excluded'],[])

    def test_counterbore_measures_distinct_cylinders(self):
        part=model()
        part['features'][-1].update(hole_kind='counterbore',head_diameter=7,head_depth=1)
        self.assertAlmostEqual(resolve_reference(part,'h','head')['diameter_in'],7/25.4,places=8)
        self.assertAlmostEqual(resolve_reference(part,'h')['diameter_in'],4/25.4,places=8)

    def test_stale_suppressed_and_external_cylinder_rejected(self):
        part=model()
        solid=cq.Workplane('XY').box(25.4,12.7,6.35).val().translate((0,0,3.175))
        self.assertFalse(references(part,solid)['references'])
        with self.assertRaisesRegex(ValueError,'Stale'):
            resolve_reference(part,'h',shape=solid)
        boss=cq.Solid.makeCylinder(2,3,cq.Vector(0,0,3.35))
        self.assertFalse(references(part,boss)['references'])
        part['features'][-1]['suppressed']=True
        with self.assertRaisesRegex(ValueError,'Stale'):
            resolve_reference(part,'h')


    def test_verified_manufacturing_termination_and_heads(self):
        for kind in ('plain','counterbore','countersink'):
            for through in (False,True):
                with self.subTest(kind=kind,through=through):
                    part=model()
                    part['features'][-1].update(hole_kind=kind,head_diameter=7,head_depth=1,
                                                included_angle=90,depth=8 if through else 3)
                    bore=resolve_reference(part,'h')
                    geo=bore['manufacturing']
                    self.assertEqual(geo['termination'],'through' if through else 'blind')
                    if not through:self.assertAlmostEqual(geo['depth_in'],3/25.4)
                    if kind!='plain':self.assertAlmostEqual(geo['head_diameter_in'],7/25.4)
                    if kind=='counterbore':self.assertAlmostEqual(geo['head_depth_in'],1/25.4)
                    if kind=='countersink':self.assertAlmostEqual(geo['included_angle_deg'],90)
        part=model()
        part['features'][-1].update(hole_kind='tapped',pitch=.7,major_diameter=5)
        self.assertNotIn('manufacturing',resolve_reference(part,'h'))
