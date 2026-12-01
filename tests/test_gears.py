import math, unittest
from ezcad.gears import dimensions, gear_solid, pair
from ezcad.kernel import rebuild
class GearTests(unittest.TestCase):
    def test_dimensions(self):
        f=dict(teeth=24,pitch_size=2,width=8,bore=10)
        d=dimensions(f)
        self.assertEqual(d['pitch_diameter'],48)
        self.assertEqual(d['outer_diameter'],52)
        self.assertEqual(d['root_diameter'],43)
        self.assertEqual(pair(f,{**f,'teeth':48}),{'center_distance_mm':72,'driven_deg_per_driver_deg':-.5})
        self.assertAlmostEqual(dimensions({**f,'pitch_system':'dp','pitch_size':12.7})['module'],2)
    def test_solid(self):
        f=dict(id='g',type='gear',teeth=24,pitch_size=2,width=8,bore=10)
        s=rebuild({'version':1,'features':[f]})
        self.assertTrue(s.isValid())
        self.assertAlmostEqual(s.BoundingBox().xlen,52,places=5)
        self.assertAlmostEqual(s.BoundingBox().zlen,8,places=5)
        self.assertGreater(s.Volume(),math.pi*(21.5**2-5**2)*8*.99)
        self.assertLess(s.Volume(),math.pi*(26**2-5**2)*8)
    def test_invalid(self):
        with self.assertRaises(ValueError):dimensions(dict(teeth=24,pitch_size=2,width=8,bore=44))
