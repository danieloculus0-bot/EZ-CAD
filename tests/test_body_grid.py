import unittest
from unittest.mock import patch
import numpy as np
import trimesh
from ezcad.body_grid import tight_reconstruction


class BodyGrid(unittest.TestCase):
    def test_tight_grid_uses_selected_views_and_preserves_coverage(self):
        bounds=[[-200,-200,-200],[200,200,200]]
        mesh=trimesh.creation.box(extents=[80,300,45])
        with patch('ezcad.visual_hull.reconstruct',side_effect=[(mesh,{}),(mesh,{})]) as build:
            out,r=tight_reconstruction([1,2,3],[4,5,6],bounds,128)
        self.assertTrue(r['grid_allocation']['applied'])
        self.assertEqual(build.call_count,2)
        self.assertEqual(build.call_args.args[:2],([1,2,3],[4,5,6]))
        self.assertEqual(build.call_args.args[3],128)
        np.testing.assert_allclose(out.extents,mesh.extents)

    def test_clipped_candidate_falls_back_to_original_bounds(self):
        bounds=[[-200,-200,-200],[200,200,200]]
        mesh=trimesh.creation.box(extents=[80,300,45])
        clipped=trimesh.creation.box(extents=[80,180,45])
        with patch('ezcad.visual_hull.reconstruct',side_effect=[(mesh,{}),(clipped,{}),(mesh,{})]) as build:
            out,r=tight_reconstruction([1,2,3],[4,5,6],bounds,128)
        self.assertFalse(r['grid_allocation']['applied'])
        self.assertEqual(build.call_count,3)
        np.testing.assert_allclose(build.call_args.args[2],bounds)
        np.testing.assert_allclose(out.extents,mesh.extents)
