import unittest
import numpy as np
import trimesh
from skimage.measure import marching_cubes
from ezcad.large_refine import refine_large


def fixture(n,radius):
    a=np.linspace(-1,1,n,dtype=np.float32);field=25+10*(radius**2-(a[:,None,None]**2+a[None,:,None]**2+a[None,None,:]**2))
    v,f,*_=marching_cubes(field,25,spacing=(2/(n-1),)*3,gradient_direction='ascent',allow_degenerate=False)
    return v-1,f


def query(radius):
    return lambda p:25+10*(radius**2-(p*p).sum(axis=1))


class LargeRefine(unittest.TestCase):
    def test_batched_geometry(self):
        v,f=fixture(48,.65);old=v.copy();faces=f.copy()
        out,r=refine_large(v,f,query(.65),1,48,25,batch=127)
        a=trimesh.Trimesh(vertices=v,faces=f,process=False);b=trimesh.Trimesh(vertices=out,faces=f,process=False)
        self.assertTrue(a.is_volume and b.is_volume);self.assertEqual(a.euler_number,b.euler_number)
        np.testing.assert_array_equal(v,old);np.testing.assert_array_equal(f,faces)
        self.assertLess(r['mean_density_residual_after'],r['mean_density_residual_before']*.6)
        self.assertLessEqual(r['max_displacement_engine_units'],1/47+1e-9)
        self.assertLessEqual(r['max_query_batch'],127);self.assertLessEqual(r['max_triangle_batch'],127)
        target=4/3*np.pi*.65**3;self.assertLess(abs(b.volume-target),abs(a.volume-target))
        print(r)
    def test_batch_independence(self):
        v,f=fixture(32,.65)
        a,_=refine_large(v,f,query(.65),1,32,25,batch=31);b,_=refine_large(v,f,query(.65),1,32,25,batch=65536)
        np.testing.assert_array_equal(a,b)
    def test_reject_bad_inputs(self):
        v,f=fixture(32,.65)
        with self.assertRaises(ValueError):refine_large(v,f,lambda p:np.full(len(p),np.nan),1,32,25)
        with self.assertRaises(ValueError):refine_large(v,f,query(.65),1,32,25,batch=0)
        with self.assertRaises(ValueError):refine_large(v,f+len(v),query(.65),1,32,25)
    def test_above_native_limit(self):
        v,f=fixture(224,.84)
        self.assertGreater(len(f),250000)
        out,r=refine_large(v,f,query(.84),1,224,25)
        a=trimesh.Trimesh(vertices=v,faces=f,process=False);b=trimesh.Trimesh(vertices=out,faces=f,process=False)
        self.assertTrue(a.is_volume and b.is_volume);self.assertEqual(a.euler_number,b.euler_number)
        np.testing.assert_array_equal(a.faces,b.faces)
        self.assertLess(r['mean_density_residual_after'],r['mean_density_residual_before'])
        self.assertLessEqual(r['max_query_batch'],16384)

if __name__=='__main__':unittest.main()
