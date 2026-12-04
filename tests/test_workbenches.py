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


    def test_negative_text_is_literal_in_fai_workbook(self):
        import pymupdf
        from openpyxl import load_workbook
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((120, 150), "2.125 +.005/-.005", fontsize=12)
            raw = doc.tobytes()
        result = wb.fair({"operation":"inspect", "pdf":base64.b64encode(raw).decode(), "ocr":False})
        row = result["rows"][0]
        data = {"operation":"export", "session":result["session"],
                "rows":[{"id":row["id"], "operator_comment":"-0.002 after plating"}]}
        with zipfile.ZipFile(io.BytesIO(wb.fair(data))) as archive:
            with io.BytesIO(archive.read("drawing_FAI.xlsx")) as buf:
                book = load_workbook(buf, data_only=False)
                try:
                    matches = [c for sheet in book for cells in sheet.iter_rows()
                               for c in cells if c.value == "-0.002 after plating"]
                    self.assertEqual(len(matches),1)
                    self.assertEqual(matches[0].coordinate,"N24")
                    self.assertEqual(matches[0].data_type,"s")
                    self.assertIsNone(book["FAI FORM"]["J24"].value)
                finally:
                    book.close()
        import json
        with zipfile.ZipFile(io.BytesIO(wb.fair(data))) as archive:
            self.assertEqual(json.loads(archive.read("review.json"))["rows"][0]["operator_comment"],"-0.002 after plating")
        for formula in ("=1+1", "  =1+1", "\t=1+1"):
            data["rows"][0]["operator_comment"] = formula
            with self.assertRaisesRegex(ValueError, "formula text"):
                wb.fair(data)

    def test_approved_source_and_title_block_output_parity(self):
        import json
        import tempfile
        from pathlib import Path
        import pymupdf
        from openpyxl import load_workbook
        from hybrid_extraction import extract_pdf_dimensions_hybrid
        from ez_fair_enhancements import ExtractionSettings
        from extractor_active import add_pdf_balloons
        from default_fai_template import create_neutral_fai_template
        from fai_template_writer import fill_fai_template_pages
        from ezcad.fair_engine import source_lock

        status = wb.status()["fair"]
        self.assertEqual(status["revision"], source_lock()["revision"])
        self.assertTrue(status["source_verified"])
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((120, 150), "1.25", fontsize=12)
            page.insert_text((120, 200), "2.125 +.005/-.005", fontsize=12)
            page.insert_text((150, 740), "TWO PLACE DECIMAL 0.037", fontsize=9)
            page.insert_text((150, 755), "THREE PLACE DECIMAL 0.005", fontsize=9)
            raw = doc.tobytes()
        result = wb.fair({"operation": "inspect", "pdf": base64.b64encode(raw).decode(), "ocr": False})
        row = next((r for r in result["rows"] if r["nominal"] == 1.25), None)
        self.assertIsNotNone(row, result["rows"])
        self.assertEqual(row["metadata"].get("tolerance_source"), "drawing_title_block")
        self.assertAlmostEqual(row["lsl"], 1.213)
        self.assertAlmostEqual(row["usl"], 1.287)
        package = wb.fair({"operation":"export", "session":result["session"],
                           "rows":[{"id":r["id"]} for r in result["rows"]]})
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(package)) as archive:
            root = Path(tmp)
            drawing = root / "drawing.pdf"
            drawing.write_bytes(raw)
            chars = extract_pdf_dimensions_hybrid(drawing, ExtractionSettings(enable_ocr_fallback=False))
            self.assertEqual(len(chars), len(result["rows"]))
            direct_pdf = add_pdf_balloons(drawing, chars, root / "direct.pdf")
            master = create_neutral_fai_template(root / "master.xlsx")
            direct_book = fill_fai_template_pages(master, chars, root / "direct.xlsx")[0]
            with pymupdf.open(direct_pdf) as direct, pymupdf.open(stream=archive.read("drawing_BALLOONED.pdf"), filetype="pdf") as integrated:
                self.assertEqual(len(direct), len(integrated))
                for a, b in zip(direct, integrated):
                    self.assertEqual(a.rect, b.rect)
                    self.assertEqual(a.get_pixmap().samples, b.get_pixmap().samples)
            a = load_workbook(direct_book, data_only=False)
            b = load_workbook(io.BytesIO(archive.read("drawing_FAI.xlsx")), data_only=False)
            try:
                self.assertEqual(a.sheetnames, b.sheetnames)
                for name in a.sheetnames:
                    self.assertEqual(list(a[name].values), list(b[name].values))
                    self.assertEqual(str(a[name].merged_cells), str(b[name].merged_cells))
            finally:
                a.close()
                b.close()
            self.assertEqual(json.loads(archive.read("review.json"))["fair_engine"]["revision"], status["revision"])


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
