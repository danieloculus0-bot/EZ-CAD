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
        # A real hybrid workflow must expose fresh geometry controls immediately
        # after a commit, not only after reselecting the feature in the tree.
        import base64, json, tempfile
        import trimesh
        page.locator('#new').click();ready()
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        body=dict(id='beta-cut-body',type='mesh_body',name='Beta cut body',format='stl',
                  source=base64.b64encode(raw).decode(),size_mm=10)
        # The mesh placement and native base controls must honor imperial
        # display/input while retaining millimetres in the document.
        imperial=dict(version=1,units='in',features=[body])
        assert page.evaluate("(m)=>commit(m,m.features[0].id)",imperial)
        page.evaluate("edit(model.features[0])")
        assert page.locator('label[for="m_size_mm"]').inner_text()=='Longest dimension (in)'
        page.locator('#m_size_mm').fill('1/2')
        page.locator('#m_tx').fill('1 in')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('model.features[0].size_mm')-12.7)<1e-8
        assert abs(page.evaluate('model.features[0].tx')-25.4)<1e-8
        page.evaluate("addMeshBase()")
        assert page.locator('label[for="base_depth"]').inner_text()=='Thickness (in)'
        page.locator('#base_depth').fill('1/4')
        page.locator('#base_overlap').fill('1/32')
        page.locator('#base_apply').click();ready()
        assert abs(page.evaluate('model.features.at(-1).distance')-6.35)<1e-8
        assert page.evaluate('model.features[0].source')==body['source']
        fixture=dict(version=1,units='mm',features=[body])
        assert page.evaluate("(m)=>commit(m,m.features[0].id)",fixture)
        page.locator('#region_cut').click()
        page.locator('#cut_offset').fill('3')
        page.locator('#cut_apply').click();ready()
        assert page.evaluate("model.features.length")==2
        assert page.evaluate("mesh.hybrid.bodies.map(b=>Math.round(b.volume))")==[300,700]
        assert page.locator('#vol').inner_text()=='Not combined'
        assert page.locator('#solids').inner_text()=='—'
        # Edited body placement must not silently invalidate replay hashes.
        page.evaluate("edit(model.features[0])")
        assert page.locator('#m_tx').is_disabled()
        assert page.locator('#m_size_mm').is_disabled()
        assert page.locator('#m_operation').is_enabled()
        page.locator('#cancel').click()
        page.evaluate("selected=model.features[1].id;renderTree();renderForm()")
        # The selected new child must immediately support another edit.
        page.locator('#region_cut').click()
        assert page.locator('#cut_apply').is_visible()
        page.locator('#cut_cancel').click()
        page.locator('#undo').click();ready()
        assert page.evaluate("model.features.length")==1
        page.locator('#redo').click();ready()
        assert page.evaluate("model.features.length")==2
        page.locator('#export').click()
        page.locator('#hybrid_export_body').select_option('beta-cut-body')
        with page.expect_download() as d:page.locator('#hybrid_body_stl').click()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'body.stl'
            d.value.save_as(path)
            result=trimesh.load_mesh(path,process=True)
            assert result.is_volume
            assert abs(result.volume-300)<.001
        with page.expect_download() as d:page.locator('#hybrid_body_glb').click()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'body.glb'
            d.value.save_as(path)
            scene=trimesh.load_scene(path)
            assert len(scene.graph.nodes_geometry)==1
            result=trimesh.util.concatenate(scene.dump())
            assert result.is_volume
            assert abs(result.volume*1e9-300)<.001
        # Opening a validated project creates a new history scope. A failed
        # open must not discard the current geometry, title or undo stack.
        with page.expect_download() as d:page.locator('#save').click()
        with tempfile.TemporaryDirectory() as tmp:
            saved=Path(tmp)/'split_project.ezcad'
            d.value.save_as(saved)
            expected=json.loads(saved.read_text(encoding='utf-8'))
            assert expected['features'][0]['source']==body['source']
            page.locator('#new').click();ready()
            assert page.locator('#docname').inner_text()=='Untitled part'
            assert page.evaluate('history.length===0 && future.length===0')
            page.locator('#file').set_input_files(str(saved));ready()
            assert page.locator('#docname').inner_text()=='split_project.ezcad'
            assert page.evaluate('model')==expected
            assert page.evaluate('history.length===0 && future.length===0')
            page.locator('#undo').click()
            assert page.evaluate('model')==expected
            page.locator('#file').set_input_files({'name':'invalid.ezcad','mimeType':'application/json','buffer':b'{"version":999,"features":[]}'})
            page.wait_for_function("document.querySelector('#status').classList.contains('err')")
            assert page.evaluate('model')==expected
            assert page.locator('#docname').inner_text()=='split_project.ezcad'
        # End-to-end mixed mesh/native document: real UI commands, actual
        # rebuilds and actual explicit download/reopen, then edit both kinds.
        mixed=dict(version=1,units='mm',features=[
            dict(body,id='mixed-mesh',name='Mixed mesh'),
            dict(id='s1',type='sketch',name='Near sketch',kind='rectangle',plane='XY',x=0,y=0,w=8,h=8,offset=5),
            dict(id='e1',type='extrude',name='Near extrusion',sketch='s1',distance=10,operation='join'),
            dict(id='s2',type='sketch',name='Far sketch',kind='rectangle',plane='XY',x=30,y=0,w=6,h=6,offset=0),
            dict(id='e2',type='extrude',name='Far extrusion',sketch='s2',distance=4,operation='join')])
        assert page.evaluate("(m)=>commit(m,'mixed-mesh')",mixed)
        page.locator('#region_cut').click()
        page.locator('#cut_offset').fill('1')
        page.locator('#cut_keep').select_option('positive')
        page.locator('#cut_apply').click();ready()
        assert abs(page.evaluate('mesh.hybrid.bodies[0].volume')-900)<.001
        page.evaluate("edit(model.features[0])")
        page.locator('#m_operation').select_option('intersection')
        page.locator('#m_target').select_option('e1')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.hybrid.bodies[0].volume')-320)<.001
        with page.expect_download() as d:page.locator('#save').click()
        with tempfile.TemporaryDirectory() as tmp:
            saved=Path(tmp)/'mixed.ezcad'
            d.value.save_as(saved)
            expected=json.loads(saved.read_text(encoding='utf-8'))
            assert expected['features'][0]['source']==body['source']
            page.locator('#new').click();ready()
            # Force slow local file decoding: a stale "Geometry regenerated"
            # from New must not be mistaken for completed Open.
            page.evaluate("""()=>{
                window.originalFileText=File.prototype.text;
                File.prototype.text=async function(){
                    await new Promise(resolve=>setTimeout(resolve,350));
                    return window.originalFileText.call(this);
                };
            }""")
            page.locator('#file').set_input_files(str(saved))
            assert page.locator('#status').inner_text()=='Opening document…'
            ready()
            page.evaluate("()=>{File.prototype.text=window.originalFileText;delete window.originalFileText}")
            assert page.locator('#docname').inner_text()=='mixed.ezcad'
            assert page.evaluate('model')==expected
            assert page.evaluate('history.length===0 && future.length===0')
        page.get_by_text('Far extrusion',exact=True).dblclick()
        page.locator('#f_distance').fill('7')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.hybrid.cad_bounds[1][2]')-7)<1e-5
        assert abs(page.evaluate('mesh.hybrid.bodies[0].volume')-320)<.001
        page.evaluate("edit(model.features[0])")
        page.locator('#m_operation').select_option('separate')
        page.locator('#apply').click();ready()
        page.locator('#region_cut').click()
        page.locator('#cut_offset').fill('2')
        page.locator('#cut_keep').select_option('positive')
        page.locator('#cut_apply').click();ready()
        assert abs(page.evaluate('mesh.hybrid.bodies[0].volume')-800)<.001
        assert page.evaluate('model.features[0].source')==body['source']
        assert page.evaluate('model.features[4].distance')==7
        # Conversion availability follows the same conservative kernel gate.
        assert page.locator('#region_convert_faceted').is_enabled()
        assert page.locator('#region_convert_planar').is_enabled()
        page.locator('#region_convert_planar').click();ready()
        assert page.evaluate("model.features[0].type")=='faceted_brep'
        assert page.evaluate("model.features[0].mesh_source.source")==body['source']
        page.locator('#undo').click();ready()
        assert page.evaluate("model.features[0].type")=='mesh_body'
        opened=trimesh.creation.box(extents=[10]*3)
        opened.update_faces(list(range(11)))
        open_body=dict(body,id='open-mesh',source=base64.b64encode(opened.export(file_type='stl')).decode())
        assert page.evaluate("(m)=>commit(m,'open-mesh')",dict(version=1,units='in',features=[open_body]))
        for mode in ('faceted','planar','cylinder'):
            assert page.locator('#region_convert_'+mode).is_disabled()
        assert page.locator('#region_open').is_enabled()
        assert not errors,errors
        # Desktop shell: use a fresh page so prior fixture tabs do not affect assertions.
        desktop=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        desktop_errors=[];desktop.on('pageerror',lambda e:desktop_errors.append(str(e)))
        desktop.goto(url)
        def desktop_ready():
            desktop.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        assert desktop.locator('#ez_menu_file').is_visible()
        assert desktop.locator('#qa_undo').is_disabled()
        desktop.locator('#sample').click();desktop_ready()
        first=desktop.evaluate('JSON.stringify(model)')
        assert desktop.locator('#ez_doc_dirty').is_visible()
        assert desktop.locator('#qa_undo').is_enabled()
        desktop.locator('#ez_menu_file').click()
        desktop.locator('#ez_file_new').click();desktop_ready()
        assert desktop.locator('.ez-doc-tab').count()==2
        assert desktop.evaluate('model.features.length===0 && history.length===0')
        desktop.locator('[role=tab]').first.click();desktop_ready()
        assert desktop.evaluate('JSON.stringify(model)')==first
        desktop.locator('#qa_undo').click();desktop_ready()
        assert desktop.evaluate('model.features.length')==0
        desktop.keyboard.press('Control+y');desktop_ready()
        assert desktop.evaluate('JSON.stringify(model)')==first
        desktop.locator('#ez_menu_file').click()
        desktop.once('dialog',lambda dialog:dialog.accept('desktop-fixture.ezcad'))
        with desktop.expect_download() as saved:
            desktop.locator('#ez_file_save_as').click()
        assert saved.value.suggested_filename=='desktop-fixture.ezcad'
        assert desktop.locator('#ez_doc_dirty').is_hidden()
        desktop.locator('#ez_menu_file').click()
        assert desktop.locator('#ez_recent_0').inner_text().startswith('Recent: desktop-fixture.ezcad')
        desktop.locator('#ez_recent_0').click();desktop_ready()
        assert desktop.evaluate('JSON.stringify(model)')==first
        assert desktop.evaluate('history.length===0 && future.length===0')
        desktop.locator('#ez_menu_file').click();desktop.locator('#ez_file_close').click();desktop_ready()
        assert desktop.locator('.ez-doc-tab').count()==2
        assert not desktop_errors,desktop_errors
        desktop.close()
        browser.close()
        print('PASS: sketch edits, sample, sweep creation/edit/undo, native save, STEP export, no JS errors')
finally:
    server.terminate();server.wait(timeout=10)
