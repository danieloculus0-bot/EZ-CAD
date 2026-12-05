"""Regression fixtures for bounded, landmark-preserving print repair."""
import unittest
import numpy as np
import trimesh
from ezcad.figure_thickness_repair import propose,repair
from ezcad.figure_print_integrity import thickness


class FigureThicknessRepair(unittest.TestCase):
    def test_local_proposal_does_not_move_protected_points(self):
        m=trimesh.creation.box(extents=[8.,.4,8.])
        for _ in range(3):m=m.subdivide()
        samples=[]
        thickness(m,.8,repair_samples=samples)
        self.assertTrue(samples)
        p=np.asarray(m.vertices).copy()
        # Pick a central thin-wall observation, away from height extrema.
        sample=min(samples,key=lambda s:np.linalg.norm(s[3]))
        protected=p[[np.argmin(np.linalg.norm(p-sample[3],axis=1))]]
        out,n=propose(m,[sample],protected,m,.8)
        d=np.linalg.norm(out.vertices-p,axis=1)
        self.assertEqual(n,1)
        self.assertGreater(float(d.max()),0.)
        self.assertLessEqual(float(d.max()),.35+1e-9)
        np.testing.assert_array_equal(out.vertices[np.linalg.norm(p-protected[0],axis=1)<=.6],
                                      p[np.linalg.norm(p-protected[0],axis=1)<=.6])
        np.testing.assert_array_equal(out.faces,m.faces)
        np.testing.assert_array_equal(m.vertices,p)
        self.assertAlmostEqual(out.extents[2],m.extents[2])

    def test_already_thick_body_remains_unchanged(self):
        m=trimesh.creation.box(extents=[8.,8.,8.])
        def unexpected(_):raise AssertionError('No photographic validation needed for no-op')
        out,r=repair(m,[],unexpected)
        self.assertIs(out,m)
        self.assertFalse(r['accepted'])
        self.assertEqual(r['before']['status'],'no_thin_features_detected')

    def test_rejected_repair_returns_original(self):
        m=trimesh.creation.box(extents=[8.,.4,8.]).subdivide()
        v=m.vertices.copy()
        out,r=repair(m,[],lambda _: (False,{'reason':'fixture photo veto'}))
        self.assertFalse(r['accepted'])
        self.assertIs(out,m)
        np.testing.assert_array_equal(m.vertices,v)

if __name__=='__main__':unittest.main()
