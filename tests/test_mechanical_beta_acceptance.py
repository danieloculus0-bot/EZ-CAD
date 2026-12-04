"""End-to-end beta acceptance for the shipped editable mechanical fixture.

Reference volumes were calculated independently in CadQuery, not taken from
EZ-CAD preview. This test exercises the actual native kernel and export API.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
import trimesh
from ezcad.kernel import rebuild, preview, export_model
from ezcad.motion import Assembly, scan

FIXTURE = Path(__file__).parent / "fixtures" / "bearing_assembly.ezcad"


class MechanicalBetaAcceptance(unittest.TestCase):
    def setUp(self):
        self.model = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_native_parts_assembly_motion_and_roundtrip(self):
        original = copy.deepcopy(self.model)
        self.assertEqual(self.model["units"], "in")
        housing, shaft = [f["document"] for f in self.model["features"]]
        for doc, volume in [(housing, 64560.85895189876), (shaft, 23514.910806164622)]:
            shape = rebuild(doc)
            self.assertTrue(shape.isValid())
            self.assertEqual(len(shape.Solids()), 1)
            self.assertAlmostEqual(shape.Volume(), volume, places=3)
        assembly = rebuild(self.model)
        self.assertTrue(assembly.isValid())
        self.assertEqual(len(assembly.Solids()), 2)
        self.assertAlmostEqual(assembly.Volume(), 88075.76975806335, places=3)
        self.assertTrue(preview(self.model)["triangles"])
        result = scan(Assembly(self.model, rebuild), "shaft", 0, 360, 13)
        self.assertTrue(result["passed"], result)
        self.assertTrue(result["sampled_only"])
        self.assertEqual(len(result["frames"]), 13)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "assembly.ezcad"
            path.write_text(json.dumps(self.model), encoding="utf-8")
            reopened = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(reopened, original)
            reopened["features"][0]["document"]["parameters"]["plate_width"]["expression"] = "3.25 in"
            changed = rebuild(reopened)
            self.assertTrue(changed.isValid())
            self.assertAlmostEqual(changed.Volume() - assembly.Volume(), 5120.9575, places=3)
            self.assertAlmostEqual(changed.BoundingBox().xlen, 82.55, places=4)
            self.assertTrue(scan(Assembly(reopened, rebuild), "shaft", 0, 360, 5)["passed"])
        self.assertEqual(self.model, original)

    def test_exports_and_reference_drawing(self):
        original = copy.deepcopy(self.model)
        housing = self.model["features"][0]["document"]
        shaft = self.model["features"][1]["document"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, doc, solids in [("housing", housing, 1), ("shaft", shaft, 1), ("assembly", self.model, 2)]:
                path = root / (name + ".step")
                export_model(doc, path, "STEP")
                imported = cq.importers.importStep(str(path)).val()
                self.assertTrue(imported.isValid())
                self.assertEqual(len(imported.Solids()), solids)
                self.assertAlmostEqual(imported.Volume(), rebuild(doc).Volume(), places=3)
            stl = root / "housing.stl"
            export_model(housing, stl, "STL")
            mesh = trimesh.load_mesh(stl, process=True)
            self.assertTrue(mesh.is_volume)
            self.assertLess(abs(mesh.volume - rebuild(housing).Volume()) / rebuild(housing).Volume(), .01)
            dxf = root / "flange.dxf"
            export_model(housing, dxf, "DXF", "Flange profile")
            import ezdxf
            self.assertGreater(len(ezdxf.readfile(dxf).modelspace()), 0)
            drawing = root / "housing.svg"
            export_model(housing, drawing, "SHEET_SVG")
            svg = drawing.read_text(encoding="utf-8")
            for label in ("TOP", "FRONT", "RIGHT", "ISO", "76.20", "63.50"):
                self.assertIn(label, svg)
        self.assertEqual(self.model, original)
