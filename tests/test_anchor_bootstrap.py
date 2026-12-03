import unittest
import cv2
import numpy as np
from ezcad.anchor_bootstrap import bootstrap


class AnchorBootstrap(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(42)
        anchors={str(i):p for i,p in enumerate(rng.uniform([-35,-40,-18],[35,40,18],(24,3)))}
        truth={**anchors,'nose':np.array([2.,9.,26.]),'lip':np.array([-4.,-20.,15.])}
        views=[]
        for i in range(20):
            R=cv2.Rodrigues(np.array([.08*np.sin(i),-.55+1.1*i/19,.04*np.cos(i)]))[0]
            t=np.array([8*np.sin(i),7*np.cos(i),230.+i]);f=650+15*i
            K=np.array([[f,0,400],[0,f*1.02,300],[0,0,1.]])
            obs={}
            for k,p in truth.items():
                p=p.copy()
                if k=='lip' and i%2:p += [3,9,4]
                q=K@(R@p+t)
                obs[k]=(q[:2]/q[2]).tolist()
            if i==5:obs['0'][0]+=40
            views.append({'intrinsics':K.tolist(),'observations':obs})
        return anchors,truth,views

    def test_twenty_views_no_3d_anchors(self):
        a,truth,views=self.fixture()
        r=bootstrap(views,list(a),list(range(0,20,2)),['nose'],1.)
        self.assertGreaterEqual(sum(v['accepted'] for v in r['views']),18)
        self.assertFalse(r['scale_calibrated'])
        self.assertIn('nose',r['landmarks'])
        self.assertIn('lip',r['landmarks'])
        self.assertGreater(r['seed_median_parallax_deg'],5)
        # Compare shape by scale-independent distances, not absolute pose/scale.
        reconstructed={**r['fixed_anchors'],**{k:v['xyz'] for k,v in r['landmarks'].items()}}
        keys=sorted(reconstructed)
        x=np.array([reconstructed[k] for k in keys]);y=np.array([truth[k] for k in keys])
        xd=np.linalg.norm(x[:,None]-x[None,:],axis=-1);yd=np.linalg.norm(y[:,None]-y[None,:],axis=-1)
        self.assertLess(np.max(abs(xd/xd.max()-yd/yd.max())),.01)
        self.assertEqual(r['landmarks']['lip']['expression_policy'],'reviewed_neutral_only')

    def test_zero_parallax_rejected(self):
        a,_,views=self.fixture()
        with self.assertRaises(ValueError):
            bootstrap([views[0]]*3,list(a),[0,1,2],[],1.)
