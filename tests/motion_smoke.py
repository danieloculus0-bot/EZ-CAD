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
        part={'version':1,'features':[{'id':'s','name':'Sketch','type':'sketch','kind':'rectangle','x':0,'y':0,'w':10,'h':10},{'id':'e','name':'Extrude','type':'extrude','sketch':'s','distance':10}]}
        page.locator('#component_file').set_input_files({'name':'base.ezcad','mimeType':'application/json','buffer':json.dumps(part).encode()});apply()
        page.locator('#component_file').set_input_files({'name':'arm.ezcad','mimeType':'application/json','buffer':json.dumps(part).encode()});page.locator('#f_tx').fill('20');page.locator('#joint_parent').select_option(label='base.ezcad');page.locator('#joint_kind').select_option('slider');page.locator('#joint_axis').fill('[1,0,0]');apply()
        page.locator('#drive_joint').click();page.locator('#motion_start').fill('0');page.locator('#motion_end').fill('-20');page.locator('#motion_samples').fill('5');page.locator('#motion_scan').click();page.wait_for_function("document.querySelector('#motion_result').textContent.includes('2 / 5')")
        page.locator('#motion_value').evaluate("el=>{el.value=-15;el.dispatchEvent(new Event('input'))}");page.wait_for_function("document.querySelector('#status').textContent.includes('Motion preview')")
        page.locator('#motion_apply').click();ready();assert page.evaluate("model.features[1].joint.value")==-15
        assert not errors,errors
        print('PASS: component joint, sampled collision scan, preview and committed position')
finally:
    server.terminate();server.wait(timeout=10)
