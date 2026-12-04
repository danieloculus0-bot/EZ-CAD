"""Browser regression for part-workspace polish against the real local server:
document units indicator and switching, Delete key, named exports, toolbar
icons and actionable feature errors."""
import subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

PORT = 18773
server = subprocess.Popen([sys.executable, '-m', 'ezcad', '--port', str(PORT), '--no-browser'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def settle(page):
    page.wait_for_function("!document.querySelector('#status').textContent.startsWith('Regenerating')")
    page.wait_for_timeout(100)


def status(page):
    return page.locator('#status').inner_text()


try:
    url = f'http://127.0.0.1:{PORT}/'
    for _ in range(200):
        try:
            urllib.request.urlopen(url, timeout=.3).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
        context.grant_permissions(['clipboard-read', 'clipboard-write'])
        page = context.new_page()
        errors, dialogs = [], []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'status of 400' not in m.text else None)
        answer = {'accept': True}
        page.on('dialog', lambda d: (dialogs.append(d.message), d.accept() if answer['accept'] else d.dismiss()))
        page.goto(url)
        page.wait_for_timeout(500)

        # Every ribbon icon has geometry (Scale previously rendered d="undefined").
        assert page.evaluate("[...document.querySelectorAll('svg path')].every(p=>p.getAttribute('d')&&!p.getAttribute('d').includes('undefined'))")

        # Units indicator reflects the inch default instead of a fixed "MM" label.
        assert page.locator('#units_toggle').inner_text() == 'IN'

        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-tool=rectangle]').click()
        assert page.locator('#units_toggle').is_disabled(), 'units must not change mid-edit'
        page.locator('#f_w').fill('4')
        page.locator('#f_h').fill('2')
        page.locator('#finish_sketch').click()
        settle(page)
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/2')
        page.locator('#apply').click()
        settle(page)
        volume = page.evaluate('mesh.properties.volume')
        assert abs(volume - 4 * 25.4 ** 3) < 1e-6

        # Switching units changes display only, and is undoable.
        page.locator('#units_toggle').click()
        settle(page)
        assert page.locator('#units_toggle').inner_text() == 'MM'
        assert page.evaluate('model.units') == 'mm'
        assert abs(page.evaluate('mesh.properties.volume') - volume) < 1e-9
        assert page.locator('#bounds').inner_text() == '101.6 × 50.8 × 12.7 mm'
        page.keyboard.press('Control+z')
        settle(page)
        assert page.locator('#units_toggle').inner_text() == 'IN'

        # Unitless lengths inside equations would change meaning: refuse.
        page.evaluate("""model.parameters={W:{feature:model.features[0].id,field:'w',expression:''},
            D:{feature:model.features[1].id,field:'distance',expression:'W/8 + 0.25'}}""")
        page.locator('#units_toggle').click()
        page.wait_for_function("document.querySelector('#status').textContent.includes('unitless')")
        assert page.evaluate('model.units') == 'in', status(page)
        page.evaluate("model.parameters.D.expression='W/8 + 0.25 in'")
        page.locator('#units_toggle').click()
        page.wait_for_function("document.querySelector('#status').textContent.startsWith('Document units')")
        assert page.evaluate('model.units') == 'mm', status(page)
        page.keyboard.press('Control+z')
        settle(page)
        page.evaluate('delete model.parameters')

        # Actionable error for an impossible fillet; the model is preserved.
        page.locator('[data-feature=fillet]').click()
        page.locator('#f_size').fill('3')
        page.locator('#apply').click()
        settle(page)
        assert 'Fillet radius 3 in' in status(page) and 'BRep_API' not in status(page), status(page)
        assert page.evaluate("model.features.map(f=>f.type).join()") == 'sketch,extrude'
        page.keyboard.press('Escape')

        # Delete key: ignored while typing, cancellable, names dependents.
        page.locator('#tree .node').nth(1).click()
        page.locator('#edit').click()
        page.locator('#f_distance').press('Delete')
        assert page.evaluate('model.features.length') == 2
        page.keyboard.press('Escape')
        page.locator('#tree .node').first.click()
        answer['accept'] = False
        page.keyboard.press('Delete')
        assert 'Extrude' in dialogs[-1] and 'depend' in dialogs[-1], dialogs[-1]
        assert page.evaluate('model.features.length') == 2
        answer['accept'] = True
        page.locator('#tree .node').nth(1).click()
        page.keyboard.press('Delete')
        settle(page)
        assert page.evaluate("model.features.map(f=>f.type).join()") == 'sketch'
        page.keyboard.press('Control+z')
        settle(page)
        assert page.evaluate("model.features.map(f=>f.type).join()") == 'sketch,extrude'

        # Exports are named after the document.
        page.evaluate("documentName='Mount Bracket.ezcad'")
        with page.expect_download() as download:
            page.evaluate("output('STEP')")
        assert download.value.suggested_filename == 'Mount_Bracket.step', download.value.suggested_filename

        # Holes default to Part surface + blind depth (Inventor/SolidWorks
        # convention); Through All is one choice away and follows thickness edits.
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-work=hole]').click()
        assert page.locator('#f_start').input_value() == 'surface'
        assert page.locator('#f_extent').input_value() == 'distance'
        assert not page.locator('#f_offset').is_visible() and page.locator('#f_depth').is_visible()
        page.locator('#f_extent').select_option('through_all')
        assert not page.locator('#f_depth').is_visible()
        page.locator('#f_x').fill('-1.5')
        page.locator('#f_diameter').fill('1/4')
        page.locator('#apply').click()
        settle(page)
        drill = 3.141592653589793 * 0.125 ** 2
        assert abs(page.evaluate('mesh.properties.volume') / 25.4 ** 3 - (4 - drill * 0.5)) < 1e-9
        page.evaluate("edit(model.features.find(f=>f.type==='extrude'))")
        page.locator('#f_distance').fill('1')
        page.locator('#apply').click()
        settle(page)
        assert abs(page.evaluate('mesh.properties.volume') / 25.4 ** 3 - (8 - drill)) < 1e-9, status(page)
        page.evaluate("edit(model.features.find(f=>f.type==='hole'))")
        page.locator('#f_extent').select_option('distance')
        assert page.locator('#f_depth').is_visible()
        page.keyboard.press('Escape')

        # Selecting a hole shows its callout from native geometry; Copy works.
        page.locator('#tree .node').nth(2).click()
        assert page.locator('#hole_callout code').all_inner_texts() == ['Ø.250 THRU']
        page.evaluate("edit(model.features.find(f=>f.type==='hole'))")
        assert not page.locator('#f_head_diameter').is_visible() and not page.locator('#f_pitch').is_visible()
        # Clearance picker for drilled holes; typing a standard size selects it.
        page.wait_for_selector('#f_clearance')
        assert page.locator('#f_clearance').input_value() == ''
        page.locator('#f_clearance').select_option('1/4 normal')
        assert page.locator('#f_diameter').input_value() == '0.281'
        page.locator('#f_diameter').fill('.266')
        assert page.locator('#f_clearance').input_value() == '1/4 close'
        page.locator('#f_hole_kind').select_option('counterbore')
        assert page.locator('#f_clearance').is_visible() and page.locator('#f_head_depth').is_visible()
        # Socket head preset fills drill, counterbore diameter and depth.
        page.wait_for_selector('#f_screw_head')
        page.locator('#f_screw_head').select_option('1/4 SHCS')
        assert [page.locator('#'+i).input_value() for i in ('f_diameter', 'f_head_diameter', 'f_head_depth')] == ['0.281', '0.4375', '0.25']
        assert page.locator('#f_clearance').input_value() == '1/4 normal'
        page.locator('#f_hole_kind').select_option('countersink')
        assert page.locator('label[for=f_screw_head]').inner_text() == 'Flat head cap screw'
        page.locator('#f_screw_head').select_option('#10 FHCS')
        assert [page.locator('#'+i).input_value() for i in ('f_diameter', 'f_head_diameter', 'f_included_angle')] == ['0.221', '0.411', '82']
        page.locator('#f_hole_kind').select_option('tapped')
        assert not page.locator('#f_clearance').is_visible()
        # Thread picker: one choice fills major diameter, pitch and tap drill.
        page.wait_for_selector('#f_thread')
        assert page.locator('#f_thread').input_value() == '1/4-20 UNC'
        page.locator('#f_thread').select_option('#10-32 UNF')
        assert [page.locator('#'+i).input_value() for i in ('f_major_diameter', 'f_pitch', 'f_diameter')] == ['0.19', '0.03125', '0.159']
        page.locator('#f_thread').select_option('1/4-20 UNC')
        assert page.locator('#f_diameter').input_value() == '0.201'
        assert not page.locator('#f_head_diameter').is_visible()
        page.locator('#apply').click()
        settle(page)
        page.locator('[data-work=linear_pattern]').click()
        page.locator('#f_count').fill('2')
        page.locator('#f_spacing').fill('3')
        page.locator('#apply').click()
        settle(page)
        page.locator('#tree .node').nth(2).click()
        assert page.locator('#hole_callout code').all_inner_texts() == ['2X 1/4-20 UNC-2B THRU']
        page.locator('#copy_callout').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Hole callout copied'")
        assert page.evaluate('navigator.clipboard.readText()') == '2X 1/4-20 UNC-2B THRU'

        assert not errors, errors
        browser.close()
    print('polish smoke passed')
finally:
    server.terminate()
    server.wait(timeout=10)
