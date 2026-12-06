"""Exercise continuous Line + tangent drag on the native browser canvas."""
import subprocess, sys, time, urllib.request, math
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18769','--no-browser'],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18769/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError: time.sleep(.1)
    else: raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch(args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':900})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        page.evaluate("model.units='mm'")
        page.locator('[data-cad-tab=all]').click()
        page.locator('#new_sketch').click()
        page.locator('[data-plane="XY"]').click()
        page.locator('#multi_entity_start').click()
        def screen(pt):
            box=page.locator('#canvas').bounding_box()
            x,y=page.evaluate('(p)=>sketchProject(p)',pt)
            return box['x']+x,box['y']+y
        page.mouse.click(*screen([0,0]))
        page.mouse.click(*screen([20,0]))
        page.mouse.move(*screen([20,0]));page.mouse.down()
        page.mouse.move(*screen([30,10]),steps=10);page.mouse.up()
        page.mouse.click(*screen([0,10]))
        page.mouse.click(*screen([0,0]))
        entities=page.evaluate('draft.region_entities')
        assert len(entities)==4,entities
        assert 'arc' in entities[1],entities
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===1",timeout=20000)
        page.locator('[data-feature="extrude"]').click()
        # Single closed region: no second selection click.
        assert page.locator('#extrude_region_summary').inner_text()=='1 of 1 profiles selected'
        assert page.evaluate('draft.region_ids.length')==1
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        assert page.evaluate('mesh.properties.volume')>0

        # Independent Imperial two-region spacer; fixture sets up only the sketch.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'spacer',name:'Spacer profiles',type:'sketch',kind:'regions',plane:'XY',offset:0,
             regions:[{id:'left',outer:[[0,0],[25.4,0],[25.4,25.4],[0,25.4]],holes:[]},
                      {id:'right',outer:[[50.8,0],[76.2,0],[76.2,25.4],[50.8,25.4]],holes:[]}]}
        ]},'spacer')""")
        page.wait_for_function("!draft && model.features.length===1 && model.features[0].id==='spacer'")
        page.locator('[data-feature="extrude"]').click()
        summary=page.locator('#extrude_region_summary')
        assert summary.inner_text()=='0 of 2 profiles selected'
        left=page.locator('[data-region-id="left"]')
        right=page.locator('[data-region-id="right"]')
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        def model_screen(point):
            box=page.locator('#canvas').bounding_box()
            x,y=page.evaluate('(p)=>project(p).slice(0,2)',point)
            return box['x']+x,box['y']+y
        # Actual model viewport selection, not the Properties SVG.
        page.mouse.move(*model_screen([12.7,12.7,0]))
        page.mouse.click(*model_screen([12.7,12.7,0]))
        assert summary.inner_text()=='1 of 2 profiles selected'
        assert page.evaluate('draft.region_ids')==['left']
        assert page.locator('#form input[type=checkbox][value=left]').is_checked()
        checkbox=page.locator('#form input[type=checkbox][value=right]')
        checkbox.focus();checkbox.press('Space')
        assert summary.inner_text()=='2 of 2 profiles selected'
        page.mouse.click(*model_screen([63.5,12.7,0]))
        assert page.evaluate('draft.region_ids')==['left']
        left.click()
        assert summary.inner_text()=='0 of 2 profiles selected'
        # Empty viewport space must not select anything.
        page.mouse.click(*model_screen([38.1,12.7,0]))
        assert summary.inner_text()=='0 of 2 profiles selected'
        page.locator('#apply').click()
        assert page.evaluate('!!draft && model.features.length===1')
        left.click();right.click()
        page.locator('#f_distance').fill('0.5')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        assert page.evaluate('model.features[1].region_ids')==['left','right']
        assert abs(page.evaluate('mesh.properties.volume')/25.4**3-1)<1e-6

        # A ring with a hole and a separate island inside it: the hole is
        # empty space, and clicking the island does not toggle the ring.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'ring',name:'Ring and island',type:'sketch',kind:'regions',plane:'XY',offset:0,
             regions:[{id:'ring',outer:{circle:[0,0,25.4]},holes:[{circle:[0,0,15.24]}]},
                      {id:'island',outer:{circle:[0,0,5.08]},holes:[]}]}
        ]},'ring')""")
        page.wait_for_function("!draft && model.features.length===1 && model.features[0].id==='ring'")
        page.locator('[data-feature="extrude"]').click()
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        page.mouse.click(*model_screen([10,0,0]))
        assert page.evaluate('draft.region_ids')==[]
        page.mouse.click(*model_screen([0,0,0]))
        assert page.evaluate('draft.region_ids')==['island']
        page.mouse.click(*model_screen([20,0,0]))
        assert page.evaluate('draft.region_ids')==['ring','island']
        page.locator('[data-view=front]').click()
        page.mouse.click(*model_screen([20,0,0]))
        assert page.evaluate('draft.region_ids')==['ring','island']
        page.locator('#cancel').click()
        assert page.evaluate('!draft && model.features.length===1')
        assert not errors,errors
        print('PASS graphical line, tangent drag, closed region and extrusion')
finally:
    server.terminate();server.wait(timeout=10)
