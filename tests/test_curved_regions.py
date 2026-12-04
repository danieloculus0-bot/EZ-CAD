import math
import unittest
from ezcad.kernel import rebuild

def model(outer,holes=()):
    return {'version':1,'units':'mm','features':[{'id':'s','type':'sketch','kind':'regions','plane':'XY',
        'regions':[{'id':'r','outer':outer,'holes':list(holes)}]},
        {'id':'e','type':'extrude','sketch':'s','distance':5,'region_ids':['r']}]}

class CurvedRegions(unittest.TestCase):
    def test_exact_annulus(self):
        m=model({'circle':[0,0,10]},[{'circle':[2,0,2]}])
        s=rebuild(m)
        self.assertTrue(s.isValid())
        self.assertAlmostEqual(s.Volume(),480*math.pi,places=5)
        self.assertEqual(sum(f.geomType()=='CYLINDER' for f in s.Faces()),2)

    def test_exact_semicircle(self):
        m=model({'start':[-10,0],'segments':[{'arc':[[0,10],[10,0]]},{'line':[-10,0]}]})
        s=rebuild(m)
        self.assertAlmostEqual(s.Volume(),250*math.pi,places=5)
        self.assertTrue(any(f.geomType()=='CYLINDER' for f in s.Faces()))

    def test_reject_crossing_hole(self):
        with self.assertRaisesRegex(ValueError,'strictly inside'):
            rebuild(model({'circle':[0,0,10]},[{'circle':[9,0,2]}]))
