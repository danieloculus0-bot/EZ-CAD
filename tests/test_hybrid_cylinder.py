import unittest
import trimesh
from ezcad.hybrid_cylinder import fit_cylinder

class CylinderFit(unittest.TestCase):
    def test_circle(self):
        m=trimesh.creation.cylinder(radius=10,height=20,sections=64)
        f=fit_cylinder(m,.1)
        self.assertAlmostEqual(f['radius_mm'],10)
        self.assertAlmostEqual(f['height_mm'],20)
        self.assertLess(f['max_side_deviation_mm'],.02)
    def test_reject_coarse(self):
        with self.assertRaises(ValueError):
            fit_cylinder(trimesh.creation.cylinder(radius=10,height=20,sections=8),.1)
    def test_reject_box(self):
        with self.assertRaises(ValueError):
            fit_cylinder(trimesh.creation.box(),.1)

    def test_rotated_translated_source_unchanged(self):
        import numpy as np
        m=trimesh.creation.cylinder(radius=10,height=20,sections=64)
        transform=trimesh.transformations.rotation_matrix(.71,[1,2,3])
        m.apply_transform(transform)
        m.apply_translation([17,-8,31])
        before=m.vertices.copy()
        f=fit_cylinder(m,.1)
        self.assertAlmostEqual(f["radius_mm"],10)
        self.assertAlmostEqual(f["height_mm"],20)
        self.assertAlmostEqual(abs(np.dot(f["axis"],transform[:3,2])),1)
        midpoint=np.array(f["base_point_mm"])+10*np.array(f["axis"])
        np.testing.assert_allclose(midpoint,[17,-8,31],atol=1e-7)
        np.testing.assert_array_equal(m.vertices,before)

    def test_disconnected_shell_rejected(self):
        a=trimesh.creation.cylinder(radius=10,height=20,sections=64)
        b=a.copy()
        b.apply_translation([0,0,30])
        with self.assertRaises(ValueError):
            fit_cylinder(trimesh.util.concatenate([a,b]),.1)

    def test_long_rotated_cylinder_with_small_cap_triangles(self):
        import numpy as np
        m=trimesh.creation.cylinder(radius=10,height=500,sections=128)
        rotation=trimesh.transformations.rotation_matrix(.81,[2,1,3])
        m.apply_transform(rotation)
        f=fit_cylinder(m,.1)
        self.assertAlmostEqual(f["height_mm"],500,places=6)
        self.assertAlmostEqual(f["radius_mm"],10,places=6)
        self.assertAlmostEqual(abs(np.dot(f["axis"],rotation[:3,2])),1)
