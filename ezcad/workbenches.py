"""Local, bounded bridges to the pinned EZ FAIR and EZ CAM engines."""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
import secrets
import tempfile
import threading
import time
import zipfile
from collections import OrderedDict
from dataclasses import asdict
from pathlib import Path

_SESSIONS = OrderedDict()
_LIMIT = 12_000_000
_FAIR_EXTRACTION_LOCK = threading.RLock()


def _bytes(value):
    if not isinstance(value, str) or len(value) > 16_000_000:
        raise ValueError("File exceeds the local 12 MB limit")
    raw = base64.b64decode(value, validate=True)
    if not raw or len(raw) > _LIMIT:
        raise ValueError("Invalid file size")
    return raw


def status():
    result = {}
    for name, modules in (("fair", ("hybrid_extraction", "fai_template_writer", "pymupdf", "ez_fair_enhancements")),
                          ("cam", ("ezcam.core", "ezcam.post"))):
        try:
            details = {}
            if name == "fair":
                from .fair_engine import verify_fair_engine
                details = verify_fair_engine()
            for module in modules:
                __import__(module)
            result[name] = {"available": True, **details}
        except ImportError as exc:
            result[name] = {"available": False, "reason": str(exc)}
    return result


def _write_operator_comments(path, comments, selected):
    """Apply only explicitly entered notes to the output, never OCR diagnostics.

    Reuse the pinned writer's sheet and column contract. No changes to the
    approved source, template, formulas or untouched exports.
    """
    if not any(comments):
        return
    from openpyxl import load_workbook
    from fai_template_writer import (_pick_sheet, _is_r3_form,
        _find_generic_header_row, R3_START_ROW, R3_COLUMNS, R3_TEMPLATE_CAPACITY)
    book = load_workbook(path, data_only=False)
    try:
        master = _pick_sheet(book)
        controlled = _is_r3_form(master)
        if not controlled:
            header, columns = _find_generic_header_row(master)
        for index, comment in enumerate(comments):
            if not comment:
                continue
            if controlled:
                page, offset = divmod(index, R3_TEMPLATE_CAPACITY)
                sheet = master if page == 0 else book[f"{master.title} {page+1}"]
                row, col = R3_START_ROW + offset, R3_COLUMNS["Comments"]
                number_col = R3_COLUMNS["Char Number"]
                # The non-formula R3 writer numbers each continuation locally.
                allowed = {index+1, offset+1}
            else:
                sheet, row, col = master, header+1+index, columns["Comments"]
                number_col = columns["Char Number"]
                allowed = {selected[index].char_number}
            if sheet.cell(row,number_col).value not in allowed:
                raise ValueError("FAI output characteristic mapping changed")
            cell = sheet.cell(row,col)
            if cell.value not in (None,""):
                raise ValueError("FAI output comments cell is not blank")
            cell.value = comment
            cell.data_type = "s"
        book.save(path)
    finally:
        book.close()


def fair(data):
    from .fair_engine import verify_fair_engine
    verify_fair_engine()
    from hybrid_extraction import extract_pdf_dimensions_hybrid
    from ez_fair_enhancements import ExtractionSettings
    from extractor_active import add_pdf_balloons
    from fai_template_writer import fill_fai_template_pages
    from default_fai_template import create_neutral_fai_template
    import pymupdf
    now = time.monotonic()
    for key in list(_SESSIONS):
        if now - _SESSIONS[key][0] > 1800:
            del _SESSIONS[key]
    op = data.get("operation")
    if op == "inspect":
        raw = _bytes(data["pdf"])
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Expected PDF drawing")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "drawing.pdf"
            source.write_bytes(raw)
            with pymupdf.open(source) as doc:
                if not 1 <= len(doc) <= 50 or doc.needs_pass:
                    raise ValueError("Expected an unlocked PDF with 1 to 50 pages")
            settings = ExtractionSettings(enable_ocr_fallback=bool(data.get("ocr", True)))
            # The approved engine uses mutable legacy defaults. Do not run its
            # extraction concurrently in the local threaded CAD server.
            with _FAIR_EXTRACTION_LOCK:
                chars = extract_pdf_dimensions_hybrid(source, settings)
        if len(chars) > 2000:
            raise ValueError("Too many characteristics for a single review")
        token = secrets.token_urlsafe(24)
        while len(_SESSIONS) >= 4:
            _SESSIONS.popitem(last=False)
        _SESSIONS[token] = (now, raw, chars)
        return {"session": token, "sha256": hashlib.sha256(raw).hexdigest(),
                "rows": [{"id": i, **asdict(c)} for i, c in enumerate(chars)]}
    if op != "export":
        raise ValueError("Unknown EZ FAIR operation")
    session = _SESSIONS.get(data.get("session"))
    if session is None:
        raise ValueError("Review session expired. Inspect the drawing again.")
    _, raw, original = session
    edits = data.get("rows")
    if not isinstance(edits, list) or not edits or len(edits) > len(original):
        raise ValueError("Select at least one reviewed characteristic")
    selected, seen = [], set()
    operator_comments = []
    for row in edits:
        index = row["id"]
        if type(index) is not int or not 0 <= index < len(original) or index in seen:
            raise ValueError("Invalid or repeated characteristic")
        seen.add(index)
        c = copy.deepcopy(original[index])
        for field in ("nominal", "lsl", "usl"):
            if field not in row:
                continue
            value = row[field]
            if value in ("", None):
                value = None
            else:
                try:
                    value = float(value)
                    if not math.isfinite(value):
                        raise ValueError("Nonfinite value")
                except (TypeError, ValueError):
                    if field != "nominal" or not isinstance(value, str) or len(value) > 250:
                        raise ValueError("Invalid characteristic value")
                    if value.lstrip().startswith("="):
                        raise ValueError("Spreadsheet formula text is not a characteristic")
            setattr(c, field, value)
        if isinstance(c.lsl, (int, float)) and isinstance(c.usl, (int, float)) and c.lsl > c.usl:
            raise ValueError("Lower limit exceeds upper limit")
        if "tooling" in row:
            value = str(row["tooling"])[:500]
            if value.lstrip().startswith("="):
                raise ValueError("Spreadsheet formula text is not allowed")
            c.tooling = value
        # Old API clients may send comments; new UI sends an explicit blank-by-
        # default operator field. Do not copy extracted c.comments to Excel.
        comment = row.get("operator_comment", row.get("comments", ""))
        if not isinstance(comment, str) or len(comment) > 500:
            raise ValueError("Invalid operator comment")
        if comment.lstrip().startswith("="):
            raise ValueError("Spreadsheet formula text is not allowed")
        operator_comments.append(comment)
        c.char_number = len(selected) + 1
        selected.append(c)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "drawing.pdf"
        source.write_bytes(raw)
        template = root / "template.xlsx"
        if data.get("template"):
            template.write_bytes(_bytes(data["template"]))
        else:
            create_neutral_fai_template(template)
        pdf = add_pdf_balloons(source, selected, root / "drawing_BALLOONED.pdf")
        books = fill_fai_template_pages(template, selected, root / "drawing_FAI.xlsx")
        if len(books) != 1:
            raise ValueError("Unexpected FAIR output workbook count")
        _write_operator_comments(books[0], operator_comments, selected)
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(pdf, "drawing_BALLOONED.pdf")
            for book in books:
                archive.write(book, book.name)
            archive.writestr("review.json", json.dumps({
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "fair_engine": verify_fair_engine(),
                "rows": [{**asdict(c), "operator_comment": note}
                         for c, note in zip(selected, operator_comments)],
                "status": "operator-selected; inspection actuals not generated"
            }, default=str, indent=2))
    return output.getvalue()


def cam(data):
    from ezcam.core import Setup, Tool, plan_facing
    from ezcam.post import export_plan_json, review_gcode
    from .kernel import preview
    model = data["model"]
    result = preview(model)
    properties = result.get("properties")
    if not properties or properties["solids"] != 1:
        raise ValueError("Create one solid CAD part before planning")
    width, height, depth = properties["bounds"]
    setup = Setup(**data["setup"])
    tool = Tool(**data["tool"])
    if setup.width_mm < width or setup.height_mm < height:
        raise ValueError("Stock must contain the CAD part's XY bounds")
    digest = hashlib.sha256(json.dumps(model, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan = plan_facing(setup, tool, digest)
    return {"bounds_mm": [width, height, depth], "model_sha256": digest,
            "moves": [asdict(m) for m in plan.moves], "passes": plan.passes,
            "review_text": review_gcode(plan), "plan_json": export_plan_json(plan),
            "scope": "Facing preview; no fixture, holder or machine verification"}
