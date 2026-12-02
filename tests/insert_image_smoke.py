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
        page.evaluate("model.units='mm'")  # Explicit metric regression fixture.
        from test_generation import raster
        raw=raster()
        page.on('dialog',lambda d:d.accept())
        page.locator('[data-cad-tab=sketch]').click();page.locator('#insert_image').click()
        page.locator('#ref_file').set_input_files({'name':'plate.png','mimeType':'image/png','buffer':raw});page.locator('#ref_plane').select_option('XZ');page.locator('#ref_offset').fill('5');page.locator('#ref_width').fill('100');page.locator('#ref_opacity').fill('65');page.locator('#ref_apply').click()
        page.wait_for_function("draft?.reference?.width_mm===100 && draft?.kind===null")
        page.wait_for_function('generationImages.size===1 && [...generationImages.values()][0].complete')
        assert page.evaluate('draft.reference.opacity')==.65
        assert page.evaluate('draft.plane')=='XZ'
        assert page.evaluate('draft.offset')==5
        page.locator('[data-tool=rectangle]').click()
        assert page.evaluate('draft.reference.width_mm')==100
        assert page.evaluate('draft.reference.opacity')==.65
        assert page.evaluate('draft.plane')=='XZ'
        page.locator('#finish_sketch').click();page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert page.evaluate('model.features[0].reference.source')==base64.b64encode(raw).decode()
        page.locator('#new').click();page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'");page.evaluate("model.units='mm'")
        page.locator('[data-cad-tab=sketch]').click();page.locator('#insert_image').click()
        page.locator('#ref_file').set_input_files({'name':'plate.png','mimeType':'image/png','buffer':raw});page.locator('#ref_apply').click()
        page.wait_for_function('draft?.reference?.width_mm===100 && draft?.kind===null')
        page.locator('#auto_sketch').click();page.locator('#gen_scan').click();page.locator('#gen_apply').wait_for();page.locator('#gen_apply').click()
        assert page.evaluate('draft.holes.length')==1
        assert page.evaluate('draft.reference.source')==base64.b64encode(raw).decode()
        assert not errors,errors
        print('PASS: Insert Image, manual tool transition, embedded bytes and Auto Sketch without reimport')
finally:
    server.terminate();server.wait(timeout=10)
