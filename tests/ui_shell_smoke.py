"""Real browser qualification of the shared CAD shell, with screenshot receipts."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "ui-shell"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 18776
URL = f"http://127.0.0.1:{PORT}"
MODEL = {"version": 1, "units": "in", "features": [
    dict(id="s", type="sketch", kind="rectangle", plane="XY", offset=0, x=0, y=0, w=76.2, h=50.8),
    dict(id="e", type="extrude", sketch="s", distance=12.7, operation="join"),
    dict(id="h", type="hole", x=15, y=10, plane="XY", offset=12.7, diameter=6.35, depth=12.7,
         hole_kind="plain", head_diameter=6.35, head_depth=1, included_angle=90),
]}
server = subprocess.Popen([sys.executable, "-m", "ezcad", "--port", str(PORT), "--no-browser"],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(250):
        try:
            urllib.request.urlopen(URL, timeout=.2).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError("Local CAD server failed to start")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height in [(1024, 768), (1920, 1080)]:
            page = browser.new_page(viewport={"width": width, "height": height}, accept_downloads=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(URL)
            assert page.evaluate("(m)=>commit(m,null)", MODEL)
            original = page.evaluate("JSON.stringify(model)")
            prefix = f"{width}x{height}"
            def shot(name):
                page.screenshot(path=str(OUT / f"{prefix}-{name}.png"), animations="disabled")
            def check_workspace(root):
                expect(page.locator("body > header")).to_be_visible()
                expect(page.locator("body > .ez-quickbar")).to_be_visible()
                expect(page.locator("body > .ez-tabbar")).to_be_visible()
                expect(page.locator("body > .main")).to_be_hidden()
                expect(root.locator(".main > .panel")).to_have_count(2)
                expect(root.locator(".main > .viewport")).to_be_visible()
                expect(root.locator(".status")).to_be_visible()
                ribbon = root.locator(".cad-ribbon")
                assert ribbon.bounding_box()["height"] <= 78
                assert root.locator(".viewport").bounding_box()["height"] >= height * .60
                assert root.evaluate("(e)=>getComputedStyle(e).position") != "fixed"
                assert page.evaluate("JSON.stringify(model)") == original
                expect(page.locator("#ez_document_tabs [aria-selected=true]")).to_have_count(1)
            for category, name in [("solid", "model"), ("sketch", "sketch"),
                                   ("assembly", "assembly"), ("fabricate", "sheet-metal"),
                                   ("generation", "generator")]:
                page.locator(f'[data-cad-tab="{category}"]').click()
                shot(name)
            page.get_by_role("button", name="Drawing sheet editor", exact=True).click()
            root = page.locator("#ez-drawing-editor")
            paper = root.locator("svg[viewBox='0 0 11 8.5']")
            paper.wait_for()
            check_workspace(root)
            expect(root.locator("[data-drawing-node^='view:']")).not_to_have_count(0)
            page.locator("#ez_menu_file").click()
            expect(page.get_by_role("menuitem", name="Save drawing setup")).to_be_visible()
            page.keyboard.press("Escape")
            box = paper.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.wheel(0, -120)
            page.wait_for_function("(w)=>document.querySelector('#ez-drawing-editor .workspace-stage svg').getBoundingClientRect().width>w", arg=box["width"])
            page.locator("#qa_fit").click()
            expect(root.get_by_role("combobox", name="Drawing scale")).to_be_visible()
            shot("drawing")
            with page.expect_download():
                page.keyboard.press("Control+s")
            page.keyboard.press("Control+w")
            expect(root).to_have_count(0)
            expect(page.locator("body > .main")).to_be_visible()
            for category, command, name in [("fair", "wb_fair", "fair"),
                                             ("cam", "wb_cam", "cam"),
                                             ("fea", "wb_fea", "fea")]:
                page.locator(f'[data-cad-tab="{category}"]').click()
                page.locator("#"+command).click()
                root = page.locator("#ez-integrated-workbench")
                expect(root).to_be_visible()
                check_workspace(root)
                expect(root.locator(".cad-ribbon .tool").first).to_be_visible()
                shot(name)
                page.keyboard.press("Control+w")
                expect(root).to_have_count(0)
                expect(page.locator("body > .main")).to_be_visible()
                assert page.evaluate("JSON.stringify(model)") == original
            assert not errors, errors
            page.close()
        browser.close()
finally:
    server.terminate()
    try:
        server.wait(timeout=10)
    except subprocess.TimeoutExpired:
        server.kill()
