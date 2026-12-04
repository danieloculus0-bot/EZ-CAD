import unittest
import numpy as np
import trimesh
from ezcad.local_detail import refine_local

class LocalDetail(unittest.TestCase):
    def test_sphere(self):
        m=trimesh.creation.icosphere(subdivisions=2,radius=.65);v=m.vertices.copy()
        query=lambda p:25+10*(.65**2-(p*p).sum(axis=1))
        a,r=refine_local(m,query,25,.03,.007,face_budget=2000,batch=127)
        print(r)
        self.assertTrue(r['accepted'] and a.is_volume);self.assertEqual(a.euler_number,m.euler_number)
        self.assertEqual(len(a.faces),800);self.assertLess(r["selected_edges"],len(m.edges_unique));np.testing.assert_array_equal(a.vertices[:len(v)],v)
        def err(mesh):return np.average(abs(np.linalg.norm(mesh.triangles_center,axis=1)-.65),weights=mesh.area_faces)
        print('centroid error',err(m),err(a),'triangles',len(m.faces),len(a.faces))
        self.assertLess(err(a),err(m)*.8)
        self.assertLess(r['mean_midpoint_residual_after'],r['mean_midpoint_residual_before']*.1)
    def test_budget_and_invalid(self):
        m=trimesh.creation.icosphere(subdivisions=1);q=lambda p:1-(p*p).sum(1)
        a,r=refine_local(m,q,0,.1,.001,face_budget=len(m.faces)+10)
        self.assertLessEqual(len(a.faces),len(m.faces)+10);self.assertTrue(a.is_volume)
        with self.assertRaises(ValueError):refine_local(m,q,0,.1,.001,face_budget=1)
        with self.assertRaises(ValueError):refine_local(m,lambda p:np.full(len(p),np.nan),0,.1,.001)
    def test_no_crossing(self):
        m=trimesh.creation.icosphere(subdivisions=1);a,r=refine_local(m,lambda p:np.ones(len(p)),0,.1,.001)
        self.assertFalse(r['accepted']);np.testing.assert_array_equal(a.faces,m.faces)
    def test_marching_cubes(self):
        from skimage.measure import marching_cubes
        n=96;x=np.linspace(-1,1,n,dtype=np.float32)
        field=25+10*(.65**2-x[:,None,None]**2-x[None,:,None]**2-x[None,None,:]**2)
        v,f,*_=marching_cubes(field,25,spacing=(2/(n-1),)*3,gradient_direction='ascent',allow_degenerate=False)
        m=trimesh.Trimesh(vertices=v-1,faces=f,process=False)
        a,r=refine_local(m,lambda p:25+10*(.65**2-(p*p).sum(1)),25,1/(n-1),.001/(n-1),face_budget=100000)
        target=4/3*np.pi*.65**3
        self.assertTrue(r['accepted'] and a.is_volume);self.assertEqual(a.euler_number,m.euler_number)
        self.assertLessEqual(len(a.faces),100000);self.assertLess(abs(a.volume-target),abs(m.volume-target))
if __name__=='__main__':unittest.main()
