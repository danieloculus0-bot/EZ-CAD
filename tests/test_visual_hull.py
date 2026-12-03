import unittest
import numpy as np
from ezcad.visual_hull import reconstruct

class VisualHull(unittest.TestCase):
    def fixture(self):
        dims=np.array([20.,12.,8.]); rows,cols=np.mgrid[:128,:128]; masks=[];cameras=[]
        for i,j in ((0,1),(0,2),(1,2)):
            p=np.zeros((2,4));p[0,i]=4;p[1,j]=4;p[:,3]=63.5
            masks.append((abs(cols-63.5)<2*dims[i])&(abs(rows-63.5)<2*dims[j]))
            cameras.append(p)
        return masks,cameras,[[-12,-9,-7],[12,9,7]]
    def test_box(self):
        masks,cameras,bounds=self.fixture();m,r=reconstruct(masks,cameras,bounds,64)
        self.assertTrue(m.is_volume);self.assertLess(max(abs(m.extents-[20,12,8])),.35)
        self.assertLess(abs(m.volume-1920)/1920,.03)
        self.assertFalse(r['actual_neural_inference'])
    def test_inconsistent(self):
        masks,cameras,bounds=self.fixture()
        with self.assertRaises(ValueError):reconstruct(masks,[cameras[0]]*3,bounds,64)
        masks[0]=np.roll(masks[0],40,axis=0)
        with self.assertRaises(ValueError):reconstruct(masks,cameras,bounds,64)
    def test_clipped_bounds(self):
        masks,cameras,bounds=self.fixture()
        with self.assertRaisesRegex(ValueError,'touches bounds'):reconstruct(masks,cameras,[[-9,-9,-7],[12,9,7]],64)
    def test_api_native_roundtrip(self):
        import base64,io,hashlib
        from PIL import Image
        from ezcad.visual_hull import execute
        masks,cameras,bounds=self.fixture();encoded=[]
        for mask in masks:
            b=io.BytesIO();Image.fromarray(mask.astype(np.uint8)*255).save(b,format='PNG')
            encoded.append(base64.b64encode(b.getvalue()).decode())
        result=execute({'allow_estimate':True,'masks':encoded,'cameras':[p.tolist() for p in cameras],'bounds_mm':bounds,'resolution':64})
        self.assertEqual(result['source_hashes'],[hashlib.sha256(base64.b64decode(x)).hexdigest() for x in encoded])
        self.assertTrue(result['quality']['watertight'])
        self.assertAlmostEqual(result['calibrated_longest_extent_mm'],19.94907904,places=4)
        self.assertIsNotNone(result['quality']['volume_mm3'])
