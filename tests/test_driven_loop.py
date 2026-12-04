import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from ezcad.loop_solver import fit_loop
from ezcad.mate_motion_math import advance
from test_loop_solver import fourbar, face

class DrivenLoopTests(unittest.TestCase):
    def test_incremental_crank(self):
        poses,pairs=fourbar()
        poses,r=fit_loop(poses,['a','b','c'],pairs,40)
        self.assertTrue(r['passed'])
        initial=poses['a'][0]
        for step in range(1,7):
            poses['a']=advance(*poses['a'],'rotate',[0,0,1],[0,0,0],5.)
            requested=poses['a']
            poses,r=fit_loop(poses,['b','c'],pairs,40)
            self.assertTrue(r['passed']);self.assertEqual(r['remaining_dof'],0)
            np.testing.assert_allclose(poses['a'][1],requested[1],atol=1e-10)
            self.assertLess((poses['a'][0]*requested[0].inv()).magnitude(),1e-10)
            self.assertLess(r['max_residual_mm_equivalent'],1e-5)
            print('step',step*5,'residual',r['max_residual_mm_equivalent'])
        self.assertAlmostEqual((poses['a'][0]*initial.inv()).magnitude(),np.pi/6,places=8)
        np.testing.assert_array_equal(poses['g'][1],np.zeros(3))

    def test_invalid_axial_drive(self):
        poses,pairs=fourbar();poses,r=fit_loop(poses,['a','b','c'],pairs,40)
        self.assertTrue(r['passed'])
        poses['a']=advance(*poses['a'],'slide',[0,0,1],[0,0,0],2.)
        _,r=fit_loop(poses,['b','c'],pairs,40)
        self.assertFalse(r['passed'])
        self.assertGreater(r['max_residual_mm_equivalent'],1.)

if __name__=='__main__':unittest.main()
