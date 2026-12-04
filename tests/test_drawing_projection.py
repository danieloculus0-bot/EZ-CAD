import unittest
import cadquery as cq
from ezcad.drawing_projection import project_edges

TOP = ((1, 0, 0), (0, 1, 0))
FRONT = ((1, 0, 0), (0, 0, 1))
RIGHT = ((0, 1, 0), (0, 0, 1))
ISO = ((2**-.5, 2**-.5, 0), (-6**-.5, 6**-.5, 2/6**.5))


def bounds(paths):
    points = [p for path in paths for p in path]
    return tuple((min(p[i] for p in points), max(p[i] for p in points)) for i in range(2))


class DrawingProjectionTests(unittest.TestCase):
    def test_world_basis_and_translation(self):
        shape = cq.Workplane('XY').box(20, 10, 8).val().translate((30, 40, 50))
        for basis, expected in ((TOP, ((20, 40), (35, 45))),
                                (FRONT, ((20, 40), (46, 54))),
                                (RIGHT, ((35, 45), (46, 54)))):
            with self.subTest(basis=basis):
                paths = project_edges([shape], basis)
                self.assertEqual(len(paths['visible']), 4)
                for actual, target in zip(bounds(paths['visible']), expected):
                    for a, b in zip(actual, target):
                        self.assertAlmostEqual(a, b, places=6)
        self.assertEqual(len(project_edges([shape], ISO)['visible']), 9)

    def test_assembly_occlusion(self):
        front = cq.Workplane('XY').box(20, 20, 2).val().translate((0, 0, 10))
        rear = cq.Workplane('XY').box(6, 6, 2).val()
        paths = project_edges([front, rear], TOP)
        self.assertEqual(len(paths['visible']), 4)
        self.assertTrue(all(max(abs(x), abs(y)) == 10 for path in paths['visible'] for x, y in path))
        self.assertTrue(any(all(max(abs(x), abs(y)) == 3 for x, y in path) for path in paths['hidden']))

    def test_sphere_silhouette_and_invalid_inputs(self):
        sphere = cq.Workplane('XY').sphere(5).val()
        paths = project_edges([sphere], TOP)
        for path in paths['visible']:
            for x, y in path:
                self.assertAlmostEqual((x*x+y*y)**.5, 5, places=5)
        with self.assertRaisesRegex(ValueError, 'orthonormal'):
            project_edges([sphere], ((1, 0, 0), (1, 0, 0)))
        with self.assertRaisesRegex(ValueError, 'requires geometry'):
            project_edges([], TOP)
        with self.assertRaisesRegex(ValueError, 'edge budget'):
            project_edges([sphere], TOP, max_edges=0)
