import unittest
from ezcad.kernel import rebuild
from ezcad.sketch_validation import validate_polygon


def document(points, holes=None, constraints=None, extrude=False):
    sketch = dict(id="s", type="sketch", kind="polygon", points=points)
    if holes is not None:
        sketch["holes"] = holes
    if constraints is not None:
        sketch["constraints"] = constraints
    features = [sketch]
    if extrude:
        features.append(dict(id="e", type="extrude", sketch="s", distance=2))
    return dict(version=1, features=features)


class SketchTopology(unittest.TestCase):
    def setUp(self):
        self.outer = [[0, 0], [10, 0], [10, 10], [0, 10]]

    def test_invalid_sketch_rejected_before_solid_operation(self):
        for points in (
            [[0, 0], [10, 10], [0, 10], [10, 0]],
            [[0, 0], [5, 0], [10, 0]],
            [[0, 0], [10, 0], [10, 0], [0, 10]],
            [[0, 0], [10, 0], [0, 10], [0, 0]],
        ):
            with self.subTest(points=points), self.assertRaisesRegex(ValueError, "Feature 1.*Outer sketch loop"):
                rebuild(document(points))

    def test_constraint_solution_is_validated(self):
        target = [[0, 0], [10, 10], [0, 10], [10, 0]]
        constraints = [dict(type="fixed", i=i, x=x, y=y) for i, (x, y) in enumerate(target)]
        with self.assertRaisesRegex(ValueError, "Feature 1.*Outer sketch loop"):
            rebuild(document(self.outer, constraints=constraints))

    def test_holes_strictly_inside_and_disjoint(self):
        first = [[2, 2], [5, 2], [5, 5], [2, 5]]
        for holes in (
            [[[0, 0], [1, 2], [2, 1]]],
            [[[9, 9], [11, 9], [11, 11], [9, 11]]],
            [first, [[5, 5], [7, 5], [7, 7], [5, 7]]],
            [first, [[3, 3], [4, 3], [4, 4], [3, 4]]],
            [first, [[4, 4], [6, 4], [6, 6], [4, 6]]],
        ):
            with self.subTest(holes=holes), self.assertRaisesRegex(ValueError, "Inner sketch loop"):
                validate_polygon(self.outer, holes)
        hole = [[2, 2], [4, 2], [4, 4], [2, 4]]
        self.assertAlmostEqual(rebuild(document(self.outer, [hole], extrude=True)).Volume(), 192)

    def test_valid_concave_profile(self):
        p = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]]
        self.assertAlmostEqual(rebuild(document(p, extrude=True)).Volume(), 128)
