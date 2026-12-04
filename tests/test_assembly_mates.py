import unittest
import math
from copy import deepcopy
from ezcad.assembly_mates import faces,suggest,solve
from ezcad.kernel import rebuild
from ezcad.motion import Assembly

def box():
    return {'version':1,'features':[{'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':10,'h':10},{'id':'e','type':'extrude','sketch':'s','distance':10}]}
def model():
    return {'version':1,'features':[{'id':'fixed','type':'component','document':box()},{'id':'moving','type':'component','document':box(),'tx':30,'tz':20}]}
def face(m,ident,axis):
    return next(r['reference'] for r in faces(m,ident)['faces'] if all(abs(x-y)<1e-7 for x,y in zip(r['geometry']['axis'],axis)))
def mate(m,kind,a,b,**opts):
    return {'kind':kind,'moving_ref':face(m,'moving',a),'fixed_id':'fixed','fixed_ref':face(m,'fixed',b),**opts}

class AssemblyMateTests(unittest.TestCase):
    def test_plane_coincident_and_free_dof(self):
        m=model();old=deepcopy(m)
        s=mate(m,'coincident',[0,0,-1],[0,0,1])
        r=solve(m,'moving',[s])
        self.assertTrue(r['passed']);self.assertEqual(r['remaining_dof'],3)
        self.assertIsNone(r['model'])
        self.assertIn('flush',suggest(m,'moving',s['moving_ref'],'fixed',s['fixed_ref'])['suggestions'])
        r=solve(m,'moving',[s],accept_underconstrained=True)
        self.assertTrue(r['collision_verified']);self.assertEqual(m,old)
        shape=Assembly(r['model'],rebuild).pose()['moving']
        self.assertAlmostEqual(shape.BoundingBox().zmin,10,places=5)

    def test_three_planes_fully_constrain(self):
        m=model()
        specs=[mate(m,'coincident',[0,0,-1],[0,0,1]),
               mate(m,'flush',[1,0,0],[1,0,0]),mate(m,'flush',[0,1,0],[0,1,0])]
        r=solve(m,'moving',specs)
        self.assertTrue(r['passed']);self.assertEqual(r['remaining_dof'],0)
        self.assertTrue(r['collision_verified'])
        self.assertAlmostEqual(Assembly(r['model'],rebuild).pose()['moving'].Center().z,15,places=5)

    def test_conflicting_offset(self):
        m=model();s=mate(m,'offset',[0,0,1],[0,0,1],offset_mm=20)
        r=solve(m,'moving',[s,{**s,'offset_mm':30}],accept_underconstrained=True)
        self.assertFalse(r['passed']);self.assertIsNone(r['model'])


    def test_directional_cylindrical_and_tangent_constraints(self):
        from ezcad.mate_solver import fit_pose
        import cadquery as cq
        import numpy as np
        from scipy.spatial.transform import Rotation
        from ezcad.assembly_mates import _geometry
        block=cq.Workplane('XY').box(10,10,10,centered=(True,True,False)).val()
        plane=next(_geometry(f) for f in block.Faces() if f.geomType()=='PLANE' and f.normalAt().z>.99)
        solid=cq.Solid.makeCylinder(2,10)
        cyl=next(_geometry(f) for f in solid.Faces() if f.geomType()=='CYLINDER')
        for a,b,s,dof in (
            (plane,plane,{'kind':'parallel'},4),
            (plane,plane,{'kind':'perpendicular'},5),
            (plane,plane,{'kind':'angle','angle_deg':45},5),
            (cyl,cyl,{'kind':'coaxial'},2),
            (cyl,cyl,{'kind':'concentric'},2),
            (cyl,plane,{'kind':'tangent'},4),
            (cyl,cyl,{'kind':'tangent'},3),
        ):
            with self.subTest(kind=s['kind'],moving=a['kind'],fixed=b['kind']):
                _,_,r=fit_pose([(a,b,s)],Rotation.identity(),np.array([30.,0.,20.]),10)
                self.assertTrue(r['passed'])
                self.assertEqual(r['remaining_dof'],dof)
                self.assertLess(r['max_residual_mm_equivalent'],1e-5)
