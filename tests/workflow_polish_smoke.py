"""Browser regression for direct-geometry workflow polish.

Run after installing Playwright + Chromium. Exercises, through the real UI:
inch-friendly sketch defaults, arithmetic length entry, live extrude
preview, select-first Fillet (no re-picking), select-face-then-sketch,
collapsible panels and document-named mesh export with quality.
"""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import trimesh
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 18773
URL = f'http://127.0.0.1:{PORT}/'
server = subprocess.Popen([sys.executable, '-m', 'ezcad', '--port', str(PORT), '--no-browser'],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
IN = 25.4
try:
    for _ in range(200):
        try:
            urllib.request.urlopen(URL, timeout=.2).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError('Local CAD server did not start')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(URL)
        idle = "() => document.querySelector('#status')?.textContent !== 'Regenerating geometry…'"

        # Sketch defaults are clean inch values, not converted millimetres.
        page.locator('#new_sketch').click()
        page.locator('[data-plane="XY"]').first.click()
        page.locator('[data-tool="rectangle"]').click()
        assert page.locator('#f_w').input_value() == '2'
        assert page.locator('#f_h').input_value() == '1.5'
        # Arithmetic entry; untouched fields keep their exact values.
        page.locator('#f_w').fill('2 + 1/2')
        page.locator('#f_w').dispatch_event('input')
        assert abs(page.evaluate('draft.w') - 2.5 * IN) < 1e-9
        assert page.evaluate('draft.h') == 1.5 * IN
        page.locator('#finish_sketch').click()

        # Live preview while the extrude form is open; nothing is committed.
        page.locator('[data-feature="extrude"]').click()
        assert abs(page.evaluate('draft.distance') - .5 * IN) < 1e-9
        page.locator('#f_distance').fill('3/4')
        page.wait_for_function("() => document.querySelector('#ez_feature_preview_note')?.textContent.startsWith('Preview: 2.8125')")
        assert page.evaluate('model.features.length') == 1
        page.locator('#apply').click()
        page.wait_for_function("() => mesh.properties && Math.abs(mesh.properties.volume - 2.5*1.5*.75*25.4**3) < 1e-3")

        # Select two top edges first, then Fillet: they are reused.
        def edge_xy(pred):
            return page.evaluate("""(pred) => {
                const b = basis(), r = c.getBoundingClientRect(), f = new Function('a', 'z', 'return ' + pred);
                for (const e of mesh.edges) { const a = e[0], z = e.at(-1);
                    if (f(a, z)) { const p = project(a, b), q = project(z, b);
                        return [r.left + (p[0] + q[0]) / 2, r.top + (p[1] + q[1]) / 2] } } }""", pred)
        a = edge_xy('a[2]>18&&z[2]>18&&Math.abs(a[1]-z[1])<1e-6&&a[1]<0')
        b = edge_xy('a[2]>18&&z[2]>18&&Math.abs(a[0]-z[0])<1e-6&&a[0]>0')
        page.mouse.click(*a)
        page.keyboard.down('Shift'); page.mouse.click(*b); page.keyboard.up('Shift')
        assert [x['kind'] for x in page.evaluate('ezSelection.picks()')] == ['edge', 'edge']
        page.locator('[data-feature="fillet"]').click()
        page.wait_for_function('draft && draft.edge_refs && draft.edge_refs.length === 2')
        assert page.locator('#f_edges').is_disabled()
        assert page.evaluate('ezSelection.picks().length') == 0
        page.locator('#f_size').fill('1/8')
        page.locator('#apply').click()
        page.wait_for_function("() => model.features.at(-1).type === 'fillet' && mesh.properties.volume < 2.8125*25.4**3 - 1")
        page.wait_for_function(idle)
        fillet = page.evaluate('model.features.at(-1)')
        assert len(fillet['edge_refs']) == 2 and abs(fillet['size'] - IN / 8) < 1e-9

        # Select the top face, then Start 2D Sketch: the sketch is on that face.
        xy = page.evaluate("""() => { const r = c.getBoundingClientRect(), b = basis();
            const f = mesh.face_meshes.find(f => f.ref.kind === 'PLANE' && f.vertices.every(v => v[2] > 19));
            const p = f.vertices.map(v => project(v, b));
            return [r.left + p.reduce((s, q) => s + q[0], 0) / p.length, r.top + p.reduce((s, q) => s + q[1], 0) / p.length] }""")
        page.mouse.click(*xy)
        page.locator('#new_sketch').click()
        page.wait_for_function("() => mode === 'sketch' && draft?.face_source && draft.sketch_face?.kind === 'PLANE'")
        page.locator('#cancel_sketch').click()
        page.wait_for_function("() => mode === 'model' && !draft")

        # Select the top face at a point, then Hole: drilled normal to that
        # face, centred where it was clicked (rounded to 0.001 in).
        xy = page.evaluate("""() => { const r = c.getBoundingClientRect(), b = basis();
            const p = project([12.7, 6.35, 19.05], b); return [r.left + p[0], r.top + p[1]] }""")
        page.mouse.click(*xy)
        page.locator('[data-work="hole"]').click()
        page.wait_for_function("() => draft?.type === 'hole' && draft.plane === 'XY' && draft.start === 'surface'")
        hole = page.evaluate('({x: draft.x / 25.4, y: draft.y / 25.4, d: draft.diameter / 25.4})')
        assert abs(hole['x'] - .5) < .03 and abs(hole['y'] - .25) < .03 and hole['d'] == .25, hole
        assert abs(round(hole['x'], 3) - hole['x']) < 1e-9
        before = page.evaluate('mesh.properties.volume')
        page.locator('#apply').click()
        page.wait_for_function("() => model.features.at(-1).type === 'hole'")
        page.wait_for_function(idle)
        removed = before - page.evaluate('mesh.properties.volume')
        assert abs(removed - 3.141592653589793 * (IN / 8) ** 2 * (IN / 2)) < 1e-3, removed

        # Panels collapse, give the viewport the space, and come back.
        before = page.locator('#canvas').bounding_box()['width']
        page.keyboard.press('Control+b')
        page.wait_for_function("() => !ezPanels.state().leftOpen")
        assert page.locator('#canvas').bounding_box()['width'] > before + 200
        page.keyboard.press('Control+b')
        page.wait_for_function("() => ezPanels.state().leftOpen")

        # Mesh export: named after the document, quality honoured, true scale.
        page.evaluate("documentName = 'Bracket rev A.ezcad'")
        page.locator('[data-cad-tab=output]').click()
        page.locator('#export').click()
        page.locator('#outquality').select_option('fine')
        for fmt in ('OBJ', 'GLB', '3MF'):
            with page.expect_download() as event:
                page.locator(f'[data-out="{fmt}"]').click()
            download = event.value
            assert download.suggested_filename == f'Bracket_rev_A.{fmt.lower()}', download.suggested_filename
        loaded = trimesh.load(download.path(), file_type='3mf', force='mesh')
        assert abs(loaded.extents.max() - 2.5 * IN) < 1e-3, loaded.extents
        assert not errors, errors
        browser.close()
        print('PASS: inch defaults, arithmetic entry, live preview, select-first fillet, face sketch, panels, named mesh export')
finally:
    server.terminate()
    server.wait(timeout=10)
