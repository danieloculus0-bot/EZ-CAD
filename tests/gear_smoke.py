"""Exercise workshop tools through the real local server and browser."""
import base64, json, math, os, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18765','--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18765/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path='/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':900},locale='en-US',accept_downloads=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.environ.get('EZCAD_TEST_BRIDGE')=='1':
            def backend(path,body):
                req=urllib.request.Request(url.rstrip('/')+path,data=body.encode(),headers={'Content-Type':'application/json'})
                try:r=urllib.request.urlopen(req)
                except urllib.error.HTTPError as e:r=e
                with r:return {'status':r.status,'body':base64.b64encode(r.read()).decode()}
            page.expose_function('testBackend',backend)
            bridge="<script>window.fetch=async(path,options)=>{const r=await window.testBackend(path,options.body);return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status})};</script>"
            html=(ROOT/'ezcad'/'index.html').read_text(encoding='utf-8').replace('<script>',bridge+'<script>',1).replace('<script src="/workshop.js"></script>','<script>'+(ROOT/'ezcad'/'workshop.js').read_text(encoding='utf-8')+'</script>')
            page.set_content(html)
        else:page.goto(url)
        page.evaluate("model.units='mm'")  # Existing regression fixtures explicitly use metric.
        page.locator('[data-cad-tab=all]').click()
        def ready():page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=15000)
        def apply():page.locator('#apply').click();ready()
        def volume():return float(page.locator('#vol').inner_text().split()[0].replace(',',''))
        def tool(name):page.locator('[data-work="'+name+'"]').click()
        page.locator('#gear_generator').click()
        page.locator('#g_pitch_system').select_option('module')
        page.locator('#g_pitch_size').fill('2')
        assert '48 mm' in page.locator('#gear_dims').inner_text()
        page.locator('summary',has_text='Gear pair calculator').click()
        page.locator('#gear_pair').click();page.wait_for_function("document.querySelector('#gear_pair_result').textContent.includes('72 mm')")
        page.locator('#apply').click();ready();assert volume()>13000
        page.locator('#fit').click()
        assert page.locator('#solids').inner_text()=='1'
        if os.environ.get('EZCAD_GEAR_SCREENSHOT'):page.screenshot(path=os.environ['EZCAD_GEAR_SCREENSHOT'])
        page.locator('#mechanism_tools').click();page.locator('#mech_run').click();page.wait_for_function("document.querySelector('#mech_result').textContent.includes('coupler_deg')")
        assert json.loads(page.locator('#mech_result').inner_text())['passed']
        assert not errors,errors
        print('PASS: gear generator, pair calculator, solid creation and four-bar analysis')
finally:
    server.terminate();server.wait(timeout=10)
