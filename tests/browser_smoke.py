"""Browser smoke test against the real local server."""
import subprocess, sys, time, urllib.request, math, json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18765','--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18765/'
    for _ in range(200):
        try:
            urllib.request.urlopen(url,timeout=.2).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('server did not start')
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True,locale='en-US')
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        page.locator('[data-cad-tab=all]').click()
        def ready():
            page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.locator('#sample').click();ready()
        assert page.locator('#count').inner_text()=='5'
        assert page.locator('#solids').inner_text()=='1'
        page.get_by_text('Sketch 1 · Plate',exact=True).dblclick()
        page.locator('#f_w').fill('100');page.locator('#apply').click();ready()
        assert '100' in page.locator('#bounds').inner_text()
        page.locator('#undo').click();ready()
        assert '80' in page.locator('#bounds').inner_text()
        page.locator('#export').click()
        with page.expect_download() as d:page.locator('[data-out="STEP"]').click()
        assert d.value.suggested_filename=='part.step'
        page.on('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('2');page.locator('#apply').click();ready()
        page.locator('[data-feature="sweep"]').click()
        page.locator('#f_path').fill('[[0,0,0],[0,0,20],[30,0,20]]')
        page.locator('#apply').click();ready()
        assert page.locator('#solids').inner_text()=='1'
        assert page.locator('#count').inner_text()=='2'
        def volume():
            return float(page.locator('#vol').inner_text().split()[0].replace(',',''))
        assert abs(volume()-math.pi*4*50)<0.02
        page.locator('#edit').click()
        page.locator('#f_path').fill('[[0,0,0],[0,0,30]]')
        page.locator('#apply').click();ready()
        assert abs(volume()-math.pi*4*30)<0.02
        page.locator('#undo').click();ready()
        assert abs(volume()-math.pi*4*50)<0.02
        with page.expect_download() as d:page.locator('#save').click()
        assert d.value.suggested_filename.lower().endswith('.ezpt')
        saved=json.loads(d.value.path().read_text(encoding='utf-8'))
        assert saved['format']=='EZ-CAD/part' and saved['units']=='mm'
        assert saved['version']==1 and len(saved['features'])==2
        page.locator('#file').set_input_files(str(d.value.path()));ready()
        assert abs(volume()-math.pi*4*50)<0.02
        page.locator('#new').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('10');page.locator('#apply').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('5');page.locator('#f_offset').fill('30');page.locator('#apply').click();ready()
        page.locator('[data-feature="loft"]').click();page.locator('#apply').click();ready()
        assert abs(volume()-math.pi*10*(100+50+25))<.02
        page.locator('#new').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('2');page.locator('#apply').click();ready()
        page.locator('[data-feature="path"]').click()
        page.locator('#f_path').fill('[[0,0,0],[0,0,20],[15,0,40],[30,0,45]]')
        page.locator('#f_curve').select_option('spline');page.locator('#apply').click();ready()
        page.locator('[data-feature="sweep"]').click()
        page.locator('#f_path_id').select_option(label='Path 1')
        page.locator('#apply').click();ready()
        assert 770 < volume() < 774
        # Re-open a native assembly with an embedded part and verify its save type.
        assembly={'version':1,'format':'EZ-CAD/assembly','units':'mm','features':[
            {'id':'component_1','type':'component','name':'Imported part','document':saved,
             'tx':0,'ty':0,'tz':0,'rx':0,'ry':0,'rz':0}]}
        page.locator('#file').set_input_files({'name':'test.EZasm','mimeType':'application/json','buffer':json.dumps(assembly).encode()})
        page.wait_for_function("model.features.length===1 && model.features[0].type==='component'")
        with page.expect_download() as d:page.locator('#save').click()
        assert d.value.suggested_filename=='test.EZasm'
        assert json.loads(d.value.path().read_text(encoding='utf-8'))==assembly
        assert not errors,errors
        browser.close()
        print('PASS: sketch edits, sample, sweep creation/edit/undo, native save, STEP export, no JS errors')
finally:
    server.terminate();server.wait(timeout=10)
