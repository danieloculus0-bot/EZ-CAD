import unittest
import numpy as np
import trimesh
from ezcad.hybrid_repair import fill_triangle
from ezcad.hybrid_edits import apply_edits, topology_key


class TriangularRepair(unittest.TestCase):
    def test_cube_repair_and_replay(self):
        cube=trimesh.creation.box(extents=[10]*3)
        ids=cube.faces[0].tolist()
        mesh=trimesh.Trimesh(vertices=cube.vertices.copy(),faces=cube.faces[1:],process=False)
        before=topology_key(mesh)
        self.assertFalse(mesh.is_watertight)
        edit=dict(type='fill_triangle',selection='vertex',indices=ids,topology=before)
        out=apply_edits(mesh,[edit])
        self.assertTrue(out.is_volume)
        self.assertEqual(len(out.faces),12)
        self.assertAlmostEqual(out.volume,1000)
        np.testing.assert_allclose(out.bounds,cube.bounds)
        self.assertEqual(topology_key(mesh),before)
        with self.assertRaises(ValueError):
            apply_edits(out,[edit])

    def test_invalid_boundary(self):
        cube=trimesh.creation.box()
        with self.assertRaises(ValueError):
            fill_triangle(cube,cube.faces[0].tolist())
        mesh=trimesh.Trimesh(vertices=cube.vertices.copy(),faces=cube.faces[2:],process=False)
        with self.assertRaises(ValueError):
            fill_triangle(mesh,cube.faces[0].tolist())
