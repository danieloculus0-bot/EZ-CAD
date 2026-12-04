import unittest
import numpy as np
from ezcad.detail_auto_register import automatic_spec,match,estimate_intrinsics
from ezcad.detail_closeup import register


class AutoDetailRegistration(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(492)
        a={f'p{i:02}':p for i,p in enumerate(rng.uniform(-5,5,(18,3)))}
        def view(f):
            K=np.array([[f,0,249.5],[0,f,249.5],[0,0,1.]])
            P=K@np.column_stack((np.eye(3),[0,0,40]))
            return {k:(lambda q:(q[:2]/q[2]).tolist())(P@np.r_[p,1.]) for k,p in a.items()}
        return a,view(800),view(300),np.ones((500,500),bool)

    def test_training_focal_and_independent_holdout(self):
        a,o,c,m=self.fixture()
        spec={'same_pose_reviewed':True,'canonical_observations':[c]}
        s,r=automatic_spec(spec,a,o,m,2.)
        _,v=register(s,a,m)
        self.assertAlmostEqual(r['focal_px'],800.,places=5)
        self.assertAlmostEqual(r['pixel_span_gain_min'],8/3)
        self.assertLess(v['holdout_max_px'],1e-6)
        o['p00'][0]+=20
        s2,r2=automatic_spec(spec,a,o,m,2.)
        self.assertAlmostEqual(r2['focal_px'],r['focal_px'],places=6)
        with self.assertRaisesRegex(ValueError,'held-out'):register(s2,a,m)

    def test_no_gain_and_duplicate_anchor_rejection(self):
        a,o,c,m=self.fixture()
        with self.assertRaisesRegex(ValueError,'pixel-density'):automatic_spec({'canonical_observations':[o]},a,o,m,2.)
        a['zalias']=a['p00'];o['zalias']=o['p00']
        self.assertEqual(len(match(a,{},o,m)),18)

    def test_sparse_metadata_requirement(self):
        a,o,c,m=self.fixture()
        sparse=dict(list(o.items())[:8])
        with self.assertRaisesRegex(ValueError,'metadata'):estimate_intrinsics(a,sparse,m.shape,None,2.)
        K,method=estimate_intrinsics(a,sparse,m.shape,800.,2.)
        self.assertEqual(method,'metadata_prior')
        self.assertEqual(K[0,0],800.)
