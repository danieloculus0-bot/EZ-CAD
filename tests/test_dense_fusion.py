import unittest
import numpy as np
import trimesh
from ezcad.dense_fusion import fuse

class Fusion(unittest.TestCase):
    def test_visible_plane_and_hidden_back(self):
        prior=trimesh.creation.box(extents=[40,40,20]);prior.apply_translation([0,0,312])
        for _ in range(3):prior=prior.subdivide()
        v=prior.vertices.copy();f=prior.faces.copy()
        y,x=np.mgrid[-40:41:2,-40:41:2];z=np.full(x.size,300.)
        p=np.column_stack((x.ravel()*z/480,y.ravel()*z/480,z))
        patch=trimesh.Trimesh(vertices=p,faces=[],process=False)
        result,r=fuse(prior,patch,480.,0.,0.,3.)
        self.assertGreater(r['moved_vertices'],10);self.assertLess(r['mean_depth_error_after_mm'],r['mean_depth_error_before_mm'])
        self.assertTrue(result.is_volume);np.testing.assert_array_equal(result.faces,f)
        np.testing.assert_array_equal(prior.vertices,v);np.testing.assert_array_equal(result.vertices[v[:,2]>302],v[v[:,2]>302])
        print(r)
        with self.assertRaises(ValueError):fuse(prior,patch,480.,0.,0.,.1)
    def test_occluded_front_facing_shell(self):
        a=trimesh.creation.box(extents=[40,40,10]);a.apply_translation([0,0,307])
        b=trimesh.creation.box(extents=[20,20,5]);b.apply_translation([0,0,317.5])
        prior=trimesh.util.concatenate([a.subdivide().subdivide(),b.subdivide().subdivide()]);v=prior.vertices.copy()
        y,x=np.mgrid[-40:41:2,-40:41:2];z=np.full(x.size,310.)
        patch=trimesh.Trimesh(vertices=np.column_stack((x.ravel()*z/480,y.ravel()*z/480,z)),faces=[],process=False)
        result,r=fuse(prior,patch,480.,0.,0.,9.)
        np.testing.assert_array_equal(result.vertices[v[:,2]>=315],v[v[:,2]>=315]);self.assertGreater(r['visible_supported_vertices'],0)

    def test_real_stereo_api(self):
        import io,base64,hashlib,cv2
        from PIL import Image
        from ezcad.multiview import execute
        rng=np.random.default_rng(73);h,w=240,400
        left=cv2.GaussianBlur(rng.integers(0,256,(h,w),dtype=np.uint8),(3,3),.65)
        right=np.zeros_like(left);right[:,:-16]=left[:,16:]
        mask=np.zeros_like(left);mask[10:-10,80:-80]=255
        prior=trimesh.creation.box(extents=[40,40,20]).subdivide().subdivide().subdivide()
        raw=prior.export(file_type='stl')
        req={'operation':'human_dense_refine','allow_estimate':True,'neutral_pair_confirmed':True,'prior_alignment_confirmed':True,
             'focal_px':480.,'baseline_mm':10.,'cx':200.,'cy':120.,'camera_to_world':np.eye(4).tolist(),'max_shift_mm':3.,
             'prior':{'source':base64.b64encode(raw).decode(),'format':'stl','size_mm':40.,'tx':0.,'ty':0.,'tz':302.,'rx':0.,'ry':0.,'rz':0.}}
        for key,p in zip(('left','right','mask_left','mask_right'),(left,right,mask,mask)):
            b=io.BytesIO();Image.fromarray(p).save(b,format='PNG');req[key]=base64.b64encode(b.getvalue()).decode()
        result=execute(req)
        self.assertTrue(result['native_import']);self.assertEqual(result['kind'],'human_dense_refine')
        self.assertTrue(result['quality']['watertight']);self.assertGreater(result['reconstruction']['moved_vertices'],0)
        self.assertEqual(hashlib.sha256(base64.b64decode(result['glb'])).hexdigest(),result['artifact_sha256'])
        req['prior_alignment_confirmed']=False
        with self.assertRaises(ValueError):execute(req)

if __name__=='__main__':unittest.main()
