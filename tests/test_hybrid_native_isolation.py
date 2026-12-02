import copy
import json
import unittest
from test_hybrid_bodies import body
from ezcad.kernel import preview, rebuild
from ezcad.hybrid import native

class HybridNativeIsolation(unittest.TestCase):
    def test_ambiguous_boolean(self):
        for count in (1, 2):
            model = {"version": 1, "features": [body("mesh", 0)]}
            if count == 2:
                model["features"].append(body("other", 100))
            for i, x in enumerate((0, 40)):
                model["features"].extend([
                    {"id": f"s{i}", "type": "sketch", "kind": "rectangle",
                     "w": 8, "h": 8, "x": x, "y": 0, "plane": "XY", "offset": 5},
                    {"id": f"e{i}", "type": "extrude", "sketch": f"s{i}", "distance": 10}])
            self.assertEqual(len(rebuild(native(model)).Solids()), 2)
            preview(model)
            for operation in ("union", "difference", "intersection"):
                candidate = copy.deepcopy(model)
                candidate["features"][0]["mesh_operation"] = operation
                before = copy.deepcopy(candidate)
                with self.assertRaisesRegex(ValueError, "exactly one native solid"):
                    preview(candidate)
                self.assertEqual(candidate, before)
            reopened = json.loads(json.dumps(model))
            reopened["features"][-1]["distance"] = 12
            self.assertAlmostEqual(rebuild(native(reopened)).Volume(), 1408)
            self.assertEqual(preview(reopened)["hybrid"]["source_sha256"],
                             preview(model)["hybrid"]["source_sha256"])
