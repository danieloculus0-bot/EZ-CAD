import unittest
import numpy as np
from test_multi_adaptive import Combined, heldout_error
from ezcad.iterative_dense import refine_iterative, freeze_rays, evaluate

class Iterative(unittest.TestCase):
    def test_refine(self):
        m,p=Combined().fixture();before=m.vertices.copy()
        a,r=refine_iterative(m,p,3,.5,iterations=3,adaptive_detail={'passes':3,'residual_mm':.12})
        print('iterative',r,'heldout',heldout_error(m),heldout_error(a))
        self.assertGreater(r['accepted_iterations'],0)
        self.assertLess(r['final_validation']['mean_mm'],r['initial_validation']['mean_mm'])
        self.assertLess(heldout_error(a),heldout_error(m))
        self.assertEqual(r['final_validation']['missing'],0)
        self.assertTrue(a.is_volume);self.assertLessEqual(r['cumulative_max_displacement_bound_mm'],3.)
        np.testing.assert_array_equal(m.vertices,before)
    def test_fixed_rays_detect_missing(self):
        m,p=Combined().fixture();f=freeze_rays(m,p,3);q=m.copy();q.apply_translation([1000,0,0]);r=evaluate(q,p,f)
        self.assertEqual(r['rays'],r['missing']);self.assertIsNone(r['mean_mm'])
    def test_invalid(self):
        m,p=Combined().fixture()
        with self.assertRaises(ValueError):refine_iterative(m,p,3,iterations=4)
