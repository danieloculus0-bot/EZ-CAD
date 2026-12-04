import unittest
import numpy as np
import cv2
from ezcad.region_pose_observability import qualify
from ezcad.region_pose_normalize import fuse_regions
from test_region_pose_normalize import RegionPoseNormalization


class PoseObservability(unittest.TestCase):
    def rows(self,angles,focal=800.,depth=35.):
        p=np.array([.4,-.7,1.2])
        K=np.array([[focal,0,249.5],[0,focal,249.5],[0,0,1.]])
        rows=[]
        for i,rv in enumerate(angles):
            R=cv2.Rodrigues(np.asarray(rv,float))[0]
            P=K@np.column_stack((R,[0,0,depth]))
            q=P@np.r_[p,1.]
            rows.append((i,P,q[:2]/q[2]))
        return p,rows

    def test_well_observed_detail_passes(self):
        p,rows=self.rows([[0,0,0],[0,.7,0],[.6,0,0]])
        r=qualify(p,rows,8.,2.)
        self.assertTrue(r['accepted'],r)
        self.assertLess(r['leave_one_out_max_relative'],1e-9)
        self.assertLess(r['linearized_sensitivity_relative'],.05)

    def test_perfect_reprojection_does_not_prove_depth(self):
        p,rows=self.rows([[0,0,0],[0,.7,0],[.6,0,0]],focal=80.,depth=350.)
        r=qualify(p,rows,8.,2.)
        self.assertFalse(r['accepted'])
        self.assertEqual(r['reason'],'local_depth_uncertainty')

    def test_duplicate_camera_pair_and_conflicting_ray(self):
        p,rows=self.rows([[0,0,0],[0,0,0],[.6,0,0]])
        self.assertFalse(qualify(p,rows,8.,.5)['accepted'])
        p,rows=self.rows([[0,0,0],[0,.7,0],[.6,0,0]])
        i,P,uv=rows[2];rows[2]=(i,P,uv+[10.,0.])
        self.assertFalse(qualify(p,rows,8.,2.)['accepted'])

    def test_fusion_integration_records_local_qualification(self):
        anchors,novel,point,P,o,m=RegionPoseNormalization().fixture()
        initial={'landmarks':{k:v.tolist() for k,v in anchors.items()},'evidence':{},'chains':{}}
        result=fuse_regions(initial,o,[{}]*3,{0:P[0]},[m]*3,[0],[1,2],{},[800.]*3,20.,2.)
        self.assertIn(novel,result['landmarks'])
        self.assertTrue(result['evidence'][novel]['local_observability']['accepted'])
        self.assertEqual(result['pose_normalization']['rejected_labels'],{})
