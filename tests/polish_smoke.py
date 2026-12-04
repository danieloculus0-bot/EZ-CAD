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
        page = browser.new_page(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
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
        settle(page)
        assert page.evaluate('model.units') == 'in' and 'unitless' in status(page), status(page)
        page.evaluate("model.parameters.D.expression='W/8 + 0.25 in'")
        page.locator('#units_toggle').click()
        settle(page)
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

        assert not errors, errors
        browser.close()
    print('polish smoke passed')
finally:
    server.terminate()
    server.wait(timeout=10)
