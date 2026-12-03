import unittest
import numpy as np
import trimesh
from ezcad.multi_dense import fuse_multi

class Multi(unittest.TestCase):
    def fixture(self):
        m=trimesh.creation.box(extents=[40,40,20]);m.apply_translation([0,0,312]);m=m.subdivide().subdivide().subdivide()
        pairs=[]
        for x in (-20.,20.):
            W=np.eye(4);W[0,3]=x
            y,u=np.mgrid[-100:101:2,-100:101:2];z=np.full(u.size,300.)
            p=trimesh.Trimesh(vertices=np.column_stack((u.ravel()*z/480,y.ravel()*z/480,z)),faces=[],process=False)
            pairs.append({'camera_to_world':W.tolist(),'patch':p,'focal_px':480,'cx':0,'cy':0})
        return m,pairs
    def test_consensus(self):
        m,pairs=self.fixture();a,r=fuse_multi(m,pairs,3,.5);b,_=fuse_multi(m,pairs[::-1],3,.5)
        np.testing.assert_allclose(a.vertices,b.vertices,atol=1e-12)
        self.assertTrue(a.is_volume);self.assertGreater(r['moved_vertices'],10);self.assertLess(r['mean_normal_offset_error_after_mm'],.05)
        interior=(m.vertices[:,2]==302)&(np.max(abs(m.vertices[:,:2]),axis=1)<15)
        self.assertLess(np.max(abs(a.vertices[interior,2]-300)),1e-8)
        np.testing.assert_array_equal(a.vertices[m.vertices[:,2]>302],m.vertices[m.vertices[:,2]>302]);print(r)
    def test_conflict(self):
        m,pairs=self.fixture();pairs[1]['patch'].vertices*=304/300
        with self.assertRaisesRegex(ValueError,'consistent'):fuse_multi(m,pairs,3,.5)
    def test_duplicate(self):
        m,pairs=self.fixture()
        with self.assertRaisesRegex(ValueError,'Duplicate'):fuse_multi(m,[pairs[0],pairs[0]],3)
    def test_two_stereo_pair_api(self):
        import base64,io,cv2
        from PIL import Image
        from ezcad.multiview import execute
        prior=trimesh.creation.box(extents=[40,40,20]).subdivide().subdivide().subdivide()
        req={'operation':'human_multi_dense_refine','allow_estimate':True,'neutral_pair_confirmed':True,'prior_alignment_confirmed':True,'max_shift_mm':3.,'agreement_mm':.5,'pairs':[],
             'prior':{'source':base64.b64encode(prior.export(file_type='stl')).decode(),'format':'stl','size_mm':40.,'tx':0.,'ty':0.,'tz':302.,'rx':0.,'ry':0.,'rz':0.}}
        for i,x in enumerate((-20.,20.)):
            rng=np.random.default_rng(73+i);left=cv2.GaussianBlur(rng.integers(0,256,(240,400),dtype=np.uint8),(3,3),.65)
            right=np.zeros_like(left);right[:,:-16]=left[:,16:]
            mask=np.zeros_like(left);mask[10:-10,80:-80]=255
            W=np.eye(4);W[0,3]=x
            pair={'focal_px':480.,'baseline_mm':10.,'cx':200.,'cy':120.,'camera_to_world':W.tolist()}
            for key,p in zip(('left','right','mask_left','mask_right'),(left,right,mask,mask)):
                b=io.BytesIO();Image.fromarray(p).save(b,format='PNG');pair[key]=base64.b64encode(b.getvalue()).decode()
            req['pairs'].append(pair)
        result=execute(req)
        self.assertTrue(result['quality']['watertight'] and result['native_import'])
        self.assertGreater(result['reconstruction']['multi_view_vertices'],10)
        self.assertGreater(result['reconstruction']['moved_vertices'],10)
        self.assertLess(result['reconstruction']['mean_normal_offset_error_after_mm'],result['reconstruction']['mean_normal_offset_error_before_mm'])
        self.assertEqual(len(result['reconstruction']['stereo_pairs']),2)
        req['adaptive_detail']={'passes':2,'face_budget':4000,'residual_mm':.12}
        combined=execute(req)
        self.assertTrue(combined['quality']['watertight'] and combined['native_import'])
        self.assertLessEqual(combined['quality']['triangles'],4000)
        self.assertEqual(combined['reconstruction']['adaptive_detail']['method'],'multi_angle_midpoint_consensus')
        self.assertGreater(combined['reconstruction']['multi_view_vertices'],10)
        req['iterations']=2
        iterative=execute(req)
        self.assertTrue(iterative['quality']['watertight'])
        verification=iterative['reconstruction']
        self.assertEqual(verification['method'],'iterative_fixed_ray_multi_angle_refinement')
        self.assertGreater(verification['accepted_iterations'],0)
        self.assertEqual(verification['final_validation']['missing'],0)
        self.assertLess(verification['final_validation']['mean_mm'],verification['initial_validation']['mean_mm'])
        del req['iterations']
        req['min_views']=1
        with self.assertRaisesRegex(ValueError,'at least two'):execute(req)
