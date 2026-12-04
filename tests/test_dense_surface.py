import unittest
import numpy as np
import cv2
from ezcad.dense_surface import reconstruct

class DenseSurface(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(73);h,w=240,400
        left=cv2.GaussianBlur(rng.integers(0,256,(h,w),dtype=np.uint8),(3,3),.65)
        right=np.zeros_like(left)
        right[:120,:-16]=left[:120,16:]
        right[120:,:-24]=left[120:,24:]
        mask=np.zeros_like(left);mask[10:-10,80:-80]=1
        return left,right,mask,mask.copy()
    def test_two_depths(self):
        mesh,r=reconstruct(*self.fixture(),480.,10.,200.,120.,64,2)
        v=mesh.vertices;upper=v[v[:,1]<-5,2];lower=v[v[:,1]>5,2]
        self.assertGreater(len(upper),500);self.assertGreater(len(lower),500)
        self.assertAlmostEqual(float(np.median(upper)),300.,delta=1.)
        self.assertAlmostEqual(float(np.median(lower)),200.,delta=1.)
        self.assertLess(np.ptp(v[mesh.faces,2],axis=1).max(),10.)
        self.assertFalse(mesh.is_watertight)
        print(r, 'upper/lower median',np.median(upper),np.median(lower))
    def test_blank_and_bad_calibration(self):
        l,r,m,n=self.fixture()
        with self.assertRaises(ValueError):reconstruct(np.zeros_like(l),np.zeros_like(r),m,n,480.,10.,200.,120.)
        with self.assertRaises(ValueError):reconstruct(l,r,m,n,480.,0.,200.,120.)
    def test_api_patch(self):
        from PIL import Image
        from ezcad.dense_surface import execute
        import io,base64,hashlib
        req={'operation':'human_dense_patch','allow_estimate':True,'neutral_pair_confirmed':True,
             'focal_px':480.,'baseline_mm':10.,'cx':200.,'cy':120.,'camera_to_world':np.eye(4).tolist()}
        for key,p in zip(('left','right','mask_left','mask_right'),self.fixture()):
            b=io.BytesIO();Image.fromarray(p*255 if key.startswith('mask') else p).save(b,format='PNG')
            req[key]=base64.b64encode(b.getvalue()).decode()
        result=execute(req)
        self.assertTrue(result['surface_only'])
        self.assertFalse(result['native_import'])
        self.assertEqual(hashlib.sha256(base64.b64decode(result['glb'])).hexdigest(),result['artifact_sha256'])
        req['camera_to_world'][0][0]=2
        with self.assertRaisesRegex(ValueError,'handedness'):execute(req)
