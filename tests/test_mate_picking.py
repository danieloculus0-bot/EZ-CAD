import unittest
import math
from ezcad.assembly_mates import faces,pick_geometry
from test_assembly_mates import model
from ezcad.agent import execute

class MatePickingTests(unittest.TestCase):
    def test_occurrence_reference_and_world_transform(self):
        m=model()
        m['features'][1].update(tx=30,ty=7,tz=20,rz=90)
        r=execute({'version':1,'operation':'mate_pick_geometry','model':m})
        rows=r['face_meshes']
        self.assertEqual(len(rows),12)
        self.assertGreater(r['triangle_count'],0)
        for ident in ('fixed','moving'):
            expected=[x['reference'] for x in faces(m,ident)['faces']]
            actual=[x for x in rows if x['component_id']==ident]
            self.assertEqual(len(actual),6)
            self.assertTrue(all(x['ref'] in expected for x in actual))
        pts=[p for x in rows if x['component_id']=='moving' for p in x['vertices']]
        self.assertAlmostEqual(min(p[0] for p in pts),25)
        self.assertAlmostEqual(max(p[0] for p in pts),35)
        self.assertAlmostEqual(min(p[1] for p in pts),2)
        self.assertAlmostEqual(max(p[1] for p in pts),12)
        self.assertAlmostEqual(min(p[2] for p in pts),20)
        self.assertAlmostEqual(max(p[2] for p in pts),30)
