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
        # Real browser/server hardware placement with undo. Optional downloads
        # are exercised with pinned fixture bytes in test_component_library.
        if os.environ.get('EZCAD_TEST_BRIDGE')!='1':
            part={'version':1,'features':[
                {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':30,'h':30},
                {'id':'e','type':'extrude','sketch':'s','distance':5},
                {'id':'h','type':'hole','plane':'XY','x':0,'y':0,'offset':5,'diameter':7.1374,'depth':5}]}
            model={'version':1,'units':'in','features':[
                {'id':'bottom','type':'component','name':'Bottom','document':part},
                {'id':'top','type':'component','name':'Top','document':part,'tz':5}]}
            assert page.evaluate("(m)=>commit(m,null,true)",model)
            page.locator('[data-cad-tab=assembly]').click()
            page.locator('#component_library').click()
            page.locator('#hw_catalog').get_by_text('1/4-20 UNC',exact=False).wait_for()
            assert page.locator('#hw_packs').inner_text().count('Hardware Pack')==2
            page.locator('#hw_close').click()
            page.locator('#hardware_place').click()
            page.locator('#hw_component').select_option('top')
            page.locator('#hw_review').click()
            page.locator('#hw_apply').wait_for()
            page.wait_for_function("!document.querySelector('#hw_apply').disabled")
            assert '1/4-20 UNC' in page.locator('#hw_result').inner_text()
            page.locator('#hw_apply').click();ready()
            page.wait_for_function('model.features.length===6',timeout=60000);ready()
            assert page.locator('#solids').inner_text()=='6'
            assert page.evaluate('model.features.length')==6
            page.locator('#undo').click();ready()
            assert page.evaluate('model.features.length')==2
            # Select two actually visible faces in a separated assembly.
            m=model
            m['features'][1].update(tx=40,tz=0)
            assert page.evaluate("(m)=>commit(m,null,true)",m)
            # Wait for the separated layout to regenerate before framing it.
            page.wait_for_function("mesh.properties && Math.abs(mesh.properties.bounds[0]-70)<1e-6",timeout=30000)
            page.evaluate("setView('top');fit()")
            page.locator('#assembly_constraints').click()
            page.locator('#am_moving').select_option('top')
            page.locator('#am_fixed').select_option('bottom')
            page.wait_for_function("document.querySelector('#am_kind').options.length>0")
            def pick(which,xyz):
                page.locator('#am_pick_'+which).click()
                page.wait_for_function("document.querySelector('#am_status').textContent.startsWith('Click the visible')")
                x,y=page.evaluate("(p)=>project(p).slice(0,2)",xyz)
                page.locator('#canvas').click(position={'x':x,'y':y})
                page.wait_for_function("document.querySelector('#am_status').textContent==='Select a compatible constraint.'")
                assert page.evaluate("(role)=>!!mateViewportSession.marks[role]",which)
            pick('moving',[48,0,5])
            pick('fixed',[8,0,5])
            page.locator('#am_kind').select_option('parallel')
            page.locator('#am_add').click()
            page.locator('#am_free').check()
            page.locator('#am_review').click()
            page.wait_for_function("!document.querySelector('#am_apply').disabled")
            assert '4 remaining DOF' in page.locator('#am_status').inner_text()
            page.locator('#am_apply').click();ready()
            assert page.evaluate("model.assembly_mates.length") == 1
        assert not errors,errors
        print('PASS: gear generator, pair calculator, solid creation, four-bar analysis and hardware placement')
finally:
    server.terminate();server.wait(timeout=10)
