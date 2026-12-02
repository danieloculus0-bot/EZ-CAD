"""Integration smoke against the bundled real workbench engines."""
import base64
import io
import unittest
import zipfile
from ezcad import workbenches as wb


@unittest.skipUnless(wb.status()["fair"]["available"], "FAIR not bundled")
class FairTest(unittest.TestCase):
    def test_review_and_export(self):
        import pymupdf
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((120, 150), "2.125 +.005/-.005", fontsize=12)
            raw = doc.tobytes()
        result = wb.fair({"operation": "inspect", "pdf": base64.b64encode(raw).decode(), "ocr": False})
        self.assertTrue(result["rows"], result)
        row = result["rows"][0]
        package = wb.fair({"operation": "export", "session": result["session"], "rows": [{"id": row["id"]}]})
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertIn("drawing_BALLOONED.pdf", archive.namelist())
            self.assertIn("drawing_FAI.xlsx", archive.namelist())
            self.assertIn("review.json", archive.namelist())
            self.assertIsNone(archive.testzip())


@unittest.skipUnless(wb.status()["cam"]["available"], "CAM not bundled")
class CamTest(unittest.TestCase):
    def test_active_solid_facing(self):
        model = {"version": 1, "features": [
            {"id":"s","type":"sketch","kind":"rectangle","x":0,"y":0,"w":20,"h":30},
            {"id":"e","type":"extrude","sketch":"s","distance":10}
        ]}
        payload = {"model":model,"setup":{"width_mm":26,"height_mm":36,"facing_allowance_mm":1},
                   "tool":{"diameter_mm":10}}
        result = wb.cam(payload)
        self.assertEqual(result["bounds_mm"], [20,30,10])
        self.assertTrue(result["moves"])
        self.assertEqual(result["passes"], 2)
        payload["setup"]["width_mm"] = 1
        with self.assertRaises(ValueError):
            wb.cam(payload)


if __name__ == "__main__":
    unittest.main()
