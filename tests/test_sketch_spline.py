import json
import unittest
from ezcad.kernel import rebuild, profile

class SplineProfile(unittest.TestCase):
    def test_periodic_native_curve(self):
        s={'id':'s','type':'sketch','kind':'spline','plane':'XY','spline_poles':[[0,0],[10,0],[10,10],[0,10]]}
        wire=profile(s).val()
        self.assertTrue(wire.IsClosed())
        self.assertEqual(wire.Edges()[0].geomType(),'BSPLINE')
        m={'version':1,'units':'mm','features':[s,{'id':'e','type':'extrude','sketch':'s','distance':3}]}
        solid=rebuild(m)
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(),203.3333,delta=.02)
        s['spline_poles']=[[2*x,2*y] for x,y in s['spline_poles']]
        edited=rebuild(json.loads(json.dumps(m)))
        self.assertAlmostEqual(edited.Volume(),solid.Volume()*4,delta=.15)
    def test_invalid_control_count(self):
        with self.assertRaises(ValueError):profile({'kind':'spline','spline_poles':[[0,0],[1,0],[0,1]]})
