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
        page.locator('#form input[type=checkbox]').first.check()
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        assert page.evaluate('mesh.properties.volume')>0
        assert not errors,errors
        print('PASS graphical line, tangent drag, closed region and extrusion')
finally:
    server.terminate();server.wait(timeout=10)
