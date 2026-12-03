"""Exercise actual imperial input and exact kernel dimensions in the browser."""
import subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18765','--no-browser'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18765/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':900})
        page.goto(url)
        assert page.evaluate('lengthUnit()')=='in'
        for raw,mm in [('1.25',31.75),('1/4',6.35),('1 3/8',34.925),('25.4 mm',25.4),('2 in',50.8)]:
            assert abs(page.evaluate('(s)=>parseLength(s)',raw)-mm)<1e-9
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('2')
        page.locator('#f_h').fill('1 1/2')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/4')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.75*25.4**3)<1e-5
        assert 'in³' in page.locator('#vol').inner_text()
        assert page.locator('#bounds').inner_text().endswith('in')
        # Coordinate editor round trips preserve the native millimetre model.
        import json
        coords = [[0,0,0],[0,0,25.4],[12.7,-6.35,25.4]]
        assert page.evaluate('(p)=>parsePath(displayPath(p))',coords)==coords
        assert page.evaluate('(s)=>parsePath(s)',json.dumps([[0,0,0],[0,0,"1 in"],["1/2","-1/4",1]]))==coords
        page.evaluate("model.units='mm'")
        assert page.evaluate('(p)=>parsePath(displayPath(p))',coords)==coords
        assert page.evaluate('(s)=>parsePath(s)',json.dumps([[0,0,0],[0,0,"1 in"],["1/2 in",-6.35,25.4]]))==coords
        page.evaluate("model.units='in'")
        page.on('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.evaluate("model.units='in'")
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('1')
        page.locator('#f_h').fill('1/2')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.locator('[data-feature=path]').click()
        assert '(local in)' in page.locator('label[for=f_path]').inner_text()
        page.locator('#f_path').fill('[[0,0,0],[0,0,null]]')
        page.locator('#apply').click()
        assert page.evaluate("model.features.filter(f=>f.type==='path').length")==0
        assert not page.locator('#f_path').evaluate('(el)=>el.checkValidity()')
        page.locator('#f_path').fill('[[0,0,0],[0,0,"1 1/2"]]')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate("model.features.find(f=>f.type==='path').path[1][2]")-38.1)<1e-9
        page.evaluate("selected=model.features.find(f=>f.type==='sketch').id")
        page.locator('[data-feature=sweep]').click()
        path_id=page.evaluate("model.features.find(f=>f.type==='path').id")
        page.locator('#f_path_id').select_option(path_id)
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.75*25.4**3)<1e-5
        # Switch the existing sweep to inline coordinates, not a duplicate solid.
        page.evaluate("edit(model.features.find(f=>f.type==='sweep'))")
        page.locator('#f_path_id').select_option('')
        page.locator('#f_path').fill('[[0,0,0],[0,0,"2 in"]]')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-25.4**3)<1e-5
        assert abs(page.evaluate("model.features.find(f=>f.type==='sweep').path[1][2]")-50.8)<1e-9
        # Direct field equations persist in the native parameter table.
        page.evaluate("model.parameters={d9:{feature:model.features.find(f=>f.type==='sketch').id,field:'w',expression:''}}")
        page.evaluate("edit(model.features.find(f=>f.type==='sketch'))")
        page.locator('#f_h').fill('=d9/2')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert page.evaluate("Object.values(model.parameters).some(r=>r.field==='h'&&r.expression==='=d9/2')")
        page.evaluate("edit(model.features.find(f=>f.type==='sketch'))")
        assert page.locator('#f_h').input_value()=='=d9/2'
        page.locator('#f_w').fill('2')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-4*25.4**3)<1e-4
        before=page.evaluate('mesh.properties.volume')
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-feature=scale]').click()
        page.locator('#f_factor').fill('2')
        page.locator('#f_pivot').select_option('center')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-8*before)<1e-4
        page.evaluate("edit(model.features.find(f=>f.type==='scale'))")
        page.locator('#f_factor').fill('0.5')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-before/8)<1e-4
        # Polygon coordinates must follow the same document units as scalar dimensions.
        page.locator('#new').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        page.evaluate("model.units='in'")
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-tool=polygon]').click()
        assert '(in)' in page.locator('label[for=f_points]').inner_text()
        page.locator('#f_points').fill('[[0,0],[2,0],[2,null],[0,1]]')
        page.locator('#finish_sketch').click()
        assert not page.locator('#f_points').evaluate('(el)=>el.checkValidity()')
        assert page.evaluate('model.features.length')==0
        page.locator('#f_points').fill('[[0,0],[2,0],[2,"1/2"],[0,"1/2 in"]]')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        expected=[[0,0],[50.8,0],[50.8,12.7],[0,12.7]]
        assert page.evaluate('model.features[0].points')==expected
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/4')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.25*25.4**3)<1e-5
        page.evaluate("edit(model.features[0])")
        assert json.loads(page.locator('#f_points').input_value())==[[0,0],[2,0],[2,.5],[0,.5]]
        page.locator('#f_points').fill('[[0,0],[2,0],[2,1],[0,1]]')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.5*25.4**3)<1e-5
        page.locator('#undo').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.25*25.4**3)<1e-5
        page.locator('#redo').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.5*25.4**3)<1e-5
        page.evaluate("model.units='mm'")
        assert page.evaluate('(p)=>parseSketchPoints(displayPath(p))',expected)==expected
        # Edit an existing driving length without deleting its sketch relation.
        page.evaluate("""async () => {
            const pts=[[0,0],[50.8,0],[50.8,25.4],[0,25.4]];
            const constraints=[
                {type:'fixed',i:0,x:0,y:0},
                {type:'horizontal',i:0},{type:'vertical',i:1},
                {type:'horizontal',i:2},{type:'vertical',i:3},
                {type:'length',i:0,value:50.8},{type:'length',i:1,value:25.4}
            ];
            await commit({version:1,units:'in',features:[
                {id:'driven',type:'sketch',name:'Driving dimensions',kind:'polygon',plane:'XY',offset:0,points:pts,constraints},
                {id:'solid',type:'extrude',name:'Extrude',sketch:'driven',distance:6.35}
            ]},null);
            edit(model.features[0]);
        }""")
        assert page.locator('#rel_value_5').input_value()=='2'
        page.locator('#rel_value_5').fill('-1')
        page.locator('#rel_update_5').click()
        assert not page.locator('#rel_value_5').evaluate('(el)=>el.checkValidity()')
        assert page.evaluate('draft.constraints[5].value')==50.8
        page.locator('#rel_value_5').fill('3 1/2')
        page.locator('#rel_update_5').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Sketch relations solved'")
        assert abs(page.evaluate('draft.constraints[5].value')-88.9)<1e-9
        assert page.evaluate('draft.constraints.length')==7
        assert page.evaluate('model.features[0].constraints[5].value')==50.8
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert abs(page.evaluate('mesh.properties.volume')-.875*25.4**3)<1e-4
        # Opening a native document must not retain another document's undo history.
        payload=page.evaluate('JSON.stringify(model)').encode()
        page.locator('#file').set_input_files({'name':'fixture.ezcad','mimeType':'application/json','buffer':payload})
        page.wait_for_function("document.querySelector('#docname').textContent==='fixture.ezcad'")
        assert page.evaluate('history.length===0 && future.length===0')
        with page.expect_download() as saved:
            page.locator('#save').click()
        assert saved.value.suggested_filename=='fixture.ezcad'
        assert json.loads(saved.value.path().read_text())==json.loads(payload)
        page.locator('#file').set_input_files({'name':'invalid.ezcad','mimeType':'application/json','buffer':b'{"version":1,"features":null}'})
        page.wait_for_function("document.querySelector('#status').textContent==='Invalid native CAD document'")
        assert page.locator('#docname').inner_text()=='fixture.ezcad'
        assert json.loads(page.evaluate('JSON.stringify(model)'))==json.loads(payload)
        page.locator('#new').click()
        page.wait_for_function("document.querySelector('#docname').textContent==='Untitled part'")
        page.locator('#undo').click()
        assert page.evaluate('model.features.length===0 && history.length===0 && future.length===0')
        # A parameter-table round trip must preserve direct field bindings,
        # and unbinding must retain the evaluated physical dimension.
        page.evaluate("""async () => {
            const s={id:'ps',type:'sketch',kind:'rectangle',name:'Plate',x:0,y:0,w:25.4,h:25.4};
            const e={id:'pe',type:'extrude',name:'Base',sketch:'ps',distance:6.35};
            const p={id:'pp',type:'linear_pattern',name:'Pattern',source:'pe',axis:'X',count:2,spacing:50.8};
            await commit({version:1,units:'in',features:[s,e,p],parameters:{
                d9:{feature:'ps',field:'w',expression:'=2'},
                pitch:{feature:'pp',field:'spacing',expression:'=d9*2'}
            }},null);
            EZWorkbenches.parameters();
        }""")
        dialog=page.locator('#ez_workbench_dialog')
        assert dialog.locator('tr').filter(has_text='Pattern / spacing').locator('input').nth(0).input_value()=='pitch'
        assert dialog.locator('tr').filter(has_text='Pattern / spacing').locator('input').nth(1).input_value()=='=d9*2'
        dialog.get_by_role('button',name='Apply equations and rebuild').click()
        page.wait_for_function("document.querySelector('#ez_workbench_dialog').textContent.includes('Equations saved')")
        assert page.evaluate('Object.keys(model.parameters).sort()')==['d9','pitch']
        assert abs(page.evaluate('model.features[2].spacing')-101.6)<1e-8
        dialog.get_by_role('button',name='Reopen Parameters to edit again').click()
        row=dialog.locator('tr').filter(has_text='Pattern / spacing')
        row.locator('input[type=checkbox]').uncheck()
        dialog.get_by_role('button',name='Apply equations and rebuild').click()
        page.wait_for_function("document.querySelector('#ez_workbench_dialog').textContent.includes('Equations saved')")
        assert page.evaluate('Object.keys(model.parameters)')==['d9']
        assert abs(page.evaluate('model.features[2].spacing')-101.6)<1e-8
        dialog.get_by_role('button',name='Close',exact=True).click()
        # Legacy and table-entered equations may omit the equals prefix.
        page.evaluate("""async () => {
            const next=copy(model);
            next.parameters.d9.expression='1 1/2';
            next.parameters.d8={feature:'ps',field:'h',expression:'d9/2'};
            await commit(next,null);
            edit(model.features[0]);
        }""")
        assert page.locator('#f_offset').input_value()=='0'
        assert page.locator('#f_plane').input_value()=='XY'
        assert page.locator('#f_w').input_value()=='=1 1/2'
        assert page.locator('#f_h').input_value()=='=d9/2'
        page.locator('#f_x').fill('1/8')
        page.locator('#finish_sketch').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert page.evaluate('model.parameters.d9.expression')=='=1 1/2'
        assert page.evaluate('model.parameters.d8.expression')=='=d9/2'
        assert abs(page.evaluate('mesh.properties.volume')-.5625*25.4**3)<1e-4
        browser.close()
finally:
    server.terminate();server.wait(timeout=10)
