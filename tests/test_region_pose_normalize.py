import unittest
import numpy as np
import cv2
from ezcad.region_pose_normalize import GROUPS,region_camera,fuse_regions


class RegionPoseNormalization(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(874)
        keys=list(GROUPS['left_hand'])
        anchors={k:p for k,p in zip(keys[:12],rng.uniform(-3,3,(12,3)))}
        novel=keys[12];point=np.array([.4,-.7,1.2])
        K=np.array([[800.,0,249.5],[0,800.,249.5],[0,0,1.]])
        cameras=[]
        for rv in ([0.,0.,0.],[0.,.7,0.],[.6,0.,0.]):
            R=cv2.Rodrigues(np.array(rv))[0]
            cameras.append(K@np.column_stack((R,[0,0,35])))
        def obs(P,pts):
            out={}
            for k,p in pts.items():
                q=P@np.r_[p,1.]
                out[k]=(q[:2]/q[2]).tolist()
            return out
        observations=[obs(P,{**anchors,novel:point}) for P in cameras]
        return anchors,novel,point,cameras,observations,np.ones((500,500),bool)

    def test_region_camera_recovers_rotation_and_rejects_bad_holdout(self):
        anchors,novel,point,P,o,m=self.fixture()
        estimated,used,r=region_camera('left_hand',anchors,{},o[1],m,800.,2.)
        np.testing.assert_allclose(estimated,P[1],atol=1e-5)
        self.assertLess(r['holdout_max_px'],1e-6)
        self.assertNotIn(novel,used)
        self.assertFalse(r['global_camera_modified'])
        o[1][r['holdout_labels'][0]][0]+=20
        with self.assertRaises(ValueError):region_camera('left_hand',anchors,{},o[1],m,800.,2.)

    def test_cross_pose_contributes_new_point_without_changing_baseline(self):
        anchors,novel,point,P,o,m=self.fixture()
        initial={'landmarks':{k:v.tolist() for k,v in anchors.items()},'evidence':{},'chains':{}}
        result=fuse_regions(initial,o,[{}]*3,{0:P[0]},[m]*3,[0],[1,2],{},
                            [800.]*3,20.,2.)
        self.assertIn(novel,result['pose_normalization']['added_labels'])
        np.testing.assert_allclose(result['landmarks'][novel],point,atol=1e-6)
        for k,v in initial['landmarks'].items():self.assertEqual(result['landmarks'][k],v)
        self.assertNotIn(novel,initial['landmarks'])
        self.assertFalse(result['pose_normalization']['alternate_pose_used_for_global_hull'])
        self.assertFalse(result['pose_normalization']['full_articulation_supported'])

    def test_insufficient_region_evidence_rejected(self):
        anchors,novel,point,P,o,m=self.fixture()
        with self.assertRaisesRegex(ValueError,'Insufficient'):
            region_camera('right_hand',anchors,{},o[0],m,800.,2.)
