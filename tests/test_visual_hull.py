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

    def test_perspective_cube(self):
        import cv2
        from itertools import product
        vertices=np.asarray(list(product((-10.,10.),(-6.,6.),(-4.,4.))))
        cameras=[];masks=[]
        # Six original views followed by opposing and near-tangent views.
        # Near-tangent camera placements use known synthetic fixture dimensions;
        # this is a controlled capture comparison, not automatic pose recovery.
        for pos in ([0,0,60],[0,60,0],[60,0,0],[40,35,50],[-40,-35,-50],[35,-45,40],
                    [0,0,-60],[0,-60,0],[-60,0,0],[10,0,60],[0,6,60],[60,0,4]):
            eye=np.asarray(pos,dtype=float)
            forward=-eye/np.linalg.norm(eye)
            up=np.array([0.,0.,1.]) if abs(forward[2])<.95 else np.array([0.,1.,0.])
            right=np.cross(forward,up);right/=np.linalg.norm(right)
            down=np.cross(forward,right)
            R=np.stack([right,down,forward]);K=np.array([[250.,0,127.5],[0,250.,127.5],[0,0,1.]])
            P=K@np.column_stack((R,-R@eye))
            q=vertices@P[:,:3].T+P[:,3];uv=q[:,:2]/q[:,2,None]
            mask=np.zeros((256,256),np.uint8)
            hull=cv2.convexHull(np.round(uv*256).astype(np.int32))
            cv2.fillConvexPoly(mask,hull,1,shift=8)
            masks.append(mask);cameras.append(P)
        bounds=[[-13,-9,-7],[13,9,7]]
        sparse,_=reconstruct(masks[:6],cameras[:6],bounds,64)
        mesh,receipt=reconstruct(masks,cameras,bounds,64)
        self.assertTrue(sparse.is_volume and mesh.is_volume)
        self.assertEqual(receipt['camera_types'],['perspective']*12)
        self.assertGreater(max(abs(sparse.extents-[20,12,8])),1.25)
        self.assertLess(max(abs(mesh.extents-[20,12,8])),max(abs(sparse.extents-[20,12,8]))*.5)
        self.assertLess(abs(mesh.volume-1920),abs(sparse.volume-1920)*.5)
        self.assertLess(max(abs(mesh.extents-[20,12,8])),1.25)
        self.assertLess(abs(mesh.volume-1920)/1920,.15)
        bad=cameras.copy();bad[0]=-bad[0]
        with self.assertRaisesRegex(ValueError,'in front'):reconstruct(masks,bad,bounds,64)
        bad=cameras.copy();bad[0]=bad[0].copy();bad[0][0]*=2
        with self.assertRaisesRegex(ValueError,'square pixels'):reconstruct(masks,bad,bounds,64)
