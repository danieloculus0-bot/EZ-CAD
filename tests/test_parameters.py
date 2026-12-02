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
