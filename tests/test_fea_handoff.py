import copy
import os
import unittest
from unittest.mock import patch
from ezcad.fea_handoff import handle

MODEL = {"version": 1, "features": [
    {"id": "s", "type": "sketch", "kind": "rectangle", "x": 0, "y": 0, "w": 20, "h": 30},
    {"id": "e", "type": "extrude", "sketch": "s", "distance": 10}
]}

class FEAHandoffTests(unittest.TestCase):
    def test_exact_native_step_and_no_mutation(self):
        model = copy.deepcopy(MODEL)
        data = handle({"operation": "export", "model": model})
        self.assertTrue(data.startswith(b"ISO-10303-21;"))
        self.assertEqual(model, MODEL)
        import cadquery as cq
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.step"
            path.write_bytes(data)
            solid = cq.importers.importStep(str(path)).val()
            self.assertAlmostEqual(solid.Volume(), 6000, places=5)

    def test_missing_optional_solver_does_not_block_export(self):
        with patch.dict(os.environ, {"EZCAD_FEA_ROOT": "", "EZCAD_FEA_PYTHON": ""}):
            self.assertFalse(handle({"operation": "status"})["launch_available"])
            with self.assertRaises(ValueError):
                handle({"operation": "launch", "model": MODEL})
            self.assertTrue(handle({"operation": "export", "model": MODEL}))

    def test_reject_empty_or_injected_command(self):
        with self.assertRaises(ValueError):
            handle({"operation": "export", "model": {"version": 1, "features": []}})
        with self.assertRaises(ValueError):
            handle({"operation": "launch", "model": MODEL, "command": "anything"})
