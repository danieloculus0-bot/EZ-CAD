import math
import unittest
from xml.etree import ElementTree as ET
import cadquery as cq
from ezcad.drawing_angles import resolve_angle, render_angle


class DrawingAngleTests(unittest.TestCase):
    def test_native_triangle_geometry_and_scale(self):
        part = cq.Workplane('XY').polyline([(0,0),(30,0),(10,10)]).close().extrude(5).val()
        pts = {tuple(v.Center().toTuple()[:2]) for v in part.Vertices()}
        self.assertEqual(pts,{(0,0),(30,0),(10,10)})
        for scale in (.5,1,2):
            v,a,b = [(x*scale,y*scale) for x,y in ((0,0),(30,0),(10,10))]
            d=resolve_angle(v,a,b,dict(plus=.25,minus=.125,precision=3))
            self.assertAlmostEqual(d['nominal_deg'],45)
            self.assertEqual((d['lower_text'],d['upper_text']),('44.875','45.250'))
            self.assertEqual(d['units'],'deg')
            self.assertNotIn('nominal_in',d)
            self.assertEqual(d['label'],'45.000° +0.250°/-0.125°')

    def test_obtuse_ref_and_invalid_limits(self):
        self.assertEqual(resolve_angle((0,0),(1,0),(-1,1),{})['label'],'135.00° (REF)')
        for spec in (dict(plus=91),dict(minus=91),dict(plus=.0001),dict(plus=float('nan')),dict(precision=True)):
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                resolve_angle((0,0),(1,0),(0,1),spec)
        for b in ((0,0),(1,0),(-1,0)):
            with self.subTest(b=b),self.assertRaises(ValueError):
                resolve_angle((0,0),(1,0),b,{})

    def test_arc_and_placement(self):
        d=resolve_angle((0,0),(1,0),(0,1),dict(plus=.5,minus=.5))
        root=ET.Element('svg')
        render_angle(root,'ang','TOP',d,((1,1),(2,1),(1,2)),(1.5,1),(0,0,3,3))
        g=root.find(".//*[@data-angle-dimension='ang']")
        ns='{http://www.w3.org/2000/svg}'
        pts=[tuple(map(float,p.split(','))) for p in g.find(ns+'polyline').get('points').split()]
        self.assertEqual(pts[0],(1.5,1))
        self.assertEqual(pts[-1],(1,1.5))
        self.assertTrue(all(abs(math.dist((1,1),p)-.5)<1e-6 for p in pts))
        self.assertEqual(g.find(ns+'text').text,'90.00° ±0.50°')
        with self.assertRaisesRegex(ValueError,'fit'):
            render_angle(root,'bad','TOP',d,((1,1),(2,1),(1,2)),(5,1),(0,0,3,3))
        self.assertEqual(len(root),1)
