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
        page.locator('#new_sketch').click()
        page.locator('#new_plane_offset').fill('10')
        page.locator('[data-plane="XZ"]').click()
        assert page.locator('#finish_sketch').is_disabled()
        page.locator('[data-profile="rectangle"]').click()
        assert page.locator('#f_plane').input_value()=='XZ'
        assert page.locator('#f_offset').input_value()=='10'
        page.locator('#f_w').fill('20');page.locator('#f_h').fill('10')
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-feature="extrude"]').click();apply()
        assert abs(volume()-2000)<.02
        page.get_by_text('Sketch 1',exact=True).dblclick()
        box=page.locator('#canvas').bounding_box()
        corner=page.evaluate('sketchProject([10,5])');target=page.evaluate('sketchProject([15,5])')
        page.mouse.move(box['x']+corner[0],box['y']+corner[1]);page.mouse.down();page.mouse.move(box['x']+target[0],box['y']+target[1],steps=5);page.mouse.up()
        assert abs(float(page.locator('#f_w').input_value())-30)<.3
        page.locator('#finish_sketch').click();ready();assert abs(volume()-3000)<60
        page.on('dialog',lambda d:d.accept());page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane="XY"]').click();page.locator('[data-profile="polygon"]').click()
        for pt in [[0,0],[20,.5],[20.5,10],[.5,10.5],[.2,.2]]:
            x,y=page.evaluate('(p)=>sketchProject(p)',pt);page.mouse.click(box['x']+x,box['y']+y)
        pts=json.loads(page.locator('#f_points').input_value());assert len(pts)==4,pts
        assert pts[0][1]==pts[1][1] and pts[1][0]==pts[2][0] and pts[2][1]==pts[3][1],pts
        # Pick actual edges and vertices without adding or dragging sketch points.
        def pick_relation(index, vertex=False):
            x,y=page.evaluate("""([i,vertex])=>{
                const a=draft.points[i],b=draft.points[(i+1)%draft.points.length];
                return sketchProject(vertex?a:[(a[0]+b[0])/2,(a[1]+b[1])/2]);
            }""",[index,vertex])
            bounds=page.locator('#canvas').bounding_box()
            page.mouse.click(bounds['x']+x,bounds['y']+y)
        def solved(count):
            page.wait_for_function("(n)=>draft.constraints?.length===n && document.querySelector('#status').textContent==='Sketch relations solved'",arg=count,timeout=15000)
        page.locator('#rel_pick').click()
        page.locator('#rel_type').select_option('fixed')
        pick_relation(0,True)
        assert page.locator('#rel_i').input_value()=='0'
        assert json.loads(page.locator('#f_points').input_value())==pts
        page.locator('#rel_add').click();solved(1)
        page.locator('#rel_type').select_option('parallel')
        pick_relation(0);pick_relation(2)
        assert page.locator('#rel_i').input_value()=='0'
        assert page.locator('#rel_j').input_value()=='2'
        page.locator('#rel_add').click();solved(2)
        page.locator('#rel_type').select_option('length')
        pick_relation(0)
        page.locator('#rel_length').fill('20 mm')
        page.locator('#rel_add').click();solved(3)
        assert page.evaluate('Math.abs(Math.hypot(draft.points[1][0]-draft.points[0][0],draft.points[1][1]-draft.points[0][1])-20)<1e-6')
        page.locator('#rel_pick').click()
        assert page.locator('#rel_pick').get_attribute('aria-pressed')=='false'
        page.locator('#finish_sketch').click();ready()
        assert page.evaluate("model.features[0].constraints.length") == 3
        page.locator('[data-feature="extrude"]').click();apply();assert volume()>1900
        assert not errors,errors
        print('PASS: new sketch, plane offset, unconstrained extrusion, drag regeneration, soft snap and closure')
finally:
    server.terminate();server.wait(timeout=10)
