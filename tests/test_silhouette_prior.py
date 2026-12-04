import unittest
import numpy as np
import trimesh
from ezcad.silhouette_prior import refine_prior

class SilhouettePrior(unittest.TestCase):
    def fixture(self):
        rows,cols=np.mgrid[:128,:128];dims=[20.,12.,8.];masks=[];cameras=[]
        for i,j in ((0,1),(0,2),(1,2)):
            p=np.zeros((2,4));p[0,i]=4;p[1,j]=4;p[:,3]=63.5
            masks.append((abs(cols-63.5)<2*dims[i])&(abs(rows-63.5)<2*dims[j]));cameras.append(p)
        return masks,cameras
    def test_oversized_prior(self):
        masks,cameras=self.fixture();mesh=trimesh.creation.box(extents=[22,12,8]);before=mesh.vertices.copy()
        out,r=refine_prior(mesh,masks,cameras,2.)
        self.assertTrue(out.is_volume);self.assertTrue(np.array_equal(out.faces,mesh.faces))
        self.assertTrue(np.array_equal(mesh.vertices,before));self.assertLess(r['mean_outside_px_after'],r['mean_outside_px_before'])
        self.assertLess(abs(out.extents[0]-20),abs(mesh.extents[0]-20));self.assertLessEqual(r['max_displacement_mm'],2.+1e-9)
    def test_inside_unchanged(self):
        masks,cameras=self.fixture();mesh=trimesh.creation.box(extents=[18,10,6]);out,r=refine_prior(mesh,masks,cameras,2.)
        self.assertEqual(r['moved_vertices'],0);self.assertTrue(np.array_equal(out.vertices,mesh.vertices))
    def test_reject_bad_input(self):
        masks,cameras=self.fixture();mesh=trimesh.creation.box()
        with self.assertRaises(ValueError):refine_prior(mesh,masks,cameras,0.)
        with self.assertRaises(ValueError):refine_prior(mesh,masks,[np.zeros((2,4))]*3,1.)
        mesh.update_faces(np.arange(len(mesh.faces)-1))
        with self.assertRaises(ValueError):refine_prior(mesh,masks,cameras,1.)
    def test_native_api(self):
        import base64,io
        from PIL import Image
        from ezcad.visual_hull import execute
        masks,cameras=self.fixture();encoded=[]
        for mask in masks:
            b=io.BytesIO();Image.fromarray(mask.astype(np.uint8)*255).save(b,format='PNG')
            encoded.append(base64.b64encode(b.getvalue()).decode())
        mesh=trimesh.creation.box(extents=[22,12,8])
        source=base64.b64encode(mesh.export(file_type='stl')).decode()
        result=execute({'operation':'calibrated_prior','allow_estimate':True,'masks':encoded,
            'cameras':[p.tolist() for p in cameras],'max_shift_mm':2,
            'prior':{'source':source,'format':'stl','size_mm':22,'tx':0,'ty':0,'tz':-4,'rx':0,'ry':0,'rz':0}})
        self.assertEqual(result['kind'],'calibrated_prior')
        self.assertTrue(result['quality']['watertight'])
        self.assertLess(result['reconstruction']['mean_outside_px_after'],result['reconstruction']['mean_outside_px_before'])
        self.assertEqual(result['reconstruction']['prior_source_sha256'],__import__('hashlib').sha256(base64.b64decode(source)).hexdigest())
