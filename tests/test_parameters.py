import unittest
from ezcad.parameters import resolve
from ezcad.kernel import rebuild


class Parameters(unittest.TestCase):
    def setUp(self):
        self.model = {"version": 1, "units": "in", "features": [
            {"id": "s", "type": "sketch", "kind": "rectangle", "x": 0, "y": 0, "w": 25.4, "h": 12.7},
            {"id": "e", "type": "extrude", "sketch": "s", "distance": 2.54}
        ], "parameters": {
            "d9": {"feature": "s", "field": "w", "expression": "2 in"},
            "d8": {"feature": "s", "field": "h", "expression": "=d9/2"},
            "d10": {"feature": "e", "field": "distance", "expression": "=d8/4"}
        }}

    def test_geometry_and_source_preservation(self):
        resolved, values = resolve(self.model)
        self.assertAlmostEqual(values["d8"]["mm"], 25.4)
        self.assertAlmostEqual(resolved["features"][1]["distance"], 6.35)
        self.assertEqual(self.model["features"][0]["w"], 25.4)
        self.assertAlmostEqual(rebuild(self.model).Volume(), 50.8 * 25.4 * 6.35, places=6)

    def test_cycle_and_unknown(self):
        self.model["parameters"]["d9"]["expression"] = "=d8"
        with self.assertRaisesRegex(ValueError, "Circular"):
            resolve(self.model)
        self.model["parameters"]["d9"]["expression"] = "=missing"
        with self.assertRaisesRegex(ValueError, "Unknown"):
            resolve(self.model)

    def test_units_and_literal(self):
        self.model["parameters"]["d9"]["expression"] = "50.8 mm"
        self.assertAlmostEqual(resolve(self.model)[1]["d9"]["value"], 2)
        self.model["units"] = "mm"
        self.assertAlmostEqual(resolve(self.model)[1]["d9"]["value"], 50.8)

    def test_reject_code(self):
        for expr in ["__import__('os')", "d9.__class__", "1/0", "10**100"]:
            self.model["parameters"]["d9"]["expression"] = expr
            with self.assertRaises(ValueError):
                resolve(self.model)

    def test_unit_qualified_fractions(self):
        for units, expression, expected in [
            ("in", "1/4 in", 6.35),
            ("mm", "1/4 in", 6.35),
            ("in", "1 1/2 in", 38.1),
            ("mm", "1 1/2 in", 38.1),
            ("in", "3/4 mm", 0.75),
            ("mm", "3/4 mm", 0.75),
            ("in", "2*(1/4 in)", 12.7),
            ("in", "-1 1/2 in", -38.1),
        ]:
            with self.subTest(units=units, expression=expression):
                self.model["units"] = units
                self.model["parameters"]["d9"]["expression"] = expression
                self.assertAlmostEqual(resolve(self.model)[1]["d9"]["mm"], expected)
        self.model["parameters"]["d9"]["expression"] = "1/0 in"
        with self.assertRaises(ValueError):
            resolve(self.model)

    def test_bare_mixed_fraction_and_syntax(self):
        for expression, expected in [
            ("=1 1/2", 38.1),
            ("=-1 1/2", -38.1),
            ("=2*(1 1/2)", 76.2),
            ("=1 1/2 in + 1/4 in", 44.45),
        ]:
            with self.subTest(expression=expression):
                self.model["parameters"]["d9"]["expression"] = expression
                self.assertAlmostEqual(resolve(self.model)[1]["d9"]["mm"], expected)
        self.model["units"] = "mm"
        self.model["parameters"]["d9"]["expression"] = "=1 1/2"
        self.assertAlmostEqual(resolve(self.model)[1]["d9"]["mm"], 1.5)
        for expression in ("=d8+", "=1 1/0", "=1 2/"):
            self.model["parameters"]["d9"]["expression"] = expression
            with self.subTest(expression=expression), self.assertRaisesRegex(ValueError, "Parameter d9"):
                resolve(self.model)

    def test_pattern_and_hole_length_targets(self):
        self.model["features"].extend([
            {"id": "p", "type": "linear_pattern", "spacing": 10},
            {"id": "m", "type": "mirror", "offset": 0},
            {"id": "h", "type": "hole", "offset": 0, "pitch": 1, "major_diameter": 5},
        ])
        for name, feature, field in [
            ("spacing", "p", "spacing"), ("mirror_offset", "m", "offset"),
            ("hole_offset", "h", "offset"), ("pitch", "h", "pitch"),
            ("major", "h", "major_diameter"),
        ]:
            self.model["parameters"][name] = {"feature": feature, "field": field, "expression": "=d9/8"}
        resolved, receipt = resolve(self.model)
        for name in ("spacing", "mirror_offset", "hole_offset", "pitch", "major"):
            self.assertAlmostEqual(receipt[name]["mm"], 6.35)
