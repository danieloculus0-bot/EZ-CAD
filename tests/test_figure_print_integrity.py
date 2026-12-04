"""Geometric print-integrity fixtures, independent of photo inference."""
import unittest
import numpy as np
import trimesh
from ezcad.figure_print_integrity import _sat,intersections,thickness,inspect


class FigureIntegrity(unittest.TestCase):
    def test_triangle_crossing_and_coplanar_separation(self):
        a=np.array([[0.,0,0],[2,0,0],[0,2,0]])
        crossing=np.array([[.5,.5,-1],[.5,.5,1],[1,.5,0]])
        overlap=np.array([[.2,.2,0],[1,.2,0],[.2,1,0]])
        separate=np.array([[2.,2,0],[3,2,0],[2,3,0]])
        np.testing.assert_array_equal(_sat(np.repeat(a[None],3,axis=0),np.stack([crossing,overlap,separate]),1e-10),[True,True,False])

    def test_box_and_crossing_components(self):
        a=trimesh.creation.box(extents=[8,8,8])
        self.assertEqual(intersections(a)['status'],'no_intersection_detected')
        b=a.copy();b.apply_translation([3,2,1])
        crossing=trimesh.util.concatenate([a,b])
        self.assertTrue(crossing.is_volume)
        self.assertEqual(intersections(crossing)['status'],'intersection_found')
        b.apply_translation([20,0,0])
        self.assertEqual(intersections(trimesh.util.concatenate([a,b]))['status'],'no_intersection_detected')

    def test_physical_thickness(self):
        thin=trimesh.creation.box(extents=[8,8,.4])
        normal=trimesh.creation.box(extents=[8,8,1.2])
        a=thickness(thin);b=thickness(normal)
        self.assertEqual(a['status'],'thin_features_detected')
        self.assertAlmostEqual(a['minimum_sampled_mm'],.4,places=5)
        self.assertEqual(b['status'],'no_thin_features_detected')
        self.assertAlmostEqual(b['minimum_sampled_mm'],1.2,places=5)
        self.assertFalse(inspect(thin)['accepted'])
        self.assertTrue(inspect(normal)['accepted'])

    def test_budget_fails_closed(self):
        m=trimesh.creation.icosphere(subdivisions=1)
        self.assertEqual(intersections(m,max_pairs=1)['status'],'incomplete')

if __name__=='__main__':unittest.main()
