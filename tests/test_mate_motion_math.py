import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from ezcad.mate_motion_math import infer,advance
from ezcad.mate_solver import fit_pose,residual,transform

def face(kind,point,axis):
    return {'kind':kind,'point':np.array(point,dtype=float),'axis':np.array(axis,dtype=float)}

class MateMotionMath(unittest.TestCase):
    def test_coaxial_and_seated_shaft(self):
        # Shaft's local axis is offset from its origin; rotation must orbit
        # about the actual world cylinder line, not the component origin.
        c=face('cylinder',[3,0,0],[0,0,1])
        fixed=face('cylinder',[13,5,0],[0,0,1])
        plane=face('plane',[0,0,0],[0,0,-1])
        top=face('plane',[0,0,7],[0,0,1])
        pairs=[(c,fixed,{'kind':'coaxial'})]
        for seated in (False,True):
            if seated:pairs.append((plane,top,{'kind':'coincident'}))
            R,t,d=fit_pose(pairs,Rotation.identity(),[10,5,7],10)
            s=infer(pairs,R,t,10,d['local_nullspace_scaled'])
            self.assertEqual(s['joint_kind'],'revolute' if seated else 'cylindrical')
            self.assertEqual(s['remaining_dof'],1 if seated else 2)
            rr,tt=advance(R,t,'rotate',s['axis'],s['pivot_mm'],37)
            for a,b,m in pairs:self.assertLess(max(abs(residual(transform(a,rr,tt),b,m,10))),1e-5)
            if not seated:
                rr,tt=advance(R,t,'slide',s['axis'],s['pivot_mm'],5)
                self.assertLess(max(abs(residual(transform(c,rr,tt),fixed,pairs[0][2],10))),1e-5)

    def test_slider_and_unclassified(self):
        x=face('plane',[0,0,0],[1,0,0]);y=face('plane',[0,0,0],[0,1,0])
        pairs=[(x,x,{'kind':'flush'}),(y,y,{'kind':'flush'})]
        R,t,d=fit_pose(pairs,Rotation.identity(),[0,0,0],10)
        s=infer(pairs,R,t,10,d['local_nullspace_scaled'])
        self.assertEqual(s['joint_kind'],'slider')
        self.assertAlmostEqual(abs(s['axis'][2]),1)
        R,t,d=fit_pose(pairs[:1],Rotation.identity(),[0,0,0],10)
        self.assertEqual(infer(pairs[:1],R,t,10,d['local_nullspace_scaled'])['joint_kind'],'unclassified')
