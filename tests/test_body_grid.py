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

    def test_only_subvoxel_shells_removed(self):
        from ezcad.body_grid import remove_subvoxel_shells
        large=trimesh.creation.box(extents=[30,40,20])
        # Use a minimal octahedron, matching observed eight-triangle shells.
        tiny=trimesh.Trimesh(vertices=[[.1,0,0],[-.1,0,0],[0,.1,0],[0,-.1,0],[0,0,.1],[0,0,-.1]],
            faces=[[0,2,4],[2,1,4],[1,3,4],[3,0,4],[2,0,5],[1,2,5],[3,1,5],[0,3,5]],process=False)
        tiny.apply_translation([20,0,0])
        mesh=trimesh.util.concatenate([large,tiny])
        out,removed=remove_subvoxel_shells(mesh,1,[1,1,1])
        self.assertEqual(len(removed),1)
        self.assertEqual(out.body_count,1)
        self.assertAlmostEqual(out.volume,large.volume)
        real=trimesh.creation.box(extents=[3,3,3]);real.apply_translation([25,0,0])
        multi=trimesh.util.concatenate([large,tiny,real])
        out,removed=remove_subvoxel_shells(multi,1,[1,1,1])
        self.assertEqual(out.body_count,3)
        self.assertEqual(removed,[])
