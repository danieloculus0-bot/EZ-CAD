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
        page.locator('[data-cad-tab=generation]').click()
        page.locator('#human_reconstruction').click()
        assert page.get_by_role('heading',name='Human Reconstruction · BETA').is_visible()
        page.wait_for_function("!document.querySelector('#hg_runtime').textContent.startsWith('Checking')")
        state=page.evaluate("""async()=>{const r=await fetch('/api/multiview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:'status',human:true})});return (await r.json()).human}""")
        assert isinstance(state['landmarks_ready'],bool)
        assert page.locator('#hg_run').is_enabled()==state['landmarks_ready']
        assert page.locator('#hg_photos').get_attribute('multiple') is not None
        page.locator('#hg_scope').select_option('body')
        assert isinstance(state['body_landmarks_ready'],bool)
        assert page.locator('#hg_reference_panel').is_visible()
        assert page.locator('#hg_reference').is_enabled()==state['anatomical_reference_ready']
        assert page.locator('#hg_run').is_enabled()==state['body_landmarks_ready']
        page.locator('#hg_scope').select_option('head')
        page.locator('#hg_resolution').select_option('192')
        page.locator('#hg_back').click()
        from test_generation import raster
        page.locator('[data-cad-tab=generation]').click();page.locator('#auto_sketch').click()
        page.locator('#gen_file').set_input_files({'name':'plate.png','mimeType':'image/png','buffer':raster()});page.locator('#gen_plane').select_option('XZ');page.locator('#gen_offset').fill('5');page.locator('#gen_scan').click();page.locator('#gen_apply').wait_for();page.locator('#gen_apply').click();page.locator('#finish_sketch').wait_for();assert page.evaluate('draft.holes.length')==1;assert page.evaluate('draft.plane')=='XZ';assert page.evaluate('draft.offset')==5
        page.wait_for_function('generationImages.size===1 && [...generationImages.values()][0].complete')
        if os.environ.get('EZCAD_TRACE_SCREENSHOT'):page.screenshot(path=os.environ['EZCAD_TRACE_SCREENSHOT'])
        page.locator('#finish_sketch').click();page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'");page.locator('[data-feature=extrude]').click();page.locator('#f_distance').fill('5');page.locator('#apply').click();page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'");assert abs(page.evaluate('mesh.properties.volume')-13897.5)<1e-5
        assert not errors,errors
        print('PASS: Auto Sketch tab, raster contours, inner loops, plane offset, image overlay and native extrusion')
finally:
    server.terminate();server.wait(timeout=10)
