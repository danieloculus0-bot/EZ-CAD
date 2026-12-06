"""Real browser qualification of the formed STEP sheet-metal ribbon workflow.

The only fixture is independently constructed formed STEP geometry. All tested
operator actions use the ribbon, file picker, graphical face pick, buttons and
editable controls. The native part document must not change.
"""
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import ezdxf
from playwright.sync_api import sync_playwright

import sheet_step_fixtures as F

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:18783/"
server = subprocess.Popen(
    [sys.executable, "-m", "ezcad", "--port", "18783", "--no-browser"],
    cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)

try:
    for _ in range(200):
        try:
            urllib.request.urlopen(URL, timeout=.3).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError("Server not ready")
    with tempfile.TemporaryDirectory() as td, sync_playwright() as p:
        tmp = Path(td)
        raw = F.step_bytes(F.bracket(L1=40, L2=30, R=3, t=2, W=50))
        source = tmp / "formed-bracket.step"
        source.write_bytes(raw)
        browser = p.chromium.launch(
            executable_path="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None,
            args=["--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(URL)
        native = page.evaluate("JSON.stringify(model)")
        page.locator('[data-cad-tab="fabricate"]').click()
        page.locator("#sm_step_convert").click()
        page.locator("#smstep_dialog").wait_for(state="visible")
        page.locator("#smstep_source").set_input_files(str(source))
        page.wait_for_function(
            "document.querySelector('#smstep_thickness').textContent==='2 mm' && "
            "!document.querySelector('#smstep_flatten').disabled", timeout=20000,
        )
        # Click a visible triangle through a real mouse action rather than a
        # synthetic DOM click, proving preview face IDs map back to the kernel.
        hit = page.evaluate("""() => {
            const root=document.querySelector('#smstep_preview'), ctm=root.getScreenCTM();
            for(const el of root.querySelectorAll('polygon.smstep-pick')){
                const pts=el.points;
                const p=new DOMPoint((pts[0].x+pts[1].x+pts[2].x)/3,
                                     (pts[0].y+pts[1].y+pts[2].y)/3).matrixTransform(ctm);
                if(document.elementFromPoint(p.x,p.y)===el)
                    return {x:p.x,y:p.y,id:el.getAttribute('data-face')};
            } return null;
        }""")
        assert hit is not None, "No selectable folded face visible"
        page.mouse.click(hit["x"], hit["y"])
        page.wait_for_function(
            "document.querySelector('#smstep_status').textContent.includes('Stationary face selected')",
            timeout=20000,
        )
        assert page.locator("#smstep_face").input_value() == hit["id"]
        page.locator("#smstep_k").fill("0.44")
        page.locator("#smstep_k").press("Tab")
        page.locator("#smstep_flatten").click()
        page.wait_for_function(
            "!document.querySelector('#smstep_export').disabled", timeout=20000,
        )
        assert page.locator("#smstep_preview .smstep-cut").count() >= 4
        assert page.locator("#smstep_preview .smstep-bend").count() == 1
        assert page.locator("#smstep_bends tr").count() == 1
        expected = 70 + math.pi / 2 * (3 + .44 * 2)
        # Native document download proves source identity and exact developed size.
        with page.expect_download() as saved:
            page.locator("#smstep_save").click()
        document_path = tmp / "bracket.ezflat"
        saved.value.save_as(str(document_path))
        doc = json.loads(document_path.read_text(encoding="utf-8"))
        assert doc["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
        blank = doc["result"]["blank"]
        assert abs(max(blank["width"], blank["height"]) - expected) < 1e-6, blank
        page.locator("#smstep_folded").click()
        assert page.locator("#smstep_preview polygon.smstep-pick").count() > 0
        page.locator("#smstep_flat").click()
        assert page.locator("#smstep_preview .smstep-bend").count() == 1
        # Settings edits invalidate export until development has succeeded again.
        page.locator("#smstep_k").fill("0.5")
        page.locator("#smstep_k").press("Tab")
        assert page.locator("#smstep_export").is_disabled()
        page.locator("#smstep_flatten").click()
        page.wait_for_function("!document.querySelector('#smstep_export').disabled", timeout=20000)
        with page.expect_download() as dxf:
            page.locator("#smstep_export").click()
        path = tmp / "bracket.dxf"
        dxf.value.save_as(str(path))
        d = ezdxf.readfile(path)
        assert d.units == ezdxf.units.MM
        assert len([e for e in d.modelspace() if e.dxf.layer == "CUT"]) >= 4
        assert len([e for e in d.modelspace() if e.dxf.layer in ("BEND_UP", "BEND_DOWN")]) == 1
        # Open saved document through the UI, regenerate, and confirm previous K.
        page.locator("#smstep_open").set_input_files(str(document_path))
        page.wait_for_function(
            "document.querySelector('#smstep_status').textContent.includes('reopened and regenerated')",
            timeout=20000,
        )
        assert float(page.locator("#smstep_k").input_value()) == .44
        assert not page.locator("#smstep_export").is_disabled()
        page.locator("#smstep_close").click()
        assert page.evaluate("JSON.stringify(model)") == native
        # Separate ribbon action restores the session without importing again.
        page.locator("#sm_step_folded").click()
        assert page.locator("#smstep_preview polygon.smstep-pick").count() > 0
        page.locator("#smstep_close").click()
        assert not errors, errors
        browser.close()
        print("Formed STEP sheet metal UI: import, face pick, flatten, K edit, DXF, save/reopen and source preservation passed.")
finally:
    server.terminate()
    try:
        server.wait(timeout=10)
    except subprocess.TimeoutExpired:
        server.kill()
