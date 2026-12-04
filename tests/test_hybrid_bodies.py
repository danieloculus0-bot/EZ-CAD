import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import trimesh
from ezcad.kernel import preview, export_model
from ezcad.hybrid import evaluate


def body(id, x):
    raw = trimesh.creation.box(extents=[10, 10, 10]).export(file_type="glb")
    return {"id": id, "type": "mesh_body", "format": "glb",
            "source": base64.b64encode(raw).decode(),
            "source_sha256": hashlib.sha256(raw).hexdigest(), "size_mm": 10, "tx": x}


class IndependentHybridBodies(unittest.TestCase):
    def setUp(self):
        self.model = {"version": 1, "features": [body("a", 0), body("b", 30),
            {"id": "s", "type": "sketch", "kind": "rectangle", "w": 8, "h": 8,
             "x": 0, "y": 0, "plane": "XY", "offset": 5},
            {"id": "e", "type": "extrude", "sketch": "s", "distance": 10}]}

    def test_independent_preview_and_roundtrip(self):
        original = copy.deepcopy(self.model)
        p = preview(self.model)
        self.assertEqual(self.model, original)
        records = p["hybrid"]["bodies"]
        self.assertEqual([r["id"] for r in records], ["a", "b"])
        self.assertEqual(records[0]["face_start"], 0)
        self.assertEqual(records[1]["face_start"], records[0]["face_count"])
        for record in records:
            self.assertTrue(record["watertight"])
            self.assertAlmostEqual(record["volume"], 1000)
        self.assertIsNone(p["properties"]["volume"])
        # JSON feature serialization: no extra archive or generated history.
        reopened = json.loads(json.dumps(self.model))
        reopened["features"][0]["tx"] = -20
        reopened["features"][3]["distance"] = 12
        q = preview(reopened)
        self.assertEqual(q["hybrid"]["bodies"][1], records[1])
        self.assertEqual(q["hybrid"]["bodies"][0]["source_sha256"], records[0]["source_sha256"])
        self.assertAlmostEqual(q["hybrid"]["bodies"][0]["bounds"][0][0], -25)
        self.assertAlmostEqual(q["hybrid"]["cad_bounds"][1][2], 17)
        self.assertEqual(self.model, original)

    def test_export_retains_bodies(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multi.glb"
            export_model(self.model, path, "GLB")
            scene = trimesh.load_scene(path)
            self.assertEqual(len(scene.graph.nodes_geometry), 3)
            with self.assertRaises(ValueError):
                export_model(self.model, Path(tmp) / "bad.step", "STEP")

    def test_intersection_and_unrelated_body(self):
        self.model["features"][0]["mesh_operation"] = "intersection"
        p = preview(self.model)
        records = p["hybrid"]["bodies"]
        self.assertAlmostEqual(records[0]["volume"], 320, places=3)
        self.assertAlmostEqual(records[1]["volume"], 1000)
        self.assertTrue(p["hybrid"]["combined"])
        single = copy.deepcopy(self.model)
        single["features"].pop(1)
        self.assertAlmostEqual(evaluate(single)[2].volume, 320, places=3)

    def test_failed_operation_does_not_mutate(self):
        self.model["features"][0]["mesh_operation"] = "union"
        self.model["features"][1]["mesh_operation"] = "difference"
        before = copy.deepcopy(self.model)
        with self.assertRaises(ValueError):
            preview(self.model)
        self.assertEqual(self.model, before)

    def test_boolean_availability_tracks_selected_operand(self):
        p = preview(self.model)
        self.assertTrue(all(r["mesh_boolean_available"] for r in p["hybrid"]["bodies"]))
        self.model["features"][0]["mesh_operation"] = "intersection"
        p = preview(self.model)
        self.assertTrue(p["hybrid"]["bodies"][0]["mesh_boolean_available"])
        self.assertFalse(p["hybrid"]["bodies"][1]["mesh_boolean_available"])
        self.model["features"][0]["mesh_operation"] = "separate"
        self.model["features"] = self.model["features"][:2]
        p = preview(self.model)
        self.assertFalse(p["hybrid"]["mesh_boolean_available"])
        self.assertFalse(any(r["mesh_boolean_available"] for r in p["hybrid"]["bodies"]))
        self.model["features"].pop()
        self.assertFalse(preview(self.model)["hybrid"]["mesh_boolean_available"])

    def test_single_body_metadata_matches_multiple_body_contract(self):
        single = copy.deepcopy(self.model)
        single["features"].pop(1)
        p = preview(single)
        record = p["hybrid"]["bodies"][0]
        multi = preview(self.model)["hybrid"]["bodies"][0]
        self.assertEqual(record, multi)
        self.assertAlmostEqual(record["volume"], 1000)
        self.assertIsNone(p["properties"]["volume"])
        self.assertTrue(record["editable"])
        self.assertTrue(record["watertight"])
        single["features"][0]["mesh_operation"] = "intersection"
        p = preview(single)
        record = p["hybrid"]["bodies"][0]
        self.assertAlmostEqual(record["volume"], 320, places=3)
        self.assertAlmostEqual(p["properties"]["volume"], 320, places=3)
        self.assertFalse(record["editable"])
        self.assertEqual(record["mode"], "intersection")
        self.assertEqual(record["engine"], p["hybrid"]["mesh_boolean_engine"])
        self.assertEqual(record["source_sha256"], multi["source_sha256"])
        self.assertEqual(record["source_bounds"], multi["source_bounds"])

    def test_single_open_mesh_reports_unknown_volume(self):
        raw = trimesh.creation.box()
        raw.update_faces(list(range(11)))
        data = raw.export(file_type="stl")
        feature = {"id": "open", "type": "mesh_body", "format": "stl",
                   "source": base64.b64encode(data).decode(), "size_mm": 10}
        p = preview({"version": 1, "features": [feature]})
        record = p["hybrid"]["bodies"][0]
        self.assertFalse(record["watertight"])
        self.assertIsNone(record["volume"])
        self.assertIsNone(p["properties"]["volume"])

    def test_duplicate_ids_rejected(self):
        self.model["features"][1]["id"] = "a"
        with self.assertRaises(ValueError):
            preview(self.model)
