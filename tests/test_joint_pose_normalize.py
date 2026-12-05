import unittest
import numpy as np
from ezcad.joint_pose_normalize import fit_segment,apply_segment


class JointPoseNormalize(unittest.TestCase):
    def fixture(self):
        a={'a':[0.,0.,0.],'b':[10.,0.,0.],'side':[4.,2.,0.],'check':[7.,0.,1.5]}
        # 90 degree rotation about Z followed by 90 degrees of axial twist.
        R=np.array([[0.,0.,1.],[1.,0.,0.],[0.,1.,0.]])
        t=np.array([3.,-4.,8.])
        b={k:R@v+t for k,v in a.items()}
        return a,b,R,t

    def test_rigid_segment_recovers_rotation_and_preserves_distance(self):
        a,b,R,t=self.fixture()
        fit=fit_segment(a,b,['a','b'],'side','check')
        points=np.array([[3.,1.,.7],[9.,-1.,0.]])
        result=apply_segment(fit,points@R.T+t)
        np.testing.assert_allclose(result,points,atol=1e-12)
        self.assertAlmostEqual(np.linalg.det(fit['rotation']),1.)
        self.assertEqual(fit['scale'],1.)
        self.assertLess(fit['holdout_relative'],1e-12)
        self.assertFalse(fit['articulation_output'])

    def test_length_and_holdout_conflict(self):
        a,b,R,t=self.fixture();b['b']=R@np.array([11.,0.,0.])+t
        with self.assertRaisesRegex(ValueError,'length'):fit_segment(a,b,['a','b'],'side','check')
        a,b,R,t=self.fixture();b['check']+=np.array([0.,0.,2.])
        with self.assertRaisesRegex(ValueError,'geometry conflict'):fit_segment(a,b,['a','b'],'side','check')

    def test_collinear_twist_and_holdout_rejected(self):
        a,b,R,t=self.fixture();a['side']=[4.,0.,0.]
        with self.assertRaisesRegex(ValueError,'twist'):fit_segment(a,b,['a','b'],'side','check')
        a,b,R,t=self.fixture();a['check']=[7.,0.,0.]
        with self.assertRaisesRegex(ValueError,'Holdout'):fit_segment(a,b,['a','b'],'side','check')

    def test_adjacent_segments_can_bend_independently(self):
        canonical={'a':[0.,0.,0.],'b':[10.,0.,0.],'c':[16.,0.,0.],
                   's1':[4.,2.,0.],'h1':[7.,0.,1.5],'s2':[12.,1.,0.],'h2':[15.,0.,1.]}
        R=np.array([[0.,-1.,0.],[1.,0.,0.],[0.,0.,1.]])
        posed={k:np.array(v) for k,v in canonical.items()}
        for k in ('c','s2','h2'):posed[k]=posed['b']+R@(posed[k]-posed['b'])
        first=fit_segment(canonical,posed,['a','b'],'s1','h1')
        second=fit_segment(canonical,posed,['b','c'],'s2','h2')
        np.testing.assert_allclose(apply_segment(first,[posed['b']]),[[10,0,0]])
        np.testing.assert_allclose(apply_segment(second,[posed['b'],posed['c']]),[[10,0,0],[16,0,0]])
        self.assertAlmostEqual(second['posed_length'],6.)
