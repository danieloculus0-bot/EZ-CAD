import unittest
from copy import deepcopy
from ezcad.closed_loop import solve_loop,refresh_loop,remove_loop
from ezcad.kernel import rebuild
from test_assembly_mates import model,face,box

class NativeLoopTests(unittest.TestCase):
    def test_native_cycle_and_ground(self):
        m=model()
        m['features'].append({'id':'third','type':'component','document':box(),'tx':50,'tz':40})
        def seat(a,b,offset):
            return {'moving_id':a,'moving_ref':face(m,a,[0,0,1]),'fixed_id':b,
                    'fixed_ref':face(m,b,[0,0,1]),'kind':'offset','offset_mm':offset}
        specs=[seat('moving','fixed',10),seat('third','moving',10),seat('fixed','third',-20)]
        old=deepcopy(m)
        r=solve_loop(m,['fixed'],specs,True)
        self.assertTrue(r['passed']);self.assertTrue(r['collision_verified'])
        self.assertEqual(m,old)
        self.assertEqual(r['model']['features'][0],m['features'][0])
        self.assertEqual(len(rebuild(r['model']).Solids()),3)
        self.assertIn('closed_loop',refresh_loop(r['model']))
        self.assertNotIn('closed_loop',remove_loop(r['model'])['model'])
        specs[-1]['offset_mm']=-25
        r=solve_loop(m,['fixed'],specs,True)
        self.assertFalse(r['passed']);self.assertIsNone(r['model'])
        self.assertEqual(m,old)
