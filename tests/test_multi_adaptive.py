import unittest
import numpy as np
import trimesh
from ezcad.multi_adaptive import refine
from ezcad.multi_dense import fuse_multi


def heldout_error(mesh):
    v=mesh.vertices;uv=v[:,:2]*480/v[:,2,None];tri=uv[mesh.faces];a,b,c=np.moveaxis(tri,1,0);ab=b-a;ac=c-a
    det=ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0];ok=abs(det)>1e-10;a,ab,ac,det=a[ok],ab[ok],ac[ok],det[ok];z=v[mesh.faces[ok],2];errors=[]
    for y in range(-25,26,2):
        for x in range(-25,26,2):
            q=np.array([x,y])-a;s=(q[:,0]*ac[:,1]-q[:,1]*ac[:,0])/det;t=(ab[:,0]*q[:,1]-ab[:,1]*q[:,0])/det
            hit=(s>=-1e-8)&(t>=-1e-8)&(s+t<=1+1e-8)
            front=np.min(1/((1-s[hit]-t[hit])/z[hit,0]+s[hit]/z[hit,1]+t[hit]/z[hit,2]))
            errors.append(abs(front-(302-2*np.exp(-(x*x+y*y)/400))))
    return float(np.mean(errors))


class Combined(unittest.TestCase):
    def fixture(self):
        m=trimesh.creation.box(extents=[40,40,20]);m.apply_translation([0,0,312]);m=m.subdivide().subdivide()
        pairs=[]
        # Same analytic surface viewed from separate camera centers. Iterate to solve local-ray depth.
        for x in (-20.,20.):
            W=np.eye(4);W[0,3]=x;y,u=np.mgrid[-90:91:2,-90:91:2];z=np.full(u.shape,302.)
            for _ in range(8):
                global_u=u+480*x/z;z=302-2*np.exp(-(global_u**2+y*y)/400)
            p=trimesh.Trimesh(vertices=np.column_stack((u.ravel()*z.ravel()/480,y.ravel()*z.ravel()/480,z.ravel())),faces=[],process=False)
            pairs.append({'camera_to_world':W.tolist(),'patch':p,'focal_px':480,'cx':0,'cy':0})
        return m,pairs
    def test_combined(self):
        m,p=self.fixture();coarse,_=fuse_multi(m,p,3,.5);fine,r=refine(m,p,3,.5,passes=3,residual_mm=.12)
        a,b=heldout_error(coarse),heldout_error(fine);print('heldout errors',a,b,'triangles',len(m.faces),len(fine.faces),r)
        self.assertGreater(len(fine.faces),len(m.faces));self.assertLess(b,a*.85);self.assertTrue(fine.is_volume)
        self.assertEqual(fine.euler_number,m.euler_number)
        np.testing.assert_array_equal(fine.vertices[:len(m.vertices)][m.vertices[:,2]>302],m.vertices[m.vertices[:,2]>302])
        rev,_=refine(m,p[::-1],3,.5,passes=3,residual_mm=.12);np.testing.assert_allclose(rev.vertices,fine.vertices,atol=1e-10)
    def test_budget_conflict(self):
        m,p=self.fixture();a,_=refine(m,p,3,.5,passes=3,residual_mm=.12,face_budget=len(m.faces)+10);self.assertLessEqual(len(a.faces),len(m.faces)+10)
        p[1]['patch'].vertices*=306/302
        with self.assertRaises(ValueError):refine(m,p,3,.5,residual_mm=.12)
