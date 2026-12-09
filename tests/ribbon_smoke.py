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
        # Keep the entire command area compact, even with all commands visible.
        for width, height in [(1600,950),(1440,900),(1024,768)]:
            page.set_viewport_size({'width':width,'height':height})
            page.locator('[data-cad-tab=all]').click()
            metrics=page.evaluate("""()=>{
                const ribbon=document.querySelector('.cad-ribbon');
                const buttons=[...ribbon.querySelectorAll('.tool:not([hidden])')];
                return {height:ribbon.getBoundingClientRect().height,
                        viewport:document.querySelector('.viewport').getBoundingClientRect().height,
                        tops:[...new Set(buttons.map(b=>Math.round(b.getBoundingClientRect().top)))],
                        overflow:ribbon.scrollWidth>ribbon.clientWidth};
            }""")
            assert metrics['height']<=78,metrics
            assert metrics['viewport']>=height*.62,metrics
            assert len(metrics['tops'])==1,metrics
            assert metrics['overflow'],metrics
            last=page.locator('.cad-ribbon .tool:not([hidden])').last
            last.scroll_into_view_if_needed()
            assert page.evaluate("document.querySelector('.cad-ribbon').scrollLeft")>0
            page.locator('[data-cad-tab=solid]').click()
            assert page.evaluate("document.querySelector('.cad-ribbon').scrollLeft")==0
            if width>=1440:
                assert page.evaluate("document.querySelector('.cad-ribbon').scrollWidth<=document.querySelector('.cad-ribbon').clientWidth+1"), '3D Model should fit at ordinary desktop widths'
        page.set_viewport_size({'width':1440,'height':900})
        page.evaluate("model.units='mm'")  # Explicit metric regression fixture.
        assert page.locator('[data-cad-tab=solid]').get_attribute('aria-selected')=='true'
        assert page.locator('#new_sketch').is_visible()
        assert page.locator('#new_sketch .cad-title').inner_text()=='Start 2D Sketch'
        assert page.locator('[data-feature=extrude] .cad-title').inner_text()=='Extrude'
        assert page.locator('[data-feature=fillet] .cad-title').inner_text()=='Fillet'
        assert page.locator('[data-feature=chamfer] .cad-title').inner_text()=='Chamfer'
        assert page.locator('[data-feature=chamfer]').is_hidden()
        primary=page.evaluate("()=>[...document.querySelectorAll('.cad-ribbon .tool:not([hidden])')].slice(0,5).map(b=>b.querySelector('.cad-title').textContent)")
        assert primary==['Start 2D Sketch','Extrude','Revolve','Sweep','Loft'],primary
        assert page.locator('.cad-ribbon .cad-sub').count()==0
        assert page.locator('[data-feature=extrude]').get_attribute('aria-disabled')=='true'
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        assert page.locator('[data-cad-tab=sketch]').get_attribute('aria-selected')=='true'
        assert page.locator('.cad-ribbon .tool:not([hidden])').first.get_attribute('id')=='new_sketch'
        assert page.locator('[data-tool=center_rectangle]').is_hidden()
        family=page.locator('[data-ribbon-family=rectangle]')
        assert family.locator('[data-tool=rectangle]').is_visible()
        family.locator('.cad-split-toggle').click()
        page.get_by_role('menuitemradio',name='Center Rectangle',exact=True).click()
        assert family.locator('[data-tool=center_rectangle]').is_visible()
        assert family.locator('[data-tool=rectangle]').is_hidden()
        assert page.evaluate("placementState(draft).mode==='center'")
        family.locator('.cad-split-toggle').click()
        page.get_by_role('menuitemradio',name='Corner Rectangle',exact=True).click()
        assert family.locator('[data-tool=rectangle]').is_visible()
        assert page.evaluate("placementState(draft).mode==='corner'")
        family.locator('.cad-split-toggle').click()
        page.keyboard.press('Escape')
        assert page.locator('.cad-split-menu').is_hidden()
        assert page.evaluate("mode==='sketch'")
        assert page.locator('#ribbon_sketch_dimension .cad-title').inner_text()=='Dimension'
        assert page.locator('#ribbon_sketch_dimension svg').inner_html()!=page.locator('#ribbon_project_geometry svg').inner_html()
        assert page.locator('[data-tool=rectangle] svg').inner_html()!=page.locator('[data-tool=center_rectangle] svg').inner_html()
        assert page.locator('#native_rib svg').inner_html()!=page.locator('#native_web svg').inner_html()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('80');page.locator('#f_h').fill('40');page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert page.locator('[data-cad-tab=solid]').get_attribute('aria-selected')=='true'
        page.locator('[data-feature=extrude]').click();page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        volume_text=page.locator('#vol').inner_text()
        # Check the physical value and metric unit, not optional thousands grouping.
        value,unit=volume_text.rsplit(' ',1)
        assert unit=='mm³' and math.isclose(float(value.replace(',','')),32000,rel_tol=1e-7),volume_text
        page.locator('#cad_search').fill('round');assert page.locator('[data-feature=fillet]').is_visible()
        page.locator('#cad_search').fill('nosuchtool');assert page.locator('.cad-noresults').is_visible()
        assert page.locator('[data-cad-tab=modify]').count()==0
        page.locator('[data-cad-tab=solid]').click();assert page.locator('[data-work=hole]').is_visible()
        assert page.locator('[data-feature=fillet]').is_visible() and page.locator('[data-feature=chamfer]').is_hidden()
        page.locator('[data-ribbon-family=edge-finish] .cad-split-toggle').click()
        assert page.get_by_role('menuitemradio',name='Chamfer',exact=True).is_enabled()
        page.keyboard.press('Escape')
        assert page.locator('.cad-split-menu').is_hidden()
        page.set_viewport_size({'width':1024,'height':768})
        page.locator('[data-work=hole]').click()
        page.locator('#ez_props_apply').wait_for(state='visible')
        assert not page.locator('#f_head_diameter').is_visible()
        assert not page.locator('#f_head_depth').is_visible()
        assert not page.locator('#f_included_angle').is_visible()
        assert not page.locator('#f_major_diameter').is_visible()
        assert not page.locator('#f_pitch').is_visible()
        page.locator('#f_hole_kind').select_option('counterbore')
        assert page.locator('#f_head_diameter').is_visible()
        assert page.locator('#f_head_depth').is_visible()
        assert not page.locator('#f_pitch').is_visible()
        page.locator('#f_hole_kind').select_option('countersink')
        assert page.locator('#f_included_angle').is_visible()
        assert not page.locator('#f_head_depth').is_visible()
        page.locator('#f_hole_kind').select_option('tapped')
        assert page.locator('#f_pitch').is_visible()
        assert page.locator('#f_major_diameter').is_visible()
        assert not page.locator('#f_head_diameter').is_visible()
        page.locator('#f_hole_kind').select_option('plain')
        assert not page.locator('#f_pitch').is_visible()
        assert page.locator('#ez_geometry_stats').is_hidden()
        page.locator('#ez_props_stats_toggle').click()
        assert page.locator('#ez_geometry_stats').is_visible()
        page.locator('#ez_props_stats_toggle').click()
        page.evaluate("document.querySelector('#form').scrollTop=0")
        assert page.evaluate("""()=>{
            const b=document.querySelector('#ez_props_apply').getBoundingClientRect();
            const p=document.querySelector('.panel.right').getBoundingClientRect();
            return b.height>0 && b.top>=p.top && b.bottom<=p.bottom;
        }""")
        page.locator('#f_x').fill('15')
        page.locator('#ez_props_apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert page.locator('#ez_props_actions').is_hidden()
        assert page.locator('#ez_geometry_stats').is_visible()
        assert math.isclose(page.evaluate('mesh.properties.volume'),32000-math.pi*3**2*10,rel_tol=1e-7)
        before=page.evaluate('JSON.stringify(model)')
        page.locator('[data-work=hole]').click()
        page.locator('#f_x').fill('-15')
        page.locator('#ez_props_cancel').click()
        assert page.evaluate('JSON.stringify(model)')==before
        assert page.locator('#ez_props_actions').is_hidden()
        page.set_viewport_size({'width':1440,'height':900})
        page.locator('#canvas').click(position={'x':100,'y':100})
        if os.environ.get('EZCAD_RIBBON_SCREENSHOT'):page.screenshot(path=os.environ['EZCAD_RIBBON_SCREENSHOT'])
        assert not errors,errors
        print('PASS: automatic tabs, beginner workflow, tool search, prerequisite feedback, real hole generation')
finally:
    server.terminate();server.wait(timeout=10)
