import math, unittest
from ezcad.gears import dimensions, gear_solid, pair, place_pair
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
    def test_native_pair_placement(self):
        from ezcad.motion import Assembly
        from ezcad.agent import execute
        from test_motion import part
        model={'version':1,'units':'in','features':[{'type':'component','id':'support','document':part(),'tz':-20}]}
        gear=dict(teeth=24,pitch_size=2,width=8,bore=10)
        mate={**gear,'teeth':48,'width':12}
        args=dict(parent='support',driver_id='pinion',driven_id='wheel',center_mm=[10,20,20],bearing_deg=90)
        r=execute(dict(version=1,operation='gear_pair_place',model=model,gear=gear,mate=mate,parameters=args))
        self.assertEqual(len(model['features']),1)
        self.assertEqual(r['model']['units'],'in')
        self.assertAlmostEqual(r['centers_mm'][1][0],10)
        self.assertAlmostEqual(r['centers_mm'][1][1],92)
        self.assertEqual(r['centers_mm'][1][2],18)
        self.assertAlmostEqual((270-r['phase_deg'][1])%7.5,3.75)
        self.assertEqual(r['properties']['solid_count'],3)
        self.assertFalse(r['collision_verified'])
        a=Assembly(r['model'],rebuild)
        before=a.pose()
        after=a.pose({'pinion':30})
        _,values=a.frames({'pinion':30})
        self.assertEqual(values['wheel'],-15)
        for key in ('pinion','wheel'):
            self.assertAlmostEqual(before[key].Center().x,after[key].Center().x,places=5)
            self.assertAlmostEqual(before[key].Center().y,after[key].Center().y,places=5)
            self.assertAlmostEqual(before[key].Center().z,after[key].Center().z,places=5)
            self.assertAlmostEqual(before[key].Volume(),after[key].Volume(),places=5)
        with self.assertRaisesRegex(ValueError,'pitch'):
            place_pair(model,gear,{**mate,'pitch_size':3},**args)
        with self.assertRaisesRegex(ValueError,'support'):
            place_pair(model,gear,mate,**{**args,'parent':'unknown'})
        with self.assertRaisesRegex(ValueError,'new component'):
            place_pair(model,gear,mate,**{**args,'driver_id':'support'})

    def test_invalid(self):
        with self.assertRaises(ValueError):dimensions(dict(teeth=24,pitch_size=2,width=8,bore=44))
