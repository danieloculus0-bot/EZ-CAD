"""Exact bin parity and larger-grid work regression."""
import unittest
import numpy as np
from ezcad.projected_bins import candidates


class ProjectedBins(unittest.TestCase):
    def test_exact_inclusive_boundary_and_subset_parity(self):
        rng=np.random.default_rng(42)
        lo=rng.uniform(-100,100,(800,2));hi=lo+rng.uniform(0,60,(800,2))
        lo=np.vstack((lo,[-16,0],[16,16]));hi=np.vstack((hi,[0,16],[32,32]))
        p=np.vstack((rng.uniform(-130,130,(500,2)),[0,0],[16,16],[-16,16]))
        subset=np.r_[np.arange(0,500,3),500,501,502]
        seen=[]
        for faces,group in candidates(lo,hi,p,subset):
            x,y=np.floor(p[group[0]]/16)
            expected=np.flatnonzero((lo[:,0]<=16*(x+1))&(hi[:,0]>=16*x)&(lo[:,1]<=16*(y+1))&(hi[:,1]>=16*y))
            np.testing.assert_array_equal(faces,expected)
            seen.extend(group)
        self.assertEqual(sorted(seen),subset.tolist())

    def test_grid_that_exceeded_previous_work_limit(self):
        y,x=np.mgrid[:224,:224]
        lo=np.column_stack((x.ravel(),y.ravel()))*4
        hi=lo+3
        y,x=np.mgrid[:56,:56]
        pixels=np.column_stack((x.ravel(),y.ravel()))*16+1
        self.assertGreater(len(lo)*len(pixels),30_000_000)
        count=0
        for faces,group in candidates(lo,hi,pixels):
            count+=len(group)
            self.assertGreater(len(faces),0)
        self.assertEqual(count,len(pixels))
        with self.assertRaisesRegex(ValueError,'work budget'):
            list(candidates(lo,hi,pixels,work_limit=1000))
