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
        frame = page.frame_locator("#ez_sheet_frame")
        page.locator("#ez_sheet_open").wait_for(state="visible")
        page.wait_for_function("!document.querySelector('#ez_sheet_open').disabled")
        frame.locator("#stepFile").set_input_files(str(source))
        page.wait_for_function("!document.querySelector('#ez_sheet_develop').disabled", timeout=30000)
        # Choose an actually visible planar face using the rendered triangles.
        child = page.frame(url=lambda u: u.endswith("/sheet-unfold"))
        hit = child.evaluate("""() => {
            const canvas=document.querySelector('#cv'), r=canvas.getBoundingClientRect();
            for(let i=tris.length-1;i>=0;i--){
                const t=tris[i];if(t.f.kind!=='plane'||t.f.area<1000)continue;
                const p=[t.pts.reduce((s,q)=>s+q[0],0)/3,t.pts.reduce((s,q)=>s+q[1],0)/3];
                const first=tris.slice().reverse().find(q=>inside(p,q));
                if(first===t && p[0]>0 && p[1]>0 && p[0]<r.width && p[1]<r.height)
                    return {x:p[0],y:p[1],index:t.f.index};
            }return null;
        }""")
        assert hit is not None, "No visible planar face"
        frame.locator("#cv").click(position={"x":hit["x"],"y":hit["y"]})
        assert "Face "+str(hit["index"]) in frame.locator("#fixedLbl").inner_text()
        assert frame.locator("#units").input_value()=="in"
        frame.locator("#units").select_option("mm")
        frame.locator("#k").fill("0.44")
        frame.locator("#k").press("Tab")
        page.locator("#ez_sheet_develop").click()
        page.wait_for_function("!document.querySelector('#ez_sheet_dxf').disabled",timeout=30000)
        assert frame.locator("#svg .cut").count()>=4
        assert frame.locator("#svg .up, #svg .down").count()==1
        assert frame.locator("#rows tr").count()==1
        with page.expect_download() as saved:
            page.locator("#ez_sheet_save").click()
        document_path=tmp/"bracket.ezflat"
        saved.value.save_as(str(document_path))
        doc=json.loads(document_path.read_text(encoding="utf-8"))
        assert doc["source"]["sha256"]==hashlib.sha256(raw).hexdigest()
        blank=doc["result"]["blank"]
        assert abs(max(blank["width"],blank["height"])-(70+math.pi/2*(3+.44*2)))<1e-6,blank
        frame.locator("#k").fill("0.5")
        frame.locator("#k").press("Tab")
        assert page.locator("#ez_sheet_dxf").is_disabled()
        assert page.locator("#ez_sheet_save").is_disabled()
        page.locator("#ez_sheet_develop").click()
        page.wait_for_function("!document.querySelector('#ez_sheet_dxf').disabled",timeout=30000)
        with page.expect_download() as dxf:
            page.locator("#ez_sheet_dxf").click()
        path=tmp/"bracket.dxf"
        dxf.value.save_as(str(path))
        d=ezdxf.readfile(path)
        assert d.units==ezdxf.units.MM
        assert len([e for e in d.modelspace() if e.dxf.layer=="CUT"])>=1
        assert len([e for e in d.modelspace() if e.dxf.layer in ("BEND_UP","BEND_DOWN")])==1
        page.once("dialog",lambda dialog:dialog.accept())
        frame.locator("#docFile").set_input_files(str(document_path))
        page.wait_for_function("!document.querySelector('#ez_sheet_save').disabled",timeout=30000)
        assert float(frame.locator("#k").input_value())==.44
        page.locator("#ez_sheet_close").click()
        assert page.evaluate("JSON.stringify(model)")==native
        assert not errors, errors
        browser.close()
        print("Standard EZ-CAD sheet workspace: import, face pick, flatten, stale-export guard, DXF, save/reopen and native-part preservation passed.")
finally:
    server.terminate()
    try:
        server.wait(timeout=10)
    except subprocess.TimeoutExpired:
        server.kill()
