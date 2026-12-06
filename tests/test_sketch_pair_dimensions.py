import math
import unittest

from ezcad.entity_constraints import solve_entities


class SketchPairDimensionTests(unittest.TestCase):
    def test_distance_between_centers(self):
        entities = [{'circle': [0, 0, 3]}, {'circle': [8, 6, 2]}]
        row = {'type': 'distance', 'a': 0, 'b': 1, 'point_a': 'center',
               'point_b': 'center', 'value': 18}
        solved, report = solve_entities(entities, [row])
        a, b = [e['circle'] for e in solved]
        self.assertAlmostEqual(math.dist(a[:2], b[:2]), 18, places=5)
        self.assertLessEqual(report['max_residual'], 1e-6)

    def test_signed_components_and_same_line_endpoints(self):
        e = [[[1, 2], [-5, 8]]]
        rows = [{'type': t, 'a': 0, 'b': 0, 'point_a': 'start',
                 'point_b': 'end', 'value': value, 'side': side}
                for t, value, side in [('distance_x', 12, -1), ('distance_y', 9, 1)]]
        solved, _ = solve_entities(e, rows)
        a, b = solved[0]
        self.assertAlmostEqual(b[0]-a[0], -12, places=5)
        self.assertAlmostEqual(b[1]-a[1], 9, places=5)

    def test_zero_positional_dimension_preserves_nonzero_geometry(self):
        entities = [{'circle': [0, 0, 3]}, {'circle': [8, 6, 2]}]
        rows = [{'type': 'distance_x', 'a': 0, 'b': 1, 'point_a': 'center',
                 'point_b': 'center', 'value': 0, 'side': 1},
                {'type': 'distance_y', 'a': 0, 'b': 1, 'point_a': 'center',
                 'point_b': 'center', 'value': 6, 'side': 1}]
        solved, _ = solve_entities(entities, rows)
        a, b = [e['circle'] for e in solved]
        self.assertAlmostEqual(a[0], b[0], places=5)
        self.assertAlmostEqual(b[1]-a[1], 6, places=5)
        self.assertGreater(a[2], 0)
        self.assertGreater(b[2], 0)
        with self.assertRaises(ValueError):
            solve_entities(entities, [{**rows[0], 'type': 'distance'}])

    def test_angle_both_orientations(self):
        for sign in (-1, 1):
            e = [[[0, 0], [10, 0]], [[20, 0], [25, sign*5]]]
            row = {'type': 'angle', 'a': 0, 'b': 1, 'side': sign, 'value': 70}
            solved, _ = solve_entities(e, [row])
            u, v = [[b[0]-a[0], b[1]-a[1]] for a, b in solved]
            angle = math.degrees(math.atan2(u[0]*v[1]-u[1]*v[0], u[0]*v[0]+u[1]*v[1]))
            self.assertAlmostEqual(angle, sign*70, places=5)

    def test_invalid_and_conflicting_dimensions(self):
        e = [[[0, 0], [10, 0]], [[20, 0], [25, 5]]]
        row = {'type': 'angle', 'a': 0, 'b': 1, 'value': 60, 'side': 1}
        with self.assertRaises(ValueError):
            solve_entities(e, [{**row, 'value': 180}])
        with self.assertRaises(ValueError):
            solve_entities(e, [row, {**row, 'value': 40}])
