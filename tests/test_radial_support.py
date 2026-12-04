import math
import unittest
from copy import deepcopy
from ezcad.agent import execute
from ezcad.radial_support import plan_radial,place_radial
from ezcad.kernel import rebuild
from ezcad.motion import Assembly

def housing(rx=0,ry=0,rz=0):
    return {'version':1,'units':'in','features':[{'type':'component','id':'housing',
        'rx':rx,'ry':ry,'rz':rz,'tx':3,'ty':7,'tz':11,
        'document':{'version':1,'features':[
            {'type':'sketch','id':'s','kind':'rectangle','x':0,'y':0,'w':40,'h':40},
            {'type':'extrude','id':'e','sketch':'s','distance':15},
            {'type':'hole','id':'h','plane':'XY','x':0,'y':0,'offset':15,'diameter':20,'depth':15}]}}]}

ARGS=dict(outer_diameter_mm=19.95,bore_diameter_mm=10,width_mm=8,seat_offset_mm=3,
          shaft_diameter_mm=9.95,entry_overhang_mm=4,exit_overhang_mm=6)

class RadialSupportTests(unittest.TestCase):
    def test_oriented_native_placement(self):
        for angles in ((0,0,0),(31,47,12),(90,0,0)):
            with self.subTest(angles=angles):
                m=housing(*angles);old=deepcopy(m)
                r=execute(dict(version=1,operation='radial_support_place',model=m,
                    parameters=dict(component_id='housing',feature_id='h',prefix='rad',**ARGS)))
                self.assertEqual(m,old)
                self.assertEqual(r['model']['units'],'in')
                self.assertEqual(len(rebuild(r['model']).Solids()),3)
                self.assertAlmostEqual(r['housing_clearance_mm'],.05,places=5)
                self.assertAlmostEqual(r['shaft_clearance_mm'],.05,places=5)
                self.assertAlmostEqual(r['volumes_mm3']['rad-bushing'],math.pi/4*(19.95**2-10**2)*8,places=4)
                self.assertAlmostEqual(r['volumes_mm3']['rad-shaft'],math.pi/4*9.95**2*25,places=4)
                p=Assembly(r['model'],rebuild).pose()
                for key,offset,length in (('rad-bushing',3,8),('rad-shaft',-4,25)):
                    expected=[o+(offset+length/2)*d for o,d in zip(r['origin_mm'],r['direction'])]
                    self.assertLess(math.dist(p[key].Center().toTuple(),expected),1e-5)
                self.assertTrue(r['collision_verified'])

    def test_shaft_and_bearing_envelope(self):
        r=place_radial(housing(),'housing','h','s',kind='shaft',shaft_diameter_mm=19.95)
        self.assertEqual(r['component_ids'],['s-shaft'])
        r=place_radial(housing(),'housing','h','b',kind='bearing_envelope',**ARGS)
        self.assertFalse(r['bearing_internals_modeled'])
        self.assertEqual(r['component_ids'],['b-bearing_envelope','b-shaft'])

    def test_invalid_fit_and_axial_seat(self):
        for change in ({'outer_diameter_mm':20.1},{'outer_diameter_mm':19},
                       {'seat_offset_mm':8},{'shaft_diameter_mm':10.1}):
            with self.assertRaises(ValueError):
                plan_radial(housing(),'housing','h',**{**ARGS,**change})
        m=housing();m['features'][0]['document']['features'][-1]['depth']=5
        with self.assertRaisesRegex(ValueError,'through-bore'):
            plan_radial(m,'housing','h',**ARGS)

    def test_obstruction_transaction(self):
        m=housing()
        blocker=deepcopy(m['features'][0]);blocker.update(id='blocker',tz=26)
        blocker['document']['features'].pop()
        blocker['document']['features'][1]['distance']=5
        m['features'].append(blocker);old=deepcopy(m)
        with self.assertRaisesRegex(ValueError,'interference'):
            place_radial(m,'housing','h','rad',**ARGS)
        self.assertEqual(m,old)
