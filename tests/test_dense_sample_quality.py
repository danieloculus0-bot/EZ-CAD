import unittest
import numpy as np
from ezcad.dense_sample_quality import agreement_weights,select


class DenseSampleQuality(unittest.TestCase):
    def test_agreement_and_resolution_weight(self):
        np.testing.assert_allclose(agreement_weights([0,.05,.1],.1,.05,10),[1,.6,.2])
        self.assertAlmostEqual(agreement_weights([0],.1,.5,10)[0],.1)
        with self.assertRaises(ValueError):agreement_weights([0],0,.05,10)

    def test_budget_coverage_and_deterministic_selection(self):
        p=np.random.default_rng(42).uniform(0,10,(2000,3))
        ids=np.arange(len(p))
        a,ab=select(p,np.ones(len(p)),ids,10)
        b,bb=select(p,np.full(len(p),.1),ids,10)
        self.assertEqual(len(a),ab)
        self.assertEqual(ab,256)
        self.assertEqual(len(b),bb)
        self.assertEqual(bb,83)
        self.assertEqual(len(set(a)),len(a))
        self.assertTrue(np.all(np.ptp(p[a],axis=0)>9))
        perm=np.random.default_rng(3).permutation(len(p))
        c,cb=select(p[perm],np.ones(len(p)),ids[perm],10)
        np.testing.assert_array_equal(ids[a],ids[perm][c])

    def test_empty_and_small_sample_sets(self):
        a,b=select(np.empty((0,3)),[],[],10)
        self.assertEqual(b,0)
        self.assertEqual(len(a),0)
        a,b=select(np.zeros((3,3)),[.1,.2,.3],[0,1,2],10)
        self.assertEqual(b,3)
        self.assertEqual(set(a),{0,1,2})
        with self.assertRaises(ValueError):select(np.zeros((3,3)),[.1,2,.3],[0,1,2],10)
