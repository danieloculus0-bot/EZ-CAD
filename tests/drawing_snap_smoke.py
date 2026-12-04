"""Real-browser smoke for native snap dimensions; synthetic geometry only."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
PORT=18772
URL=f'http://127.0.0.1:{PORT}'
model={'version':1,'units':'in','features':[
    dict(id='s',type='sketch',kind='rectangle',plane='XY',offset=0,x=0,y=0,w=25.4,h=12.7),
    dict(id='e',type='extrude',sketch='s',distance=6.35,operation='join'),
    dict(id='h',type='hole',x=0,y=0,offset=6.35,diameter=4,depth=3,hole_kind='plain',
         head_diameter=4,head_depth=1,included_angle=90)]}
server=subprocess.Popen([sys.executable,'-m','ezcad','--port',str(PORT),'--no-browser'],
                        cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(200):
        try:
            urllib.request.urlopen(URL,timeout=.2).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError('CAD server did not start')
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(URL)
        assert page.evaluate('(m)=>commit(m,null)',model)
        original=page.evaluate('JSON.stringify(model)')
        page.get_by_role('button',name='Drawing sheet editor').click()
        editor=page.locator('#ez-drawing-editor')
        svg=editor.locator('svg[viewBox="0 0 11 8.5"]')
        svg.wait_for()
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as ev:
            editor.get_by_role('combobox',name='Drawing scale').select_option('1')
        assert ev.value.ok
        data=ev.value.json()
        page.wait_for_function("""() => !document.querySelector('#ez-drawing-editor [role=status]')?.textContent.includes('Regenerating')""")
        def click(point):
            x,y=svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',point)
            page.mouse.move(x,y)
            page.mouse.click(x,y)
        answers=[]
        def dialog(d):
            if not answers:
                errors.append('Unexpected dialog: '+d.message)
                d.dismiss()
            else:
                d.accept(answers.pop(0))
        page.on('dialog',dialog)
        editor.get_by_role('button',name='Hole diameter',exact=True).click()
        overlay=editor.locator('[data-snap-overlay]')
        overlay.wait_for()
        page.keyboard.press('Escape')
        overlay.wait_for(state='detached')
        assert not editor.locator('[data-hole-dimension]').count()
        editor.get_by_role('button',name='Hole diameter',exact=True).click()
        hole=data['snap_targets'][0]
        answers.extend(['3','.005,.002'])
        click([hole['center'][0]+hole['radius'],hole['center'][1]])
        click([4,1.1])
        editor.locator('[data-hole-dimension]').wait_for()
        assert editor.locator('[data-diameter-label]').text_content()=='Ø0.157 +0.005/-0.002'
        endpoint=next(r for r in data['point_targets'] if r['view']=='TOP' and r['t']==0 and
                      abs(r['edge'][1][0]-r['edge'][0][0]-25.4)<1e-6)
        midpoint=next(r for r in data['point_targets'] if r['view']=='TOP' and r['edge']==endpoint['edge'] and r['t']==.5)
        answers.extend(['aligned','3','.003,.003'])
        editor.get_by_role('button',name='Point dimension',exact=True).click()
        click(endpoint['point'])
        click(midpoint['point'])
        click([3,2.8])
        editor.locator('[data-point-dimension]').wait_for()
        assert editor.locator('[data-point-dimension] text').text_content()=='0.500 ±0.003'
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        saved=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert len(saved['point_dimensions'])==len(saved['hole_dimensions'])==1
        assert 'nominal_in' not in saved['point_dimensions'][0]
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export SVG',exact=True).click()
        root=ET.parse(ev.value.path()).getroot()
        assert root.find('.//*[@data-point-dimension]') is not None
        assert root.find('.//*[@data-hole-dimension]') is not None
        assert root.find('.//*[@data-snap-overlay]') is None
        assert page.evaluate('JSON.stringify(model)')==original
        assert not answers,answers
        assert not errors,errors
        browser.close()
        print('PASS: real browser rim and point snapping, Escape, physical labels, explicit setup and SVG export')
finally:
    server.terminate()
    server.wait(timeout=10)
