import unittest
import numpy as np
import trimesh
from ezcad.adaptive_detail import adapt,subdivide_edges
from ezcad.dense_fusion import fuse


def fixture():
    m=trimesh.creation.box(extents=[40,40,20]);m.apply_translation([0,0,312]);m=m.subdivide().subdivide()
    y,x=np.mgrid[-40:41:2,-40:41:2];z=302-2*np.exp(-(x*x+y*y)/400)
    p=trimesh.Trimesh(vertices=np.column_stack((x.ravel()*z.ravel()/480,y.ravel()*z.ravel()/480,z.ravel())),faces=[],process=False)
    return m,p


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

class Adaptive(unittest.TestCase):
    def test_local_split(self):
        m,p=fixture();v=m.vertices.copy();a,r=adapt(m,p,480,0,0,3,passes=3,residual_mm=.15)
        self.assertGreater(len(a.faces),len(m.faces));self.assertTrue(a.is_volume);self.assertEqual(a.euler_number,m.euler_number);self.assertAlmostEqual(a.volume,m.volume)
        np.testing.assert_array_equal(a.vertices[:len(v)],v);np.testing.assert_array_equal(m.vertices,v)
        coarse,_=fuse(m,p,480,0,0,3);fine,receipt=fuse(a,p,480,0,0,3)
        e1,e2=heldout_error(coarse),heldout_error(fine)
        print('triangles',len(m.faces),len(a.faces),'heldout',e1,e2,'fusion',receipt)
        self.assertLess(e2,e1*.85);self.assertTrue(fine.is_volume)
        self.assertEqual(sum(np.all(a.vertices[a.faces,2]==322,axis=1)),sum(np.all(m.vertices[m.faces,2]==322,axis=1)))
    def test_budget(self):
        m,p=fixture();a,r=adapt(m,p,480,0,0,3,passes=3,face_budget=len(m.faces)+10,residual_mm=.15)
        self.assertEqual(len(a.faces),len(m.faces)+10);self.assertTrue(a.is_volume)
        with self.assertRaises(ValueError):adapt(m,p,480,0,0,3,face_budget=1)
    def test_flat(self):
        m,p=fixture();p.vertices[:,2]=302
        a,r=adapt(m,p,480,0,0,3,passes=3,residual_mm=.15)
        self.assertEqual(len(a.faces),len(m.faces))
    def test_stereo_adaptive_api(self):
        import base64,io,cv2
        from PIL import Image
        from ezcad.multiview import execute
        rng=np.random.default_rng(73);left=cv2.GaussianBlur(rng.integers(0,256,(240,400),dtype=np.uint8),(3,3),.65)
        right=np.zeros_like(left);right[:,:-16]=left[:,16:]
        mask=np.zeros_like(left);mask[10:-10,80:-80]=255
        prior=trimesh.creation.box(extents=[40,40,20]).subdivide().subdivide()
        req={'operation':'human_dense_refine','allow_estimate':True,'neutral_pair_confirmed':True,'prior_alignment_confirmed':True,'focal_px':480.,'baseline_mm':10.,'cx':200.,'cy':120.,'camera_to_world':np.eye(4).tolist(),'max_shift_mm':3.,
            'adaptive_detail':{'passes':2,'face_budget':4000,'residual_mm':.25},
            'prior':{'source':base64.b64encode(prior.export(file_type='stl')).decode(),'format':'stl','size_mm':40.,'tx':0.,'ty':0.,'tz':302.,'rx':0.,'ry':0.,'rz':0.}}
        for key,p in zip(('left','right','mask_left','mask_right'),(left,right,mask,mask)):
            b=io.BytesIO();Image.fromarray(p).save(b,format='PNG');req[key]=base64.b64encode(b.getvalue()).decode()
        result=execute(req);a=result['reconstruction']['adaptive_detail']
        self.assertGreater(a['refined_triangles'],a['original_triangles'])
        self.assertTrue(result['quality']['watertight']);self.assertLessEqual(result['quality']['triangles'],4000)
        self.assertGreater(result['reconstruction']['moved_vertices'],0)
