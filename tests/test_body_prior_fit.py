import unittest
from unittest.mock import patch
import numpy as np
import trimesh
from ezcad.body_prior_fit import fit,_warp,silhouette_scores
from ezcad.body_region_coverage import raster


class BodyPriorFit(unittest.TestCase):
    def fixture(self):
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
        rng=np.random.default_rng(129)
        xyz=rng.uniform(-5,5,(20,3))
        # Deliberately nonuniform proportions; independently evaluated points.
        dest=xyz.copy();dest[:,0]*=1.22;dest[:,1]*=.90
        src={str(i):v.tolist() for i,v in enumerate(xyz)}
        dst={str(i):v.tolist() for i,v in enumerate(dest)}
        holdout=['2','7','12','17']
        cameras=[]
        K=np.array([[300.,0,96],[0,300.,96],[0,0,1.]])
        for C in ([0,0,-75],[75,0,0],[0,75,0]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C);up=np.array([0,1.,0]) if abs(z[1])<.9 else np.array([1.,0,0])
            x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);cameras.append(K@np.column_stack((R,-R@C)))
        truth=mesh.copy();truth.vertices=mesh.vertices*np.array([1.22,.90,1.])
        masks=[raster(truth,P,(192,192)) for P in cameras]
        return mesh,src,dst,holdout,masks,cameras

    def test_holdout_and_silhouette_fit(self):
        args=self.fixture();mesh=args[0];original=mesh.vertices.copy()
        # Real geometric fitting and held-out landmarks. Controlled raster score
        # fixture isolates the acceptance path from the renderer here.
        a=[{'iou':.80,'missing_fraction':.1,'excess_fraction':.1}]*3
        b=[{'iou':.90,'missing_fraction':.05,'excess_fraction':.05}]*3
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[a,b]):
            candidate,r=fit(*args)
        self.assertTrue(r['accepted'],r)
        self.assertLess(r['holdout_rms_after'],r['holdout_rms_before'])
        self.assertTrue(candidate.is_volume)
        np.testing.assert_array_equal(mesh.vertices,original)
        self.assertFalse(r['observed_reconstruction_replaced'])

    def test_actual_projection_and_conflicting_reference(self):
        mesh,src,dst,holdout,masks,P=self.fixture()
        scores=silhouette_scores(mesh,masks,P)
        self.assertTrue(all(0<v['iou']<=1 for v in scores))
        a=[{'iou':.90,'missing_fraction':.05,'excess_fraction':.05}]*3
        b=[{'iou':.50,'missing_fraction':.4,'excess_fraction':.3}]*3
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[a,b]):
            candidate,r=fit(mesh,src,dst,holdout,masks,P)
        self.assertIsNone(candidate);self.assertEqual(r['reason'],'silhouette_evidence_conflict')
        with self.assertRaisesRegex(ValueError,'variation'):
            fit(mesh,src,dst,holdout,masks,P,['left_arm'],[])

    def test_no_candidate_without_authorized_reference(self):
        from ezcad.multiview import execute
        with self.assertRaisesRegex(ValueError,'authorization'):
            execute({'operation':'human_fit_reference','allow_estimate':True})
