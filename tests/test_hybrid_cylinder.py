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
