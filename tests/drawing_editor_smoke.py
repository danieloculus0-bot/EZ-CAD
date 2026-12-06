"""Targeted browser regression; run after installing Playwright + Chromium."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 18771
URL = f'http://127.0.0.1:{PORT}/'
server = subprocess.Popen([sys.executable, '-m', 'ezcad', '--port', str(PORT), '--no-browser'],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(200):
        try:
            urllib.request.urlopen(URL, timeout=.2).close()
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError('Local CAD server did not start')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width':1440,'height':900}, accept_downloads=True)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(URL)
        page.evaluate("""async () => {
            const a = 'synthetic-sketch';
            const ok = await commit({version:1,units:'in',features:[
                {id:a,type:'sketch',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:25.4,h:12.7},
                {id:'synthetic-extrude',type:'extrude',sketch:a,distance:6.35,operation:'join'}
            ]},null);
            if(!ok)throw Error('Synthetic part failed to rebuild');
        }""")
        original = page.evaluate('JSON.stringify(model)')
        page.get_by_role('button',name='Drawing sheet editor').click()
        editor = page.locator('#ez-drawing-editor')
        editor.locator('svg[viewBox="0 0 11 8.5"]').wait_for()
        scale = editor.get_by_role('combobox',name='Drawing scale')
        with page.expect_response(lambda r: '/api/drawing' in r.url and r.request.method=='POST') as event:
            scale.select_option('1')
        assert event.value.ok
        page.wait_for_function("""() => {
            const lines=[...document.querySelectorAll('#ez-drawing-editor polyline[data-view="FRONT"]')];
            const xs=lines.flatMap(l=>l.getAttribute('points').split(' ').map(p=>Number(p.split(',')[0])));
            return xs.length && Math.abs(Math.max(...xs)-Math.min(...xs)-1)<.00001;
        }""")
        mode = editor.get_by_role('combobox',name='Drawing display mode')
        assert mode.input_value() == 'visible'
        with page.expect_response(lambda r: '/api/drawing' in r.url and r.request.method=='POST') as event:
            mode.select_option('hidden')
        assert event.value.ok
        editor.locator('polyline[data-edge="hidden"][stroke-dasharray]').first.wait_for()
        drawing = event.value.json()
        frame = drawing['view_frames']['FRONT']
        targets = [t for t in drawing['point_targets'] if t['view']=='FRONT' and t['kind']=='midpoint']
        target = min(targets, key=lambda t: abs((frame['origin'][1]-t['point'][1])/frame['scale']-.125))
        section_offset = round((frame['origin'][1]-target['point'][1])/frame['scale'],6)
        assert abs(section_offset-.125)<1e-5
        editor.get_by_role('button',name='Section A-A',exact=True).click()
        editor.get_by_role('combobox',name='Section direction').select_option('TOP')
        assert editor.get_by_role('checkbox',name='Snap section line to geometry').is_checked()
        # Click several screen pixels from the exact native midpoint, not a numeric coordinate.
        x,y = editor.locator('svg[viewBox="0 0 11 8.5"]').evaluate(
            '(svg,p)=>{const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());return [q.x,q.y]}',target['point'])
        page.mouse.move(x,y+3)
        editor.locator('[data-auxiliary-overlay=section] circle').wait_for()
        with page.expect_response(lambda r: '/api/drawing' in r.url and r.request.method=='POST') as snapped:
            page.mouse.click(x,y+3)
        assert snapped.value.ok
        assert snapped.value.json()['section']=={'view':'TOP','offset_in':section_offset}
        editor.locator('[data-section-hatch]').first.wait_for()
        assert editor.locator('[data-cutting-arrowhead]').count() == 2
        add = editor.get_by_role('button',name='Add dimension',exact=True)
        add.click()
        form = editor.locator('[data-dimension-editor]')
        form.locator('[name=axis]').select_option('X')
        form.locator('[name=tolerance]').select_option('bilateral')
        form.locator('[name=plus]').fill('0.005')
        form.locator('[name=minus]').fill('0.002')
        form.get_by_role('button',name='Apply dimension').click()
        dim = editor.locator('g[data-dimension]')
        dim.wait_for()
        assert dim.locator('text').text_content() == '1.000 +0.005/-0.002'
        dim_id = dim.get_attribute('data-dimension')
        dim.locator('text').click(button='right')
        editor.get_by_role('button',name='Edit dimension',exact=True).click()
        form.locator('[name=precision]').select_option('4')
        form.locator('[name=tolerance]').select_option('symmetric')
        form.locator('[name=plus]').fill('0.003')
        form.get_by_role('button',name='Apply dimension').click()
        page.wait_for_function(
            """() => document.querySelector('g[data-dimension] text')?.textContent === '1.0000 ±0.0030'""")
        assert dim.get_attribute('data-dimension') == dim_id
        with page.expect_download() as event:
            editor.get_by_role('button',name='Export SVG',exact=True).click()
        download = event.value
        assert download.suggested_filename == 'drawing-ansi-a.svg'
        root = ET.parse(download.path()).getroot()
        ns = '{http://www.w3.org/2000/svg}'
        assert any(e.get('data-dimension') == dim_id for e in root.findall(ns+'g'))
        assert any(e.get('data-edge') == 'hidden' and e.get('stroke-dasharray') for e in root.findall(ns+'polyline'))
        with page.expect_download() as event:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        setup = event.value
        data = json.loads(Path(setup.path()).read_text(encoding='utf-8'))
        assert data['scale'] == 1
        assert data['display_mode'] == 'hidden'
        assert data['section'] == {'view':'TOP','offset_in':.125}
        assert data['dimensions'][0]['plus'] == .003
        assert 'nominal_in' not in data['dimensions'][0]
        dim.locator('text').click(button='right')
        editor.get_by_role('button',name='Delete dimension',exact=True).click()
        dim.wait_for(state='detached')
        with page.expect_response(lambda r: '/api/drawing' in r.url and r.request.method=='POST') as event:
            mode.select_option('wireframe')
        assert event.value.ok
        editor.locator('polyline[data-edge="wireframe"]').first.wait_for()
        editor.locator('input[type=file][accept=".json,application/json"]').set_input_files(str(setup.path()))
        dim.wait_for()
        assert dim.get_attribute('data-dimension') == dim_id
        assert dim.locator('text').text_content() == '1.0000 ±0.0030'
        assert mode.input_value() == 'hidden'
        assert editor.locator('[data-section-hatch]').count() > 0
        assert page.evaluate('JSON.stringify(model)') == original
        assert not errors, errors
        browser.close()
        print('PASS: ANSI A part, dimension create/edit/delete, explicit SVG/setup roundtrip, unchanged native model')
finally:
    server.terminate()
    server.wait(timeout=10)
