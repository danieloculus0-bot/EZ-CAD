import unittest
import cv2
import numpy as np
from ezcad.canonical_photo_fusion import reconstruct, execute


class CanonicalPhotoFusion(unittest.TestCase):
    def fixture(self):
        rng = np.random.default_rng(42)
        anchors = {str(i):p.tolist() for i,p in enumerate(rng.uniform([-35,-40,-18],[35,40,18],(12,3)))}
        truth = {'ear':np.array([42.,3.,-9.]),'nose':np.array([2.,9.,26.]),'lip':np.array([-4.,-20.,15.])}
        views=[]
        for i in range(20):
            yaw = -.55+1.1*i/19
            R = cv2.Rodrigues(np.array([.08*np.sin(i),yaw,.04*np.cos(i)]))[0]
            t = np.array([8*np.sin(i),7*np.cos(i),230.+i])
            f = 650.+15*i
            K = np.array([[f,0,400.],[0,f*1.02,300.],[0,0,1.]])
            obs={}
            for k,p in {**anchors,**truth}.items():
                p=np.array(p,dtype=float)
                if k=='lip' and i%2:
                    p += [3,9,4]
                q=K@(R@p+t)
                obs[k]=(q[:2]/q[2]).tolist()
            if i==5:
                obs['0'][0]+=35
                obs['nose'][1]+=40
            if i==19:
                obs={k:v for k,v in obs.items() if k in ('0','1','ear')}
            obs['expression_only']=[300.,300.]
            if i%2==0:
                del obs['expression_only']
            views.append({'intrinsics':K.tolist(),'observations':obs})
        return anchors,truth,views

    def test_twenty_independent_poses(self):
        a,truth,views=self.fixture()
        result=reconstruct(a,views,list(range(0,20,2)),['ear','nose'],1.)
        self.assertEqual(sum(v['accepted'] for v in result['views']),19)
        self.assertNotIn('0',result['views'][5]['anchor_inliers'])
        self.assertNotIn(5,result['landmarks']['nose']['inlier_views'])
        self.assertEqual(len(result['landmarks']['ear']['inlier_views']),19)
        self.assertEqual(result['landmarks']['lip']['inlier_views'],list(range(0,20,2)))
        self.assertIn('expression_only',result['rejected'])
        for k,p in truth.items():
            np.testing.assert_allclose(result['landmarks'][k]['xyz'],p,atol=.01)
        self.assertFalse(result['physical_accuracy_verified'])

    def test_no_parallax(self):
        a,_,views=self.fixture()
        result=reconstruct(a,[views[0]]*3,[0,1,2],['nose'],1.)
        self.assertFalse(result['landmarks'])
        self.assertIn('nose',result['rejected'])

    def test_no_neutral_evidence(self):
        a,_,views=self.fixture()
        result=reconstruct(a,views,[],['ear','nose'],1.)
        self.assertIn('lip',result['rejected'])
        self.assertIn('ear',result['landmarks'])
        with self.assertRaises(ValueError):
            execute({})
        with self.assertRaises(ValueError):
            reconstruct(a,views,[True])
