"""Browser qualification: original rib geometry fixture; actual drawing clicks."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from test_drawing_rib_benchmark import rib_bracket

ROOT=Path(__file__).resolve().parents[1]
URL='http://127.0.0.1:18773/'
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18773','--no-browser'],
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
        part=rib_bracket()
        assert page.evaluate('(m)=>commit(m,null)',part)
        original=page.evaluate('JSON.stringify(model)')
        page.get_by_role('button',name='Drawing sheet editor').click()
        editor=page.locator('#ez-drawing-editor')
        svg=editor.locator('svg[viewBox="0 0 11 8.5"]')
        svg.wait_for()
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as scaled:
            editor.get_by_label('Drawing scale').select_option('1')
        assert scaled.value.ok
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as hidden:
            editor.get_by_label('Drawing display mode').select_option('hidden')
        assert hidden.value.ok
        frame=hidden.value.json()['view_frames']['TOP']
        editor.get_by_role('button',name='Section A-A',exact=True).click()
        editor.get_by_label('Section direction').select_option('FRONT')
        # Select the native midpoint of the plate's vertical TOP-view edge.
        target=next(t for t in hidden.value.json()['point_targets'] if t['view']=='TOP' and
                    t['kind']=='midpoint' and abs(t['point'][1]-frame['origin'][1])<1e-6)
        xy=svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
        page.mouse.move(*xy)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as cut:
            page.mouse.click(*xy)
        assert cut.value.ok
        assert abs(cut.value.json()['section']['offset_in'])<1e-5
        expect(editor.locator('[data-cutting-arrowhead]')).to_have_count(2)
        expect(editor.locator('[data-section-hatch]').first).to_be_visible()
        editor.get_by_role('button',name='Add dimension',exact=True).click()
        form=editor.locator('[data-dimension-editor]')
        form.locator('[name=axis]').select_option('X')
        form.locator('[name=tolerance]').select_option('bilateral')
        form.locator('[name=plus]').fill('.005')
        form.locator('[name=minus]').fill('.002')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as authored:
            form.get_by_role('button',name='Apply dimension').click()
        assert authored.value.ok
        d=authored.value.json()['dimensions'][0]
        assert (d['nominal_text'],d['lower_text'],d['upper_text'])==('2.000','1.998','2.005')
        with page.expect_download() as downloaded:
            editor.get_by_role('button',name='Save native drawing',exact=True).click()
        saved=json.loads(Path(downloaded.value.path()).read_text(encoding='utf-8'))
        assert saved['dimensions'][0]['id']==d['id']
        assert saved['source_link']['document_id']==part['document_id']
        assert page.evaluate('JSON.stringify(model)')==original
        editor.get_by_role('button',name='Edit source model',exact=True).click()
        part['features'][0].update(w=63.5,x=31.75)
        assert page.evaluate('(m)=>commit(m,null)',part)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as revised:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert revised.value.ok
        new=revised.value.json()['dimensions'][0]
        assert new['id']==d['id']
        assert (new['nominal_text'],new['lower_text'],new['upper_text'])==('2.500','2.498','2.505')
        expect(editor.locator('[data-section-hatch]').first).to_be_visible()
        for fmt in ('SVG','PDF','DXF'):
            with page.expect_download() as ev:
                editor.get_by_role('button',name='Export '+fmt,exact=True).click()
            assert Path(ev.value.path()).stat().st_size>0
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as unsectioned:
            editor.get_by_role('button',name='Remove section',exact=True).click()
        assert unsectioned.value.ok
        data=unsectioned.value.json()
        import math
        target=next(t for t in data['point_targets'] if t['view']=='FRONT' and t['kind']=='midpoint'
                    and abs(math.dist(*t['edge'])-math.hypot(38.1,25.4))<1e-5)
        editor.get_by_role('button',name='Inclined auxiliary view',exact=True).click()
        editor.get_by_label('Inclined view scale').fill('.5')
        xy=svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
        page.mouse.move(*xy)
        expect(editor.locator('[data-inclined-overlay] polygon')).to_be_visible()
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as inclined:
            page.mouse.click(*xy)
        assert inclined.value.ok
        receipt=inclined.value.json()['inclined_view_receipts'][0]
        assert abs(receipt['selected_edge_length_in']-math.hypot(1.5,1))<1e-6
        expect(editor.locator('polyline[data-view="AUXILIARY A"][data-edge="visible"]').first).to_be_visible()
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save native drawing',exact=True).click()
        native=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert native['auxiliary_views'][0]['spec']['edge']==target['edge']
        points=[t for t in inclined.value.json()['point_targets'] if t['view']=='AUXILIARY A' and t['kind']=='endpoint']
        a=next(t for t in points if math.dist(*t['edge'])>12.7)
        b=next(t for t in points if t['edge']==a['edge'] and t['t']!=a['t'])
        answers=iter(['aligned','4','.005,.002'])
        page.on('dialog',lambda d:d.accept(next(answers)))
        editor.get_by_role('button',name='Point dimension',exact=True).click()
        for point in (a['point'],b['point']):
            xy=svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',point)
            page.mouse.click(*xy)
        placement=[(a['point'][i]+b['point'][i])/2 for i in (0,1)]
        xy=svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',placement)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as measured:
            page.mouse.click(*xy)
        assert measured.value.ok
        dim=measured.value.json()['dimensions'][-1]
        assert dim['view']=='AUXILIARY A'
        assert abs(dim['nominal_in']-math.dist(*a['edge'])/25.4)<1e-6
        assert not errors,errors
        browser.close()
        print('PASS: original rib bracket, graphical section, dimensional revision, native save and vector exports')
finally:
    server.terminate()
    server.wait(timeout=10)
