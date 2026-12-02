"""Exercise actual imperial input and exact kernel dimensions in the browser."""
import subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18765','--no-browser'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18765/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':900})
        page.goto(url)
        assert page.evaluate('lengthUnit()')=='in'
        for raw,mm in [('1.25',31.75),('1/4',6.35),('1 3/8',34.925),('25.4 mm',25.4),('2 in',50.8)]:
            assert abs(page.evaluate('(s)=>parseLength(s)',raw)-mm)<1e-9
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('2')
        page.locator('#f_h').fill('1 1/2')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/4')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.75*25.4**3)<1e-5
        assert 'in³' in page.locator('#vol').inner_text()
        assert page.locator('#bounds').inner_text().endswith('in')
        browser.close()
finally:
    server.terminate();server.wait(timeout=10)
