"""Real-browser smoke for native snap dimensions; synthetic geometry only."""
import copy
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
from playwright.sync_api import sync_playwright, expect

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
                answer=answers.pop(0)
                if answer is False:d.dismiss()
                elif answer is True:d.accept()
                else:d.accept(answer)
        page.on('dialog',dialog)
        # Independently toleranced verified blind-hole manufacturing callout.
        editor.get_by_role('button',name='Manufacturing hole callout',exact=True).click()
        verified=next(r for r in data['snap_targets'] if r.get('manufacturing',{}).get('termination')=='blind')
        click([verified['center'][0]+verified['radius'],verified['center'][1]])
        answers.extend(['3','.005,.002','3','.001,.001'])
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as manufactured:
            click([4,1.1])
        assert manufactured.value.ok
        d=manufactured.value.json()['dimensions'][0]
        assert d['additional'][0]['requirement']=='depth_in'
        assert (d['additional'][0]['lower_text'],d['additional'][0]['upper_text'])==('0.117','0.119')
        from playwright.sync_api import expect
        expect(editor.locator('[data-hole-requirement=depth_in]')).to_have_text('DEPTH 0.118 ±0.001')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as restored:
            editor.get_by_role('button',name='Undo drawing',exact=True).click()
        assert restored.value.ok
        expect(editor.locator('[data-hole-dimension]')).to_have_count(0)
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
        # Native hole center selection must save a persistent feature reference.
        center=next(r for r in data['point_targets'] if r.get('feature_id')=='h' and r['kind']=='circle_center')
        answers.extend(['horizontal','3','.005,.002'])
        editor.get_by_role('button',name='Point dimension',exact=True).click()
        click(center['point'])
        click(endpoint['point'])
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as native:
            click([3,2.8])
        assert native.value.ok
        spec=native.value.request.post_data_json['drawing']['point_dimensions'][-1]
        assert spec['first']=={'feature_id':'h','role':'bore','t':'circle_center'}
        assert native.value.json()['dimensions'][-1]['nominal_text']=='0.500'
        expect(editor.locator('[data-point-dimension]')).to_have_count(2)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as undone:
            editor.get_by_role('button',name='Undo drawing',exact=True).click()
        assert undone.value.ok
        expect(editor.locator('[data-point-dimension]')).to_have_count(1)
        # Pick an actual rectangle vertex and the two incident rays.
        top=[r for r in data['point_targets'] if r['view']=='TOP' and r['t'] in (0,1)]
        va,vb=next((a,b) for a in top for b in top
                   if a['point']==b['point'] and a['edge']!=b['edge'])
        a=next(r for r in top if r['edge']==va['edge'] and r['t']==1-va['t'])
        b=next(r for r in top if r['edge']==vb['edge'] and r['t']==1-vb['t'])
        place=[va['point'][0]+.3,va['point'][1]]
        editor.get_by_role('button',name='Angular dimension',exact=True).click()
        click(va['point'])
        page.keyboard.press('Escape')
        overlay.wait_for(state='detached')
        assert editor.locator('[data-angle-dimension]').count()==0
        editor.get_by_role('button',name='Angular dimension',exact=True).click()
        answers.extend(['2','.5,.25'])
        click(va['point'])
        click(a['point'])
        click(b['point'])
        page.mouse.move(*svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',place))
        assert overlay.locator('text').text_content()=='90.00°'
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as created:
            click(place)
        assert created.value.ok
        before=created.value.request.post_data_json['drawing']['point_dimensions'][-1]
        angle=editor.locator('[data-angle-dimension]')
        angle.wait_for()
        assert angle.locator('text').text_content()=='90.00° +0.50°/-0.25°'
        angle.focus()
        page.keyboard.press('Enter')
        dialog_form=editor.locator('[data-tolerance-editor]')
        dialog_form.wait_for()
        assert dialog_form.get_by_label('Plus tolerance (deg)').input_value()=='0.5'
        dialog_form.get_by_label('Tolerance',exact=True).select_option('symmetric')
        dialog_form.get_by_label('Plus tolerance (deg)').fill('0.25')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as edited:
            dialog_form.get_by_role('button',name='Apply tolerance').click()
        assert edited.value.ok
        changed=edited.value.request.post_data_json['drawing']['point_dimensions'][-1]
        # Every non-tolerance field must survive editing, not just the vertex.
        assert {k:v for k,v in changed.items() if k not in ('precision','plus','minus')}=={k:v for k,v in before.items() if k not in ('precision','plus','minus')}
        assert changed['direction']=='angular'
        assert changed['plus']==changed['minus']==.25
        assert abs(changed['at'][0]-place[0])<.02 and abs(changed['at'][1]-place[1])<.02
        assert editor.locator('[data-snap-overlay]').count()==0
        page.wait_for_function("document.querySelector('[data-angle-dimension] text')?.textContent==='90.00° ±0.25°'")
        # Cancelling a prospective tolerance change leaves the approved value intact.
        angle.focus()
        page.keyboard.press('Enter')
        dialog_form.get_by_label('Tolerance',exact=True).select_option('reference')
        dialog_form.get_by_role('button',name='Cancel',exact=True).click()
        dialog_form.wait_for(state='detached')
        assert angle.locator('text').text_content()=='90.00° ±0.25°'
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        saved=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert len(saved['source_sha256'])==64
        assert len(saved['point_dimensions'])==2 and len(saved['hole_dimensions'])==1
        assert saved['point_dimensions'][1]['direction']=='angular'
        assert 'vertex' in saved['point_dimensions'][1]
        assert 'nominal_in' not in saved['point_dimensions'][0]
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export SVG',exact=True).click()
        root=ET.parse(ev.value.path()).getroot()
        assert root.find('.//*[@data-point-dimension]') is not None
        assert root.find('.//*[@data-hole-dimension]') is not None
        assert root.find('.//*[@data-angle-dimension]') is not None
        assert root.find('.//*[@data-snap-overlay]') is None
        # Read back the actual exported PDF independently; do not trust the browser preview.
        import pymupdf
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export PDF',exact=True).click()
        with pymupdf.open(ev.value.path()) as pdf:
            assert len(pdf)==1
            assert tuple(pdf[0].rect)==(0,0,792,612)
            assert pdf[0].get_drawings()
            assert '90.00' in pdf[0].get_text()
            assert '0.25' in pdf[0].get_text()
        # Explicit save/reopen: no silent persistence and no lost annotations.
        from playwright.sync_api import expect
        state=editor.locator('[data-drawing-save-state]')
        expect(state).to_have_text('No unsaved drawing changes')
        # Drag a real diameter label: only paper placement may change.
        diameter=editor.locator('[data-diameter-label]')
        box=diameter.bounding_box()
        assert box
        before_hole=saved['hole_dimensions'][0]
        start=[box['x']+box['width']/2,box['y']+box['height']/2]
        factor=svg.evaluate('(s)=>Math.hypot(s.getScreenCTM().a,s.getScreenCTM().b)')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as moved:
            page.mouse.move(*start)
            page.mouse.down()
            page.mouse.move(start[0]+.12*factor,start[1]+.10*factor,steps=8)
            page.mouse.up()
        assert moved.value.ok
        after_hole=moved.value.request.post_data_json['drawing']['hole_dimensions'][0]
        assert {k:v for k,v in after_hole.items() if k!='at'}=={k:v for k,v in before_hole.items() if k!='at'}
        assert abs(after_hole['at'][0]-before_hole['at'][0]-.12)<.02
        expect(state).to_have_text('Unsaved drawing changes')
        undo=editor.get_by_role('button',name='Undo drawing',exact=True)
        redo=editor.get_by_role('button',name='Redo drawing',exact=True)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as undone:
            undo.click()
        assert undone.value.ok
        assert undone.value.request.post_data_json['drawing']['hole_dimensions'][0]==before_hole
        expect(state).to_have_text('No unsaved drawing changes')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as redone:
            redo.click()
        assert redone.value.ok
        assert redone.value.request.post_data_json['drawing']['hole_dimensions'][0]==after_hole
        expect(state).to_have_text('Unsaved drawing changes')
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        editor.get_by_role('button',name='Suppress title block',exact=True).click()
        expect(state).to_have_text('Unsaved drawing changes')
        expect(redo).to_be_disabled()
        answers.append(False)
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_be_visible()
        answers.append(True)
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        page.get_by_role('button',name='Drawing sheet editor').click()
        svg.wait_for()
        expect(state).to_have_text('No unsaved drawing changes')
        assert editor.locator('[data-angle-dimension]').count()==0
        loader=editor.locator('input[accept=".EZdrw,.json,application/json"]')
        def load_setup(value):
            loader.set_input_files(dict(name='fixture.json',mimeType='application/json',buffer=json.dumps(value).encode()))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as reopened:
            load_setup(saved)
        assert reopened.value.ok
        expect(editor.locator('[data-angle-dimension] text')).to_have_text('90.00° ±0.25°')
        expect(state).to_have_text('No unsaved drawing changes')
        expect(undo).to_be_disabled()
        expect(redo).to_be_disabled()
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        roundtrip=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert roundtrip==saved
        # Verify manufacturing annotations in actual exported PDF.
        editor.get_by_role('button',name='Manufacturing note',exact=True).click()
        annotation=editor.locator('[data-gdt-editor]')
        annotation.locator('textarea[name=note_text]').fill('DEBURR ALL EDGES')
        annotation.get_by_role('button',name='Apply annotation').click()
        expect(editor.locator('[data-kind=note] text')).to_have_text('DEBURR ALL EDGES')
        editor.get_by_role('button',name='General tolerances',exact=True).click()
        annotation.locator('textarea[name=note_text]').fill('.XXX ±0.005 in')
        annotation.locator('input[name=y]').fill('6.3')
        annotation.get_by_role('button',name='Apply annotation').click()
        expect(editor.locator('[data-kind=general_tolerance] text').last).to_have_text('.XXX ±0.005 in')
        editor.get_by_role('button',name='Surface finish',exact=True).click()
        annotation.locator('input[name=x]').fill('6')
        annotation.locator('input[name=ra_uin]').fill('63')
        annotation.get_by_role('button',name='Apply annotation').click()
        expect(editor.locator('[data-kind=surface_finish] text')).to_have_text('Ra 63 µin')
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export PDF',exact=True).click()
        with pymupdf.open(ev.value.path()) as pdf:
            text=pdf[0].get_text()
            assert 'DEBURR ALL EDGES' in text and 'GENERAL TOLERANCES' in text and 'Ra 63' in text
        for _ in range(3):
            with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as restored:
                undo.click()
            assert restored.value.ok
        expect(state).to_have_text('No unsaved drawing changes')
        # Move the TOP view graphically, retaining paper-relative dimension placement.
        top_label=editor.locator('[data-view-handle=TOP]')
        before_target=page.evaluate("() => document.querySelector('[data-angle-dimension] line').getAttribute('x1')")
        box=top_label.bounding_box()
        start=[box['x']+box['width']/2,box['y']+box['height']/2]
        factor=svg.evaluate('(s)=>Math.hypot(s.getScreenCTM().a,s.getScreenCTM().b)')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as view_moved:
            page.mouse.move(*start)
            page.mouse.down()
            page.mouse.move(start[0]+.12*factor,start[1]+.08*factor,steps=8)
            page.mouse.up()
        assert view_moved.value.ok
        moved_options=view_moved.value.request.post_data_json['drawing']
        dx,dy=moved_options['view_offsets']['TOP']
        assert abs(dx-.12)<.02 and abs(dy-.08)<.02
        for old,new in zip(saved['point_dimensions'],moved_options['point_dimensions']):
            assert {k:v for k,v in old.items() if k!='at'}=={k:v for k,v in new.items() if k!='at'}
            assert abs(new['at'][0]-old['at'][0]-dx)<1e-7
            assert abs(new['at'][1]-old['at'][1]-dy)<1e-7
        expect(state).to_have_text('Unsaved drawing changes')
        assert abs(float(page.evaluate("() => document.querySelector('[data-angle-dimension] line').getAttribute('x1')"))-float(before_target)-dx)<1e-6
        expect(editor.locator('[data-angle-dimension] text')).to_have_text('90.00° ±0.25°')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as view_undo:
            undo.click()
        assert view_undo.value.ok
        expect(state).to_have_text('No unsaved drawing changes')
        assert view_undo.value.request.post_data_json['drawing']['view_offsets']=={}
        # Graphically create each auxiliary view, then restore the saved state.
        def sheet_point(v,p):
            f=data['view_frames'][v]
            return [f['origin'][0]+p[0]*f['scale'],f['origin'][1]-p[1]*f['scale']]
        editor.get_by_role('button',name='Section A-A',exact=True).click()
        aux=editor.locator('[data-auxiliary-overlay]')
        expect(aux).to_have_count(1)
        page.keyboard.press('Escape')
        expect(aux).to_have_count(0)
        editor.get_by_role('button',name='Section A-A',exact=True).click()
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as cut:
            click(sheet_point('TOP',[0,0]))
        assert cut.value.ok
        assert abs(cut.value.request.post_data_json['drawing']['section']['offset_in'])<.02
        expect(editor.locator('[data-cutting-plane]')).to_have_count(1)
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        editor.get_by_role('button',name='Detail B',exact=True).click()
        click(sheet_point('TOP',[0,0]))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as detail_pick:
            click(sheet_point('TOP',[.18,0]))
        assert detail_pick.value.ok
        spec=detail_pick.value.request.post_data_json['drawing']['detail']
        assert spec['view']=='TOP' and abs(spec['radius_in']-.18)<.02
        expect(editor.locator('[data-detail-callout]')).to_have_count(1)
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        editor.get_by_role('button',name='Break view',exact=True).click()
        click(sheet_point('TOP',[-.25,0]))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as break_pick:
            click(sheet_point('TOP',[.25,0]))
        assert break_pick.value.ok
        spec=break_pick.value.request.post_data_json['drawing']['break_view']
        assert abs(spec['start_in']+.25)<.02 and abs(spec['end_in']-.25)<.02
        expect(editor.locator('[data-break-mark]')).to_have_count(2)
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        # Two independently scaled auxiliary views can coexist.
        editor.get_by_role('button',name='Add section (multi)',exact=True).click()
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as first_aux:
            click(sheet_point('TOP',[0,0]))
        assert first_aux.value.ok
        expect(editor.locator('[data-auxiliary-label=A]')).to_have_count(1)
        editor.get_by_role('button',name='Add detail (multi)',exact=True).click()
        click(sheet_point('TOP',[0,0]))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as second_aux:
            click(sheet_point('TOP',[.18,0]))
        assert second_aux.value.ok
        specs=second_aux.value.request.post_data_json['drawing']['auxiliary_views']
        assert [(v['kind'],v['label'],v['slot']) for v in specs]==[('section','A',0),('detail','B',1)]
        expect(editor.locator('[data-detail-boundary=B]')).to_have_count(1)
        expect(editor.locator('[data-cutting-plane="A-A"]')).to_have_count(1)
        editor.locator('[data-auxiliary-label=A]').click(button='right')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as swapped:
            editor.get_by_role('button',name='Move to other auxiliary slot',exact=True).click()
        assert swapped.value.ok
        assert {v['label']:v['slot'] for v in swapped.value.request.post_data_json['drawing']['auxiliary_views']}=={'A':1,'B':0}
        editor.get_by_role('button',name='Clear auxiliary views',exact=True).click()
        expect(state).to_have_text('No unsaved drawing changes')
        # Drawing sketch: native edge fraction plus a separate manual reference.
        editor.get_by_role('button',name='Sketch point',exact=True).click()
        click(sheet_point('TOP',[.2,.25]))
        expect(editor.locator('[data-drawing-sketch]')).to_have_count(1)
        editor.get_by_role('button',name='Construction line',exact=True).click()
        editor.get_by_role('combobox',name='Drawing sketch point mode').select_option('free')
        click(sheet_point('TOP',[-.2,-.1]))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as sketch_line:
            click(sheet_point('TOP',[.2,-.1]))
        assert sketch_line.value.ok
        expect(editor.locator('[data-drawing-sketch]')).to_have_count(2)
        specs=sketch_line.value.request.post_data_json['drawing']['drawing_sketch']
        assert specs[0]['kind']=='point' and 'edge' in specs[0]['refs'][0]
        assert specs[1]['kind']=='line' and all('point_in' in r for r in specs[1]['refs'])
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export SVG',exact=True).click()
        assert len(ET.parse(ev.value.path()).getroot().findall(".//*[@data-drawing-sketch]"))==2
        for _ in range(2):
            with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as restored:
                undo.click()
            assert restored.value.ok
        expect(state).to_have_text('No unsaved drawing changes')
        # Native straight-edge intersection is a dimensionable virtual sharp.
        editor.get_by_role('button',name='Virtual sharp',exact=True).click()
        click(sheet_point('TOP',[.2,.25]))
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as sharp:
            click(sheet_point('TOP',[.5,-.12]))
        assert sharp.value.ok
        spec=sharp.value.request.post_data_json['drawing']['drawing_sketch'][0]
        assert spec['kind']=='virtual_sharp' and len(spec['refs'])==2
        expect(editor.locator('[data-sketch-kind=virtual_sharp]')).to_have_count(1)
        target=next(r for r in sharp.value.json()['point_targets'] if r.get('sketch')==spec['id'])
        expected=sheet_point('TOP',[.5,.25])
        assert all(abs(a-b)<1e-5 for a,b in zip(target['point'],expected))
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        # A foreign fingerprint must never silently replace an open drawing.
        foreign=dict(saved,source_sha256='0'*64,point_dimensions=[])
        answers.append(False)
        load_setup(foreign)
        expect(editor.get_by_role('status')).to_have_text('Drawing setup load cancelled')
        expect(editor.locator('[data-angle-dimension]')).to_have_count(1)
        expect(state).to_have_text('No unsaved drawing changes')
        assert page.evaluate('JSON.stringify(model)')==original
        assert not answers,answers
        assert not errors,errors
        # Assembly: identical part number, independently movable occurrence balloon.
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        assembly={'version':1,'units':'in','features':[
            dict(id='a',type='component',part_number='P1',document=model),
            dict(id='b',type='component',part_number='P1',document=model,tx=40)]}
        assert page.evaluate('(m)=>commit(m,null)',assembly)
        page.get_by_role('button',name='Drawing sheet editor').click()
        svg.wait_for()
        circle=editor.locator('[data-bom-balloon=b]')
        expect(circle).to_have_count(1)
        state=editor.locator('[data-drawing-save-state]')
        expect(state).to_have_text('No unsaved drawing changes')
        leader=editor.locator('[data-bom-leader=b]')
        anchor=[leader.get_attribute(k) for k in ('x1','y1')]
        label=editor.locator('[data-bom-label=b]').text_content()
        assert label==editor.locator('[data-bom-label=a]').text_content()
        start=circle.evaluate('(c)=>{const p=new DOMPoint(+c.getAttribute("cx"),+c.getAttribute("cy")).matrixTransform(c.getScreenCTM());return [p.x,p.y]}')
        dest=svg.evaluate('(s)=>{const p=new DOMPoint(5.5,5.5).matrixTransform(s.getScreenCTM());return [p.x,p.y]}')
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as balloon:
            page.mouse.move(*start)
            page.mouse.down()
            page.mouse.move(*dest,steps=10)
            page.mouse.up()
        assert balloon.value.ok
        expect(state).to_have_text('Unsaved drawing changes')
        center=balloon.value.request.post_data_json['drawing']['balloon_positions']['b']
        assert abs(center[0]-5.5)<.02 and abs(center[1]-5.5)<.02
        assert [leader.get_attribute(k) for k in ('x1','y1')]==anchor
        assert editor.locator('[data-bom-label=b]').text_content()==label
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        assembly_setup=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert assembly_setup['balloon_positions']['b']==center
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export SVG',exact=True).click()
        output=ET.parse(ev.value.path()).getroot().find(".//*[@data-bom-balloon='b']")
        assert abs(float(output.get('cx'))-center[0])<1e-6
        assert abs(float(output.get('cy'))-center[1])<1e-6
        editor.get_by_role('button',name='Reset BOM balloons',exact=True).click()
        expect(state).to_have_text('Unsaved drawing changes')
        undo.click()
        expect(state).to_have_text('No unsaved drawing changes')
        assert abs(float(circle.get_attribute('cx'))-center[0])<1e-6
        assert not errors,errors
        # Grouped callout: real native holes and separate member references.
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        grouped={'version':1,'units':'in','features':[
            dict(id='s',type='sketch',kind='rectangle',plane='XY',offset=0,x=0,y=0,w=50.8,h=25.4),
            dict(id='e',type='extrude',sketch='s',distance=6.35,operation='join'),
            *[dict(id=f'g{i}',type='hole',x=x,y=0,offset=6.35,diameter=4,depth=3,hole_kind='plain',head_diameter=4,head_depth=1,included_angle=90)
              for i,x in enumerate((-12.7,0,12.7))]]}
        assert page.evaluate('(m)=>commit(m,null)',grouped)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as opened:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert opened.value.ok
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as scaled:
            editor.get_by_role('combobox',name='Drawing scale').select_option('1')
        assert scaled.value.ok
        refs=scaled.value.json()['snap_targets']
        editor.get_by_role('button',name='Grouped hole callout',exact=True).click()
        for ref in refs:
            click(ref['center'])
        editor.get_by_role('button',name='Place group callout',exact=True).click()
        answers.extend(['3','.005,.002'])
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as group:
            click([3.1,1.1])
        assert group.value.ok
        expect(editor.locator('[data-diameter-label]')).to_have_text('3X Ø0.157 +0.005/-0.002')
        assert len(group.value.json()['dimensions'][0]['members'])==3
        expect(editor.locator('[data-center-mark]')).to_have_count(6)
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Export inspection CSV',exact=True).click()
        import csv,io
        records=list(csv.DictReader(io.StringIO(Path(ev.value.path()).read_text(encoding='utf-8'))))
        assert len(records)==3 and all(r['ACTUAL']=='' for r in records)
        # Reopen a real mouse-authored dimension against a revised native part.
        answers.append(True)
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        prism={'version':1,'units':'in','features':[dict(f) for f in model['features'][:2]]}
        assert page.evaluate('(m)=>commit(m,null)',prism)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as opened:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert opened.value.ok
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as scaled:
            editor.get_by_role('combobox',name='Drawing scale').select_option('1')
        assert scaled.value.ok
        refs=scaled.value.json()['point_targets']
        def midpoint(role):
            return next(r for r in refs if r['view']=='TOP' and r['t']==.5
                        and r.get('native_edge',{}).get('role')==role)
        answers.extend(['horizontal','3','.005,.002'])
        editor.get_by_role('button',name='Point dimension',exact=True).click()
        click(midpoint(['min','mid'])['point'])
        click(midpoint(['max','mid'])['point'])
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as width:
            click([3,2.8])
        assert width.value.ok
        spec=width.value.request.post_data_json['drawing']['point_dimensions'][0]
        assert all('native_edge' in spec[k] for k in ('first','second'))
        assert width.value.json()['dimensions'][0]['nominal_text']=='1.000'
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        prism_setup=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        prism['features'][0]['w']=38.1
        assert page.evaluate('(m)=>commit(m,null)',prism)
        page.get_by_role('button',name='Drawing sheet editor').click()
        svg.wait_for()
        answers.append(True)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as revision:
            load_setup(prism_setup)
        assert revision.value.ok
        assert revision.value.request.post_data_json['drawing']['point_dimensions'][0]==spec
        d=revision.value.json()['dimensions'][0]
        assert (d['nominal_text'],d['lower_text'],d['upper_text'])==('1.500','1.498','1.505')
        expect(editor.locator('[data-point-dimension] text')).to_have_text('1.500 +0.005/-0.002')
        expect(state).to_have_text('Unsaved drawing changes')
        assert not answers,answers
        assert not errors,errors
        # Select the actual slot ends with the mouse, then reopen on a rotated revision.
        answers.append(True)
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        slotted={'version':1,'units':'in','features':[
            dict(prism['features'][0],w=50.8,h=38.1),dict(prism['features'][1]),
            dict(id='slot',type='sketch',kind='slot',plane='XY',offset=6.35,
                 x=0,y=0,w=25.4,h=6.35,rotation=0),
            dict(id='slot-cut',type='extrude',sketch='slot',distance=-6.35,operation='cut')]}
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as opened:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert opened.value.ok
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as scaled:
            editor.get_by_role('combobox',name='Drawing scale').select_option('1')
        assert scaled.value.ok
        refs=scaled.value.json()['point_targets']
        origin=scaled.value.json()['view_frames']['TOP']['origin']
        def slot_end(end,kind):
            return next(r for r in refs if r['view']=='TOP' and r['kind']==kind
                        and r.get('native_slot',{}).get('end')==end)
        for kind,offset,nominal in (('arc_apex',.65,'1.000'),('arc_center',-.65,'0.750')):
            answers.extend(['aligned','3','.005,.002'])
            editor.get_by_role('button',name='Point dimension',exact=True).click()
            click(slot_end('start',kind)['point'])
            click(slot_end('end',kind)['point'])
            with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as dim:
                click([origin[0],origin[1]+offset])
            assert dim.value.ok
            spec=dim.value.request.post_data_json['drawing']['point_dimensions'][-1]
            assert all('native_slot' in spec[k] for k in ('first','second'))
            assert dim.value.json()['dimensions'][-1]['nominal_text']==nominal
        expect(editor.locator('[data-point-dimension]')).to_have_count(2)
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save drawing setup',exact=True).click()
        slot_setup=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        editor.get_by_role('button',name='Close',exact=True).click()
        expect(editor).to_have_count(0)
        slotted['features'][-2].update(w=31.75,h=9.525,rotation=30)
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        page.get_by_role('button',name='Drawing sheet editor').click()
        svg.wait_for()
        answers.append(True)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as revision:
            load_setup(slot_setup)
        assert revision.value.ok
        assert revision.value.request.post_data_json['drawing']['point_dimensions']==slot_setup['point_dimensions']
        assert [d['nominal_text'] for d in revision.value.json()['dimensions']]==['1.250','0.875']
        expect(editor.locator('[data-point-dimension]')).to_have_count(2)
        assert not answers,answers
        assert not errors,errors
        # Suspend without discarding unsaved dimensions, edit the source, and resume.
        editor.get_by_role('button',name='Edit source model',exact=True).click()
        expect(editor).to_have_count(0)
        slotted['features'][-2].update(w=34.925,h=9.525,rotation=30)
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as synced:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert synced.value.ok
        assert synced.value.request.post_data_json['drawing']['point_dimensions']==slot_setup['point_dimensions']
        assert [d['nominal_text'] for d in synced.value.json()['dimensions']]==['1.375','1.000']
        expect(editor.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        expect(state).to_have_text('Unsaved drawing changes')
        # Stale geometry cannot silently produce a manufacturing export.
        editor.get_by_role('button',name='Edit source model',exact=True).click()
        slotted['features'][-1]['suppressed']=True
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as rejected:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert not rejected.value.ok
        expect(editor.locator('[data-drawing-source-state]')).to_be_visible()
        expect(editor.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        expect(editor.get_by_role('button',name='Save drawing setup',exact=True)).to_be_disabled()
        editor.get_by_role('button',name='Edit source model',exact=True).click()
        slotted['features'][-1]['suppressed']=False
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as recovered:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert recovered.value.ok
        expect(editor.locator('[data-drawing-source-state]')).to_be_hidden()
        expect(editor.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        assert not answers,answers
        assert not errors,errors
        # Save a linked native drawing and reopen in a fresh browser context.
        editor.get_by_role('button',name='Edit source model',exact=True).click()
        slotted['document_id']='a'*32
        slotted['document_kind']='part'
        assert page.evaluate('(m)=>commit(m,null)',slotted)
        with page.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as identified:
            page.get_by_role('button',name='Drawing sheet editor').click()
        assert identified.value.ok
        with page.expect_download() as ev:
            editor.get_by_role('button',name='Save native drawing',exact=True).click()
        assert ev.value.suggested_filename.endswith('.EZdrw')
        native=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert native['kind']=='native-drawing' and len(native['drawing_id'])==32
        assert native['source_link']['document_id']=='a'*32
        assert native['source_link']['mode']=='document'
        fresh=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        fresh.goto(URL)
        revised=json.loads(json.dumps(slotted))
        revised['features'][-2]['w']=38.1
        assert fresh.evaluate('(m)=>commit(m,null)',revised)
        fresh.get_by_role('button',name='Drawing sheet editor').click()
        e2=fresh.locator('#ez-drawing-editor')
        e2.locator('svg[viewBox="0 0 11 8.5"]').wait_for()
        inp=e2.locator('input[accept=".EZdrw,.json,application/json"]')
        def load_native(value):
            inp.set_input_files(dict(name='fixture.EZdrw',mimeType='application/json',buffer=json.dumps(value).encode()))
        foreign=json.loads(json.dumps(native))
        foreign['source_link']['document_id']='b'*32
        load_native(foreign)
        expect(e2.get_by_role('status')).to_contain_text('Wrong source document')
        expect(e2.locator('[data-point-dimension]')).to_have_count(0)
        with fresh.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as linked:
            load_native(native)
        assert linked.value.ok
        assert [d['nominal_text'] for d in linked.value.json()['dimensions']]==['1.500','1.125']
        assert linked.value.request.post_data_json['drawing']['point_dimensions']==native['point_dimensions']
        expect(e2.locator('[data-drawing-save-state]')).to_have_text('Unsaved drawing changes')
        with fresh.expect_download() as ev:
            e2.get_by_role('button',name='Save native drawing',exact=True).click()
        updated=json.loads(Path(ev.value.path()).read_text(encoding='utf-8'))
        assert updated['drawing_id']==native['drawing_id']
        assert updated['source_link']['document_id']==native['source_link']['document_id']
        assert updated['source_sha256']!=native['source_sha256']
        fresh.close()
        # Standard File Open, no source initially open. Wrong selection must not
        # replace the current document; a renamed correct source is accepted.
        direct=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        direct.goto(URL)
        direct.locator('#file').set_input_files(dict(name='drawing.EZdrw',mimeType='application/json',buffer=json.dumps(native).encode()))
        locator=direct.get_by_role('dialog',name='Locate drawing source')
        expect(locator).to_be_visible()
        wrong=dict(revised,document_id='b'*32)
        source_input=locator.locator('input[type=file]')
        source_input.set_input_files(dict(name='wrong.EZpt',mimeType='application/json',buffer=json.dumps(wrong).encode()))
        expect(locator.get_by_role('status')).to_contain_text('Wrong source document')
        assert direct.evaluate('model.features.length')==0
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as direct_open:
            source_input.set_input_files(dict(name='renamed-part.EZpt',mimeType='application/json',buffer=json.dumps(revised).encode()))
        assert direct_open.value.ok
        assert [d['nominal_text'] for d in direct_open.value.json()['dimensions']]==['1.500','1.125']
        expect(locator).to_have_count(0)
        e3=direct.locator('#ez-drawing-editor')
        expect(e3.locator('[data-point-dimension]')).to_have_count(2)
        direct.on('dialog',lambda d:d.accept())
        e3.get_by_role('button',name='Close',exact=True).click()
        expect(e3).to_have_count(0)
        # The already-open source is selected without another file picker.
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as direct_again:
            direct.locator('#file').set_input_files(dict(name='drawing.EZdrw',mimeType='application/json',buffer=json.dumps(native).encode()))
        assert direct_again.value.ok
        expect(locator).to_have_count(0)
        expect(e3.locator('[data-point-dimension]')).to_have_count(2)
        # Replace the native slot-cut feature, making both dimensions stale.
        e3.get_by_role('button',name='Edit source model',exact=True).click()
        replacement=json.loads(json.dumps(revised))
        replacement['features'][-1]['id']='replacement-slot'
        assert direct.evaluate('(m)=>commit(m,null)',replacement)
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as broken:
            direct.get_by_role('button',name='Drawing sheet editor').click()
        assert not broken.value.ok
        expect(e3.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        expect(e3.locator('[data-drawing-source-state]')).to_contain_text('2 dimension(s), 4 broken point reference(s)')
        expect(e3.locator('[data-broken-reference]')).to_have_count(2)
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repair_data:
            e3.locator('[data-broken-reference]').first.dblclick()
        assert repair_data.value.ok
        repair=e3.get_by_role('dialog',name='Repair dimension references')
        expect(repair).to_be_visible()
        expect(repair.locator('[data-repair-issues] li')).to_have_count(4)
        expect(repair.get_by_label('Reference to replace').locator('option:checked')).to_contain_text('BROKEN')
        # Cancelling is non-destructive and leaves export locked.
        repair.get_by_role('button',name='Cancel repair').click()
        expect(repair).to_have_count(0)
        expect(e3.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repair_data:
            e3.get_by_role('button',name='Repair dimension references',exact=True).click()
        assert repair_data.value.ok
        targets=repair_data.value.json()['point_targets']
        repair_svg=repair.locator('[data-repair-projection]')
        original_dims=native['point_dimensions']
        for i,spec in enumerate(original_dims):
            repair.get_by_label('Dimension to repair').select_option(spec['id'])
            for key in ('first','second'):
                repair.get_by_label('Reference to replace').select_option(key)
                old=spec[key]
                target=next(t for t in targets if t.get('native_slot',{}).get('end')==old['native_slot']['end']
                            and t['kind']==old['t'])
                xy=repair_svg.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
                direct.mouse.click(*xy)
            if i==0:
                # One repaired dimension is insufficient; full validation
                # rejects the transaction and the remaining repair can continue.
                with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as partial:
                    repair.get_by_role('button',name='Apply repaired references').click()
                assert not partial.value.ok
                expect(repair.get_by_role('status')).to_contain_text('Repair not accepted')
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repaired:
            repair.get_by_role('button',name='Apply repaired references').click()
        assert repaired.value.ok
        expect(repair).to_have_count(0)
        expect(e3.locator('[data-broken-reference]')).to_have_count(0)
        expect(e3.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        for old,new in zip(original_dims,repaired.value.request.post_data_json['drawing']['point_dimensions']):
            assert {k:v for k,v in old.items() if k not in ('first','second')}=={k:v for k,v in new.items() if k not in ('first','second')}
            assert all(new[k]['native_slot']['extrusion']=='replacement-slot' for k in ('first','second'))
        assert [d['nominal_text'] for d in repaired.value.json()['dimensions']]==['1.500','1.125']
        # Reopen the unrepaired native file from the standard File Open command
        # with the changed linked model already open. Recovery must not depend
        # on a prior valid drawing preview.
        e3.get_by_role('button',name='Close',exact=True).click()
        expect(e3).to_have_count(0)
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as failed_open:
            direct.locator('#file').set_input_files(dict(name='drawing.EZdrw',mimeType='application/json',buffer=json.dumps(native).encode()))
        assert not failed_open.value.ok
        expect(e3.locator('[data-recovery-preview]')).to_be_visible()
        expect(e3.locator('[data-drawing-source-state]')).to_contain_text('RECOVERY SESSION')
        expect(e3.locator('[data-broken-reference]')).to_have_count(2)
        expect(e3.get_by_role('button',name='Save native drawing',exact=True)).to_be_disabled()
        expect(e3.get_by_role('button',name='Export native FAI',exact=True)).to_be_disabled()
        e3.get_by_role('button',name='Repair all drawing references',exact=True).click()
        hub=e3.get_by_role('dialog',name='Repair drawing references')
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as current:
            hub.get_by_role('button',name='Stage point reference repair').click()
        assert current.value.ok
        repair=e3.get_by_role('dialog',name='Repair dimension references')
        targets=current.value.json()['point_targets']
        for spec in original_dims:
            repair.get_by_label('Dimension to repair').select_option(spec['id'])
            for key in ('first','second'):
                repair.get_by_label('Reference to replace').select_option(key)
                old=spec[key]
                target=next(t for t in targets if t['view']==spec['view'] and
                            t.get('native_slot',{}).get('end')==old['native_slot']['end'] and t['t']==old['t'])
                xy=repair.locator('[data-repair-projection]').evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
                direct.mouse.click(*xy)
        repair.get_by_role('button',name='Stage repaired point references').click()
        with direct.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as recovered:
            hub.get_by_role('button',name='Validate and apply all repairs').click()
        assert recovered.value.ok
        expect(e3.locator('[data-recovery-preview]')).to_have_count(0)
        expect(e3.get_by_role('button',name='Save native drawing',exact=True)).to_be_enabled()
        with direct.expect_download() as saved:
            e3.get_by_role('button',name='Save native drawing',exact=True).click()
        recovered_doc=json.loads(Path(saved.value.path()).read_text(encoding='utf-8'))
        assert recovered_doc['drawing_id']==native['drawing_id']
        assert recovered_doc['source_link']['document_id']==native['source_link']['document_id']
        assert recovered_doc['source_sha256']!=native['source_sha256']
        assert [d['id'] for d in recovered_doc['point_dimensions']]==[d['id'] for d in original_dims]
        for old,new in zip(original_dims,recovered_doc['point_dimensions']):
            assert {k:v for k,v in old.items() if k not in ('first','second')}=={k:v for k,v in new.items() if k not in ('first','second')}
            assert all(new[k]['native_slot']['extrusion']=='replacement-slot' for k in ('first','second'))
        direct.close()
        # Native hole replacement: preserve an authored diameter and baseline.
        hp=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        hp.goto(URL)
        plate=json.loads(json.dumps(model))
        assert hp.evaluate('(m)=>commit(m,null)',plate)
        hp.get_by_role('button',name='Drawing sheet editor').click()
        he=hp.locator('#ez-drawing-editor')
        hs=he.locator('svg[viewBox="0 0 11 8.5"]')
        hs.wait_for()
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as sized:
            he.get_by_label('Drawing scale').select_option('1')
        hd=sized.value.json()
        setup=dict(version=1,kind='drawing-setup',sheet='A',scale=1,display_mode='visible',
            title_block=hd['title_block'],item_ledger=hd['item_ledger'],dimensions=[],
            hole_dimensions=[dict(id='diameter',feature_id='h',role='bore',at=[4,1.1],precision=3,plus=.005,minus=.002)],
            hole_locations=[dict(id='baseline',feature_id='h',role='bore',kind='baseline',axis='X',datum='min',line_in=2.8,precision=3,plus=.003,minus=.003)])
        hp.on('dialog',lambda d:d.accept())
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as initial:
            he.locator('input[accept=".EZdrw,.json,application/json"]').set_input_files(dict(name='holes.json',mimeType='application/json',buffer=json.dumps(setup).encode()))
        assert initial.value.ok
        he.get_by_role('button',name='Edit source model',exact=True).click()
        plate['features'][-1]['id']='replacement-hole'
        assert hp.evaluate('(m)=>commit(m,null)',plate)
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as broken:
            hp.get_by_role('button',name='Drawing sheet editor').click()
        assert not broken.value.ok
        expect(he.locator('[data-broken-hole-reference]')).to_have_count(2)
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repair_data:
            he.locator('[data-broken-hole-reference]').first.dblclick()
        assert repair_data.value.ok
        hr=he.get_by_role('dialog',name='Repair hole references')
        expect(hr.locator('[data-hole-repair-issues] li')).to_have_count(2)
        rim=next(t for t in repair_data.value.json()['snap_targets'] if t['feature_id']=='replacement-hole')
        projection=hr.locator('[data-hole-repair-projection]')
        xy=projection.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',rim['center'])
        for ident in ('diameter','baseline'):
            hr.get_by_label('Hole dimension to repair').select_option(ident)
            hr.get_by_label('Hole reference to replace').select_option('feature_id')
            hp.mouse.click(*xy)
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repaired:
            hr.get_by_role('button',name='Apply repaired hole references').click()
        assert repaired.value.ok
        for field in ('hole_dimensions','hole_locations'):
            assert repaired.value.request.post_data_json['drawing'][field]==[dict(setup[field][0],feature_id='replacement-hole')]
        expect(he.locator('[data-broken-hole-reference]')).to_have_count(0)
        expect(he.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        # Second revision breaks both an authored hole and its point dimension.
        data=repaired.value.json()
        refs=[t for t in data['point_targets'] if t.get('feature_id')=='replacement-hole']
        left=next(t for t in refs if t['kind']=='tangent_left')
        right=next(t for t in refs if t['kind']=='tangent_right')
        setup['hole_dimensions']=[dict(setup['hole_dimensions'][0],feature_id='replacement-hole')]
        setup['hole_locations']=[dict(setup['hole_locations'][0],feature_id='replacement-hole')]
        setup['point_dimensions']=[dict(id='rim-width',view=left['view'],direction='horizontal',
            first=dict(feature_id=left['feature_id'],role=left['role'],t=left['t']),
            second=dict(feature_id=right['feature_id'],role=right['role'],t=right['t']),
            at=[left['point'][0],left['point'][1]+.4],precision=3,plus=.002,minus=.001)]
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as loaded:
            he.locator('input[accept=".EZdrw,.json,application/json"]').set_input_files(dict(name='mixed.json',mimeType='application/json',buffer=json.dumps(setup).encode()))
        assert loaded.value.ok
        he.get_by_role('button',name='Edit source model',exact=True).click()
        plate['features'][-1]['id']='replacement-two'
        assert hp.evaluate('(m)=>commit(m,null)',plate)
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as stale:
            hp.get_by_role('button',name='Drawing sheet editor').click()
        assert not stale.value.ok
        he.get_by_role('button',name='Repair all drawing references',exact=True).click()
        hub=he.get_by_role('dialog',name='Repair drawing references')
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as holes:
            hub.get_by_role('button',name='Stage hole reference repair').click()
        assert holes.value.ok
        hr=he.get_by_role('dialog',name='Repair hole references')
        rim=next(t for t in holes.value.json()['snap_targets'] if t['feature_id']=='replacement-two')
        xy=hr.locator('[data-hole-repair-projection]').evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',rim['center'])
        for ident in ('diameter','baseline'):
            hr.get_by_label('Hole dimension to repair').select_option(ident)
            hr.get_by_label('Hole reference to replace').select_option('feature_id')
            hp.mouse.click(*xy)
        hr.get_by_role('button',name='Stage repaired hole references').click()
        expect(he.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as points:
            hub.get_by_role('button',name='Stage point reference repair').click()
        assert points.value.ok
        pr=he.get_by_role('dialog',name='Repair dimension references')
        for field,kind in (('first','tangent_left'),('second','tangent_right')):
            target=next(t for t in points.value.json()['point_targets'] if t.get('feature_id')=='replacement-two' and t['kind']==kind)
            pr.get_by_label('Reference to replace').select_option(field)
            xy=pr.locator('[data-repair-projection]').evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
            hp.mouse.click(*xy)
        pr.get_by_role('button',name='Stage repaired point references').click()
        with hp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as all_fixed:
            hub.get_by_role('button',name='Validate and apply all repairs').click()
        assert all_fixed.value.ok
        submitted=all_fixed.value.request.post_data_json['drawing']
        for field in ('hole_dimensions','hole_locations'):
            assert submitted[field]==[dict(setup[field][0],feature_id='replacement-two')]
        expected=copy.deepcopy(setup['point_dimensions'][0])
        for key in ('first','second'):expected[key]['feature_id']='replacement-two'
        assert submitted['point_dimensions']==[expected]
        expect(he.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        hp.close()
        # Select a native hole center as a persistent section cut.
        sp=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        sp.goto(URL)
        section_model=copy.deepcopy(model)
        assert sp.evaluate('(m)=>commit(m,null)',section_model)
        sp.get_by_role('button',name='Drawing sheet editor').click()
        se=sp.locator('#ez-drawing-editor');ss=se.locator('svg[viewBox="0 0 11 8.5"]')
        ss.wait_for()
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as scaled:
            se.get_by_label('Drawing scale').select_option('1')
        assert scaled.value.ok
        target=next(t for t in scaled.value.json()['point_targets'] if t.get('feature_id')=='h' and t['kind']=='circle_center')
        se.get_by_role('button',name='Section A-A',exact=True).click()
        se.get_by_label('Section direction').select_option('FRONT')
        assert se.get_by_label('Link section to native geometry').is_checked()
        xy=ss.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
        sp.mouse.move(*xy)
        expect(se.locator('[data-linked-section-witness]')).to_be_visible()
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as cut:
            sp.mouse.click(*xy)
        assert cut.value.ok
        linked=cut.value.json()['section']
        assert linked['source_reference']=={k:target[k] for k in ('feature_id','role','t')}
        se.get_by_role('button',name='Edit source model',exact=True).click()
        section_model['features'][-1]['y']=2.54
        assert sp.evaluate('(m)=>commit(m,null)',section_model)
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as moved_section:
            sp.get_by_role('button',name='Drawing sheet editor').click()
        assert moved_section.value.ok
        assert abs(moved_section.value.json()['section']['offset_in']-.1)<1e-7
        assert moved_section.value.json()['section']['source_reference']==linked['source_reference']
        se.get_by_role('button',name='Edit source model',exact=True).click()
        section_model['features'][-1]['id']='replacement-cut-hole'
        assert sp.evaluate('(m)=>commit(m,null)',section_model)
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as stale:
            sp.get_by_role('button',name='Drawing sheet editor').click()
        assert not stale.value.ok
        expect(se.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        se.get_by_role('button',name='Repair all drawing references',exact=True).click()
        hub=se.get_by_role('dialog',name='Repair drawing references')
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repair:
            hub.get_by_role('button',name='Stage section reference repair').click()
        assert repair.value.ok
        target=next(t for t in repair.value.json()['point_targets'] if t.get('feature_id')=='replacement-cut-hole' and t['kind']=='circle_center')
        sr=se.get_by_role('dialog',name='Repair section references')
        xy=sr.locator('[data-section-repair-projection]').evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
        sp.mouse.click(*xy)
        sr.get_by_role('button',name='Stage repaired section reference').click()
        with sp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as fixed:
            hub.get_by_role('button',name='Validate and apply all repairs').click()
        assert fixed.value.ok
        assert fixed.value.json()['section']['source_reference']['feature_id']=='replacement-cut-hole'
        assert abs(fixed.value.json()['section']['offset_in']-.1)<1e-7
        expect(se.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        sp.close()
        # Construction reference recovery retains the derived circle and its
        # authored diameter instead of deleting either after a feature change.
        cp=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        cp.goto(URL)
        cm=copy.deepcopy(model);cm['features']=cm['features'][:2]
        assert cp.evaluate('(m)=>commit(m,null)',cm)
        cp.get_by_role('button',name='Drawing sheet editor').click()
        ce=cp.locator('#ez-drawing-editor')
        ce.locator('svg[viewBox="0 0 11 8.5"]').wait_for()
        with cp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as cr:
            ce.get_by_label('Drawing scale').select_option('1')
        assert cr.value.ok
        data=cr.value.json()
        upper=next(t for t in data['point_targets'] if t['view']=='TOP' and t['kind']=='midpoint'
                   and t.get('native_edge',{}).get('role')==['mid','max'])
        origin=data['view_frames']['TOP']['origin']
        construction=dict(id='linked-circle',view='TOP',kind='construction_circle',
                          refs=[dict(point_in=[0,0]),dict(native_edge=upper['native_edge'],t=.5)])
        dimension=dict(id='linked-diameter',view='TOP',direction='circle_diameter',
                       first=dict(sketch='linked-circle',t=1),second=dict(sketch='linked-circle',t=2),
                       at=[origin[0],origin[1]+.7],plus=.005,minus=.002)
        setup=dict(version=1,kind='drawing-setup',sheet='A',scale=1,display_mode='visible',
                   title_block=data['title_block'],item_ledger=data['item_ledger'],dimensions=[],
                   drawing_sketch=[construction],point_dimensions=[dimension])
        cp.on('dialog',lambda d:d.accept())
        with cp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as loaded:
            ce.locator('input[accept=".EZdrw,.json,application/json"]').set_input_files(dict(name='construction.json',mimeType='application/json',buffer=json.dumps(setup).encode()))
        assert loaded.value.ok
        assert loaded.value.json()['dimensions'][0]['nominal_text']=='0.500'
        ce.get_by_role('button',name='Edit source model',exact=True).click()
        cm['features'][0]['h']=19.05;cm['features'][1]['id']='new-construction-body'
        assert cp.evaluate('(m)=>commit(m,null)',cm)
        with cp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as stale:
            cp.get_by_role('button',name='Drawing sheet editor').click()
        assert not stale.value.ok
        expect(ce.get_by_role('button',name='Export PDF',exact=True)).to_be_disabled()
        ce.get_by_role('button',name='Repair all drawing references',exact=True).click()
        hub=ce.get_by_role('dialog',name='Repair drawing references')
        with cp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repair:
            hub.get_by_role('button',name='Stage construction reference repair').click()
        assert repair.value.ok
        target=next(t for t in repair.value.json()['point_targets'] if t['view']=='TOP' and t['kind']=='midpoint'
                    and t.get('native_edge',{}).get('role')==['mid','max'])
        rr=ce.get_by_role('dialog',name='Repair construction references')
        xy=rr.locator('[data-construction-repair-projection]').evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',target['point'])
        cp.mouse.click(*xy)
        rr.get_by_role('button',name='Stage repaired construction references').click()
        with cp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as repaired:
            hub.get_by_role('button',name='Validate and apply all repairs').click()
        assert repaired.value.ok
        assert repaired.value.request.post_data_json['drawing']['point_dimensions']==[dimension]
        assert repaired.value.json()['dimensions'][0]['nominal_text']=='0.750'
        assert repaired.value.json()['dimensions'][0]['id']=='linked-diameter'
        expect(ce.get_by_role('button',name='Export PDF',exact=True)).to_be_enabled()
        cp.close()
        # Cursor placement and independent projected-view alignment.
        vp=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        vp.goto(URL)
        assert vp.evaluate('(m)=>commit(m,null)',model)
        vp.get_by_role('button',name='Drawing sheet editor').click()
        ve=vp.locator('#ez-drawing-editor')
        vs=ve.locator('svg[viewBox="0 0 11 8.5"]')
        vs.wait_for()
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as initial:
            ve.get_by_label('Drawing scale').select_option('1')
        frames=initial.value.json()['view_frames']
        def cursor(point):
            return vs.evaluate('(s,p)=>{const q=new DOMPoint(...p).matrixTransform(s.getScreenCTM());return [q.x,q.y]}',point)
        ve.get_by_role('button',name='Place base view',exact=True).click()
        ve.get_by_label('Base orientation').select_option('FRONT')
        x,y=frames['FRONT']['center']
        xy=cursor([x+.2,y+.1])
        vp.mouse.move(*xy)
        expect(ve.locator('[data-view-placement-preview] polyline').first).to_be_visible()
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as base_placed:
            vp.mouse.click(*xy)
        assert base_placed.value.ok
        data=base_placed.value.json()
        assert data['view_alignment']=={'base':'FRONT','breaks':[]}
        frames=data['view_frames']
        assert abs(frames['TOP']['origin'][0]-frames['FRONT']['origin'][0])<1e-5
        assert abs(frames['RIGHT']['origin'][1]-frames['FRONT']['origin'][1])<1e-5
        ve.get_by_role('button',name='Place projected view',exact=True).click()
        ve.get_by_label('Projection parent').select_option('FRONT')
        x,y=frames['TOP']['center']
        xy=cursor([x+.3,y+.2])
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as top_placed:
            vp.mouse.click(*xy)
        assert top_placed.value.ok
        frames=top_placed.value.json()['view_frames']
        assert abs(frames['TOP']['origin'][0]-frames['FRONT']['origin'][0])<1e-5
        ve.locator('[data-drawing-node="view:TOP"]').click(button='right')
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as broken:
            ve.get_by_role('button',name='Break TOP / FRONT alignment',exact=True).click()
        assert broken.value.ok
        assert broken.value.json()['view_alignment']['breaks']==['TOP']
        label=ve.locator('[data-view-handle=TOP]')
        rect=label.bounding_box()
        vp.mouse.move(rect['x']+rect['width']/2,rect['y']+rect['height']/2)
        vp.mouse.down()
        vp.mouse.move(rect['x']+rect['width']/2+20,rect['y']+rect['height']/2,steps=6)
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as moved:
            vp.mouse.up()
        assert moved.value.ok
        f=moved.value.json()['view_frames']
        assert abs(f['TOP']['origin'][0]-f['FRONT']['origin'][0])>.05
        # Explicitly switch to free placement, remove views, and add a projection
        # back on the far side of the original fixed TOP drawing region.
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as flexible:
            ve.get_by_role('button',name='Flexible sheet layout',exact=True).click()
        assert flexible.value.ok
        for name in ('TOP','RIGHT','ISO'):
            ve.locator('[data-drawing-node="view:'+name+'"]').click(button='right')
            with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as removed:
                ve.get_by_role('button',name='Remove drawing view',exact=True).click()
            assert removed.value.ok
            expect(ve.locator('[data-view-handle="'+name+'"]')).to_have_count(0)
        assert removed.value.json()['view_alignment']['visible']==['FRONT']
        ve.get_by_role('button',name='Place base view',exact=True).click()
        ve.get_by_label('Base orientation').select_option('FRONT')
        xy=cursor([7.4,4.2])
        vp.mouse.move(*xy)
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as freely:
            vp.mouse.click(*xy)
        assert freely.value.ok
        assert abs(freely.value.json()['view_frames']['FRONT']['center'][0]-7.4)<.04
        ve.get_by_role('button',name='Place projected view',exact=True).click()
        ve.get_by_label('Projection parent').select_option('FRONT')
        xy=cursor([7.4,1.8])
        vp.mouse.move(*xy)
        expect(ve.locator('[data-view-placement-preview] polyline').first).to_be_visible()
        with vp.expect_response(lambda r:'/api/drawing' in r.url and r.request.method=='POST') as added:
            vp.mouse.click(*xy)
        assert added.value.ok
        frames=added.value.json()['view_frames']
        assert set(frames)=={'TOP','FRONT'}
        assert abs(frames['TOP']['origin'][0]-frames['FRONT']['origin'][0])<1e-5
        assert frames['TOP']['center'][0]>7
        vp.close()
        browser.close()
        print('PASS: real browser rim, point and angular snapping, edit, Escape, physical labels, explicit setup and SVG export')
finally:
    server.terminate()
    server.wait(timeout=10)
