import math
import unittest
import cadquery as cq
from ezcad.region_curves import wire,curved_solid

class MixedCurves(unittest.TestCase):
    def test_ellipse(self):
        for plane in ('XY','XZ','YZ'):
            p=cq.Plane.named(plane)
            loop={'ellipse':[2,3,5,2,30]}
            w=wire(loop,p)
            self.assertEqual(w.Edges()[0].geomType(),'ELLIPSE')
            s=curved_solid(loop,[],p,3)
            self.assertTrue(s.isValid())
            self.assertAlmostEqual(s.Volume(),30*math.pi,places=5)
    def test_bezier_line(self):
        loop={'start':[0,0],'segments':[{'bezier':[[0,2],[4,2],[4,0]]},{'line':[0,0]}]}
        p=cq.Plane.named('XY')
        w=wire(loop,p)
        self.assertTrue(w.IsClosed())
        self.assertIn('BEZIER',[e.geomType() for e in w.Edges()])
        s=curved_solid(loop,[],p,3)
        self.assertTrue(s.isValid())
        self.assertAlmostEqual(s.Volume(),14.4,places=5)
