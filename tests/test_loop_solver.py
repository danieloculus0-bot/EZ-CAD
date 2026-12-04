import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from ezcad.loop_solver import fit_loop


def face(kind,point,axis=(0,0,1)):
    return {'kind':kind,'point':np.array(point,dtype=float),'axis':np.array(axis,dtype=float)}


def fourbar():
    # 40 mm ground, 20 mm equal cranks, 40 mm coupler; non-singular parallelogram.
    a=face('cylinder',[0,0,0]);b=face('cylinder',[20,0,0]);c=face('cylinder',[40,0,0])
    plane=face('plane',[0,0,0]);joint={'kind':'coaxial'};seat={'kind':'flush'}
    R=Rotation.from_euler('z',60,degrees=True);p=R.apply([20,0,0])
    poses={'g':(Rotation.identity(),np.zeros(3)), 'a':(R,np.array([.3,-.4,.2])),
           'b':(Rotation.identity(),p+np.array([-.6,.5,.1])),
           'c':(R,np.array([40.4,.3,-.2]))}
    pairs=[('a',a,'g',a,joint),('b',a,'a',b,joint),('c',b,'b',c,joint),('c',a,'g',c,joint)]
    pairs += [(i,plane,'g',plane,seat) for i in ('a','b','c')]
    return poses,pairs


class ClosedLoopMath(unittest.TestCase):
    def test_fourbar(self):
        poses,pairs=fourbar();p,r=fit_loop(poses,['a','b','c'],pairs,40)
        self.assertTrue(r['passed']);self.assertEqual(r['remaining_dof'],1)
        self.assertLess(r['max_residual_mm_equivalent'],1e-5)
        np.testing.assert_array_equal(p['g'][1],poses['g'][1])
        print('fourbar',r)

    def test_inconsistent_loop(self):
        poses,pairs=fourbar()
        # The same two grounded mating planes cannot have two different offsets.
        pairs.append(('a',face('plane',[0,0,0]),'g',face('plane',[0,0,0]),{'kind':'offset','offset_mm':5}))
        _,r=fit_loop(poses,['a','b','c'],pairs,40)
        self.assertFalse(r['passed']);self.assertGreater(r['max_residual_mm_equivalent'],1)
        print('inconsistent',r)
