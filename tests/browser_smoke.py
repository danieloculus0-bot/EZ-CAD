"""Browser smoke test against the real local server."""
import subprocess, sys, time, urllib.request, math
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
        page.evaluate("model.units='mm'")  # Existing regression fixtures explicitly use metric.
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
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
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
        assert d.value.suggested_filename=='part.ezcad'
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('10');page.locator('#apply').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('5');page.locator('#f_offset').fill('30');page.locator('#apply').click();ready()
        page.locator('[data-feature="loft"]').click();page.locator('#apply').click();ready()
        assert abs(volume()-math.pi*10*(100+50+25))<.02
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('2');page.locator('#apply').click();ready()
        page.locator('[data-feature="path"]').click()
        page.locator('#f_path').fill('[[0,0,0],[0,0,20],[15,0,40],[30,0,45]]')
        page.locator('#f_curve').select_option('spline');page.locator('#apply').click();ready()
        page.locator('[data-feature="sweep"]').click()
        page.locator('#f_path_id').select_option(label='Path 1')
        page.locator('#apply').click();ready()
        assert 770 < volume() < 774
        # Reselect an existing chamfer on its pre-feature geometry.
        page.evaluate("""async () => {
            const s={id:'sel_s',type:'sketch',name:'Base',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            const e={id:'sel_e',type:'extrude',name:'Base extrusion',sketch:s.id,distance:10};
            const base={version:1,units:'mm',features:[s,e]};
            const data=await build(base);
            const edge=data.edge_refs.find(r=>r.kind==='LINE'&&Math.abs(r.measure-10)<1e-5);
            const f={id:'sel_c',type:'chamfer',name:'Picked chamfer',size:1,edges:'vertical',edge_refs:[edge]};
            await commit({...base,features:[s,e,f]},f.id);
            edit(model.features[2]);
        }""")
        committed_volume=page.evaluate('mesh.properties.volume')
        page.locator('#reselect_input').click()
        page.wait_for_function("document.querySelector('#status').textContent==='Feature input displayed; select edges or face'")
        assert abs(page.evaluate('selectionGeometry().properties.volume')-8000)<1e-6
        assert page.evaluate('mesh.properties.volume')==committed_volume
        # Find a visible different edge through the same viewport picking criteria.
        hit=page.evaluate("""() => {
            const data=selectionGeometry();
            for(let i=0;i<data.edges.length;i++){
                const ref=data.edge_refs[i];
                if(ref.kind!=='LINE'||Math.abs(ref.measure-10)>1e-5||same(ref,draft.edge_refs[0]))continue;
                const p=data.edges[i].map(v=>project(v));
                const a=p[0],b=p.at(-1),x=(a[0]+b[0])/2,y=(a[1]+b[1])/2,z=(a[2]+b[2])/2;
                if(z>=frontFace(x,y).z-Math.max(.2,1/view.zoom))return [x,y];
            }
            return null;
        }""")
        assert hit is not None
        page.locator('#clear_refs').click()
        page.locator('#canvas').click(position={'x':hit[0],'y':hit[1]})
        assert page.evaluate('draft.edge_refs.length')==1
        page.locator('#f_size').fill('2')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.volume')-7980)<1e-5
        assert page.evaluate('selectionGeometry()===mesh')
        # Solid intersection is a persistent, editable feature operation.
        page.evaluate("""async () => {
            const s={id:'is',type:'sketch',name:'Base',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            const e={id:'ie',type:'extrude',name:'Base extrusion',sketch:'is',distance:10};
            const t={id:'it',type:'sketch',name:'Intersection profile',kind:'rectangle',plane:'XY',offset:5,x:15,y:0,w:30,h:20};
            await commit({version:1,units:'mm',features:[s,e,t]},t.id);
        }""")
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_operation').select_option('intersect')
        page.locator('#f_distance').fill('10')
        page.locator('#apply').click();ready()
        assert abs(volume()-2000)<.02
        page.locator('#edit').click()
        assert page.locator('#f_operation').input_value()=='intersect'
        page.locator('#f_distance').fill('2')
        page.locator('#apply').click();ready()
        assert abs(volume()-800)<.02
        page.locator('#undo').click();ready()
        assert abs(volume()-2000)<.02
        # A symmetric extrusion is centered on its sketch plane, and editable.
        page.evaluate("""async () => {
            const s={id:'sym_s',type:'sketch',name:'Midplane',kind:'rectangle',plane:'XY',offset:5,x:0,y:0,w:40,h:20};
            await commit({version:1,units:'mm',features:[s]},s.id);
        }""")
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_extent').select_option('symmetric')
        page.locator('#f_distance').fill('10')
        page.locator('#apply').click();ready()
        assert abs(volume()-8000)<.02
        assert abs(page.evaluate('mesh.properties.center[2]')-5)<1e-6
        page.locator('#edit').click()
        assert page.locator('#f_extent').input_value()=='symmetric'
        page.locator('#f_extent').select_option('one_side')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.center[2]')-10)<1e-6
        page.locator('#undo').click();ready()
        assert abs(page.evaluate('mesh.properties.center[2]')-5)<1e-6
        # Independent extent distances use document units and survive feature edits.
        page.locator('#new').click();ready()
        page.evaluate("""async () => {
            const s={id:'two_s',type:'sketch',name:'Two sides profile',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            await commit({version:1,units:'in',features:[s]},s.id);
        }""")
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_extent').select_option('two_sides')
        page.locator('#f_distance').fill('1/2')
        page.locator('#f_reverse_distance').fill('1/4')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.volume')-15240)<1e-5
        assert abs(page.evaluate('mesh.properties.center[2]')-3.175)<1e-6
        page.locator('#edit').click()
        assert page.locator('#f_extent').input_value()=='two_sides'
        assert abs(float(page.locator('#f_reverse_distance').input_value())-.25)<1e-9
        page.locator('#f_taper').fill('5')
        page.locator('#apply').click();ready()
        assert page.evaluate('mesh.properties.volume')<15240
        page.locator('#undo').click();ready()
        assert abs(page.evaluate('mesh.properties.volume')-15240)<1e-5
        # Unequal chamfers remain editable with explicit selected-edge geometry.
        page.evaluate("""async () => {
            const s={id:'ac_s',type:'sketch',name:'Chamfer base',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            const e={id:'ac_e',type:'extrude',name:'Extrusion',sketch:s.id,distance:10};
            await commit({version:1,units:'mm',features:[s,e]},e.id);
        }""")
        page.locator('[data-feature="chamfer"]').click()
        page.locator('#f_chamfer_mode').select_option('two_distances')
        page.locator('#f_size').fill('2')
        page.locator('#f_size2').fill('4')
        page.evaluate("draft.edge_refs=[mesh.edge_refs.find(r=>r.kind==='LINE'&&Math.abs(r.measure-10)<1e-5)]")
        page.locator('#apply').click();ready()
        assert abs(volume()-7960)<.02
        page.locator('#edit').click()
        assert page.locator('#f_chamfer_mode').input_value()=='two_distances'
        page.locator('#f_chamfer_orientation').select_option('flipped')
        page.locator('#apply').click();ready()
        assert abs(volume()-7960)<.02
        page.locator('#edit').click()
        page.locator('#f_chamfer_mode').select_option('distance_angle')
        page.locator('#f_chamfer_angle').fill('45')
        page.locator('#apply').click();ready()
        assert abs(volume()-7980)<.02
        page.locator('#undo').click();ready()
        assert abs(volume()-7960)<.02
        # Timeline rollback is a view only, and invalid reorder preserves history.
        page.evaluate("""async () => {
            const s={id:'ts',type:'sketch',name:'Timeline base',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            const e={id:'te',type:'extrude',name:'Timeline extrude',sketch:'ts',distance:10};
            const c={id:'tc',type:'sketch',name:'Timeline bore',kind:'circle',plane:'XY',offset:0,x:0,y:0,r:2};
            const cut={id:'td',type:'extrude',name:'Timeline cut',sketch:'tc',distance:10,operation:'cut'};
            await commit({version:1,units:'mm',features:[s,e,c,cut]},e.id);
        }""")
        original=page.evaluate('JSON.stringify(model)')
        final_volume=page.evaluate('mesh.properties.volume')
        page.locator('#timeline_position').select_option('2')
        page.locator('#timeline_preview').click()
        page.wait_for_function("document.querySelector('#status').textContent==='History preview active'")
        assert abs(volume()-8000)<.02
        assert page.evaluate('JSON.stringify(model)')==original
        assert page.evaluate('mesh.properties.volume')==final_volume
        page.locator('#timeline_end').click()
        assert abs(volume()-final_volume)<.02
        page.locator('#timeline_up').click()
        assert 'must follow' in page.locator('#status').inner_text()
        assert page.evaluate('JSON.stringify(model)')==original
        page.get_by_text('Timeline bore',exact=True).click()
        page.locator('#timeline_up').click();ready()
        assert page.evaluate("model.features.map(f=>f.id)")==['ts','tc','te','td']
        assert abs(volume()-final_volume)<.02
        page.locator('#undo').click();ready()
        assert page.evaluate('JSON.stringify(model)')==original
        # A saved construction plane drives linked sketches and downstream geometry.
        page.evaluate("async ()=>await commit({version:1,units:'in',features:[]},null)")
        page.locator('[data-cad-tab=all]').click()
        page.locator('#construct_plane').click()
        page.locator('#f_offset').fill('1 1/2')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.datums[0].offset')-38.1)<1e-9
        page.locator('#new_sketch').click()
        page.locator('#use_datum').click()
        page.locator('[data-tool="rectangle"]').click()
        page.locator('#f_w').fill('2')
        page.locator('#f_h').fill('1')
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-cad-tab=all]').click()
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_distance').fill('1/2')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.center[2]')-44.45)<1e-6
        page.get_by_text('Offset Plane 1',exact=True).dblclick()
        page.locator('#f_offset').fill('2')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.center[2]')-57.15)<1e-6
        page.locator('#undo').click();ready()
        assert abs(page.evaluate('mesh.properties.center[2]')-44.45)<1e-6
        page.get_by_text('Offset Plane 1',exact=True).click()
        old=page.evaluate('JSON.stringify(model)')
        page.locator('#suppress').click()
        page.wait_for_function("document.querySelector('#status').textContent.includes('active construction plane')")
        assert page.evaluate('JSON.stringify(model)')==old
        page.locator('#timeline_down').click()
        assert 'must follow' in page.locator('#status').inner_text()
        assert page.evaluate('JSON.stringify(model)')==old
        assert not errors,errors
        browser.close()
        print('PASS: sketch edits, sample, sweep creation/edit/undo, native save, STEP export, no JS errors')
finally:
    server.terminate();server.wait(timeout=10)
