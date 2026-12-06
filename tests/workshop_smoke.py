"""Exercise workshop tools through the real local server and browser."""
import base64, json, math, os, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18765','--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18765/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path='/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':900},locale='en-US',accept_downloads=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.environ.get('EZCAD_TEST_BRIDGE')=='1':
            def backend(path,body):
                req=urllib.request.Request(url.rstrip('/')+path,data=body.encode(),headers={'Content-Type':'application/json'})
                try:r=urllib.request.urlopen(req)
                except urllib.error.HTTPError as e:r=e
                with r:return {'status':r.status,'body':base64.b64encode(r.read()).decode()}
            page.expose_function('testBackend',backend)
            bridge="<script>window.fetch=async(path,options)=>{const r=await window.testBackend(path,options.body);return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status})};</script>"
            html=(ROOT/'ezcad'/'index.html').read_text(encoding='utf-8').replace('<script>',bridge+'<script>',1).replace('<script src="/workshop.js"></script>','<script>'+(ROOT/'ezcad'/'workshop.js').read_text(encoding='utf-8')+'</script>')
            page.set_content(html)
        else:page.goto(url)
        page.evaluate("model.units='mm'")  # Existing regression fixtures explicitly use metric.
        # Real native preview references before and after an upstream edit.
        # The browser must highlight/deselect the same boundary despite moved
        # geometry, while refusing a different corner or replaced source ID.
        refs=page.evaluate("""async()=>{
            const part={version:1,features:[
                {id:'s',type:'sketch',kind:'rectangle',x:0,y:0,w:40,h:20},
                {id:'e',type:'extrude',sketch:'s',distance:10}]};
            const build=async()=>{const response=await fetch('/api/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:part})});if(!response.ok)throw Error('preview failed');return response.json()};
            const before=await build();
            part.features[0].w=65;part.features[1].distance=15;
            const after=await build();
            const old=before.edge_refs.find(r=>r.topology?.role.join(',')==='min,max,mid');
            const moved=after.edge_refs.find(r=>r.topology?.role.join(',')==='min,max,mid');
            const other=after.edge_refs.find(r=>r.topology?.role.join(',')==='max,max,mid');
            part.features[1].id='replacement';
            const replaced=(await build()).edge_refs.find(r=>r.topology?.role.join(',')==='min,max,mid');
            return {moved:same(old,moved),other:same(old,other),replaced:same(old,replaced),
                geometryChanged:JSON.stringify(old.center)!==JSON.stringify(moved.center)};
        }""")
        assert refs=={'moved':True,'other':False,'replaced':False,'geometryChanged':True},refs

        page.locator('[data-cad-tab=all]').click()
        def ready():page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=15000)
        def apply():page.locator('#apply').click();ready()
        def volume():return float(page.locator('#vol').inner_text().split()[0].replace(',',''))
        def tool(name):page.locator('[data-work="'+name+'"]').click()
        page.locator('[data-tool="rectangle"]').click();page.locator('#f_w').fill('100');page.locator('#f_h').fill('80');apply()
        page.locator('[data-feature="extrude"]').click();apply();assert abs(volume()-80000)<.01
        tool('hole');page.locator('#f_x').fill('10');page.locator('#f_hole_kind').select_option('counterbore');apply();assert abs(volume()-(80000-138*math.pi))<.02
        tool('linear_pattern');apply();assert abs(volume()-(80000-3*138*math.pi))<.02
        tool('mirror');apply();assert abs(volume()-(80000-4*138*math.pi))<.02
        page.locator('#fit').click()
        if os.environ.get('EZCAD_SCREENSHOT'):page.screenshot(path=os.environ['EZCAD_SCREENSHOT'])
        with page.expect_download() as d:page.locator('#sheet_export').click()
        assert d.value.suggested_filename=='drawing-a3.svg'
        page.on('dialog',lambda d:d.accept());page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        tool('sheet_metal');apply();assert abs(volume()-40*(140+4*math.pi))<.02
        with page.expect_download() as d:page.locator('#flat_export').click()
        assert d.value.suggested_filename=='flat-pattern.dxf'
        if os.environ.get('EZCAD_SHEET_SCREENSHOT'):page.screenshot(path=os.environ['EZCAD_SHEET_SCREENSHOT'])
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        part={'version':1,'features':[{'id':'s','name':'Sketch','type':'sketch','kind':'rectangle','x':0,'y':0,'w':10,'h':20},{'id':'e','name':'Extrude','type':'extrude','sketch':'s','distance':5}]}
        page.locator('#component_file').set_input_files({'name':'part.ezcad','mimeType':'application/json','buffer':json.dumps(part).encode()});apply();assert abs(volume()-1000)<.02
        page.locator('#component_file').set_input_files({'name':'part2.ezcad','mimeType':'application/json','buffer':json.dumps(part).encode()});page.locator('#f_tx').fill('20');apply();assert abs(volume()-2000)<.02
        assert page.locator('#solids').inner_text()=='2'
        page.locator('#new').click();ready()
        page.evaluate("model.units='mm'")
        page.locator('[data-tool="rectangle"]').click();page.locator('#f_w').fill('40');page.locator('#f_h').fill('20');apply()
        page.locator('[data-feature="extrude"]').click();apply()
        page.locator('#native_move_copy').click()
        page.locator('#f_tx').fill('60');page.locator('#move_action').select_option('copy');apply()
        assert page.locator('#solids').inner_text()=='2'
        assert abs(volume()-16000)<.02
        page.locator('#edit').click();page.locator('#f_tx').fill('20')
        page.locator('#apply').click()
        page.wait_for_function("document.querySelector('#status').classList.contains('err')")
        assert abs(volume()-16000)<.02
        page.locator('#cancel').click();page.locator('#undo').click();ready()
        assert abs(volume()-8000)<.02
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('[data-tool="rectangle"]').click();page.locator('#f_w').fill('40');page.locator('#f_h').fill('20');apply()
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_extent').select_option('symmetric');page.locator('#f_distance').fill('20');apply()
        assert abs(volume()-16000)<.02
        assert abs(page.evaluate('mesh.properties.center[2]'))<1e-6
        page.locator('#edit').click();page.locator('#f_extent').select_option('two_sided')
        page.locator('#f_distance').fill('12');page.locator('#f_back_distance').fill('3');apply()
        assert abs(volume()-12000)<.02
        assert abs(page.evaluate('mesh.properties.center[2]')-4.5)<1e-6
        page.locator('#undo').click();ready();assert abs(volume()-16000)<.02
        # Context commands use the exact selected sketch; browsing cannot
        # discard an unfinished feature. Renaming goes through native undo.
        sketch=page.locator('#tree .node').first
        sketch_id=page.evaluate("model.features[0].id")
        sketch.click(button='right')
        page.locator('#ez_model_context [data-command="extrude"]').click()
        assert page.evaluate("draft.type === 'extrude' && draft.sketch === model.features[0].id")
        draft_id=page.evaluate("draft.id")
        page.locator('#tree .node').last.click()
        assert page.evaluate("draft && draft.id")==draft_id
        assert 'Finish or cancel' in page.locator('#status').inner_text()
        page.locator('#cancel').click()
        previous_name=page.evaluate("model.features[0].name")
        sketch.click(button='right')
        page.once('dialog',lambda d:d.accept('Context sketch'))
        page.locator('#ez_model_context [data-command="rename"]').click()
        ready()
        assert page.evaluate("model.features[0].name")=='Context sketch'
        assert page.evaluate("model.features[0].id")==sketch_id
        assert abs(volume()-16000)<.02
        page.locator('#undo').click();ready()
        assert page.evaluate("model.features[0].name")==previous_name
        sketch.focus()
        page.keyboard.press('Shift+F10')
        assert page.locator('#ez_model_context').is_visible()
        page.keyboard.press('Escape')
        assert not page.locator('#ez_model_context').is_visible()
        # Typed native document workflow: create a real part, save it, place
        # that file into a separate assembly, and reopen the downloaded assembly.
        def new_native(kind):
            page.locator('#ez_menu_file').click()
            page.locator('#ez_file_new_'+kind).click()
            ready()
            assert page.locator('#docname').inner_text()=='Untitled '+kind
            assert page.evaluate('model.document_kind')==kind
            assert page.evaluate('model.units')=='in'

        new_native('part')
        page.locator('[data-cad-tab=all]').click()
        page.locator('#add_component').click()
        assert 'New Assembly' in page.locator('#status').inner_text()
        page.locator('[data-tool="rectangle"]').click()
        page.locator('#f_w').fill('2')
        page.locator('#f_h').fill('1')
        apply()
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_distance').fill('0.5')
        apply()
        assert abs(volume()-1)<1e-6
        with page.expect_download() as d:
            page.locator('#save').click()
        saved_part=d.value
        assert saved_part.suggested_filename=='part.EZpt'
        part_bytes=saved_part.path().read_bytes()
        part_doc=json.loads(part_bytes)
        assert part_doc['document_kind']=='part'
        source_id=part_doc['document_id']

        new_native('assembly')
        page.locator('[data-cad-tab=all]').click()
        page.locator('#component_file').set_input_files({
            'name':'part.EZpt','mimeType':'application/json','buffer':part_bytes})
        assert page.locator('#f_tx').is_disabled()
        apply()
        assert abs(volume()-1)<1e-6
        assert page.evaluate('model.features[0].grounded') is True
        assert page.evaluate('model.features[0].source_link.document_id')==source_id
        assert page.evaluate("['tx','ty','tz','rx','ry','rz'].every(k=>model.features[0][k]===0)")
        row=page.locator('#tree .node').first
        row.click(button='right')
        assert '✓' in page.locator('#ez_model_context [data-command=grounded]').inner_text()
        page.locator('#ez_model_context [data-command=grounded]').click()
        ready()
        assert page.evaluate('model.features[0].grounded') is False
        row.click(button='right')
        page.locator('#ez_model_context [data-command=grounded]').click()
        ready()
        assert page.evaluate('model.features[0].grounded') is True
        # Repeat the same native definition, preserving distinct occurrence IDs.
        page.locator('#component_file').set_input_files({
            'name':'part.EZpt','mimeType':'application/json','buffer':part_bytes})
        page.locator('#f_tx').fill('4')
        apply()
        assert abs(volume()-2)<1e-6
        assert page.evaluate('model.features[1].grounded') is False
        occurrence_ids=page.evaluate('model.features.map(f=>f.id)')
        # Pick a visible triangle on each occurrence using the real camera and
        # depth test, then exercise only normal mouse/keyboard events.
        page.locator('#fit').click()
        def visible_point(index):
            return page.evaluate("""index=>{
                const part=mesh.occurrence_meshes.find(p=>p.component===model.features[index].id);
                const rect=c.getBoundingClientRect();
                for(const t of part.triangles){
                    const pts=t.map(i=>project(part.vertices[i]));
                    const x=pts.reduce((a,p)=>a+p[0],0)/3,y=pts.reduce((a,p)=>a+p[1],0)/3;
                    if(x<25||y<25||x>rect.width-100||y>rect.height-40)continue;
                    if(frontFace(x,y,{face_meshes:mesh.occurrence_meshes}).hit?.component===part.component)
                        return [x+rect.left,y+rect.top];
                }
                throw Error('No visible triangle for occurrence');
            }""",index)
        def placement(index):
            return page.evaluate("i=>['tx','ty','tz','rx','ry','rz'].map(k=>model.features[i][k]||0)",index)
        fixed_before,free_before=placement(0),placement(1)
        x,y=visible_point(0)
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+30,y+15,steps=4);page.mouse.up()
        assert placement(0)==fixed_before and placement(1)==free_before
        assert 'grounded' in page.locator('#status').inner_text().lower()
        x,y=visible_point(1)
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+25,y+15,steps=4)
        assert placement(1)==free_before
        page.keyboard.press('Escape');page.mouse.up()
        assert placement(1)==free_before
        assert 'cancelled' in page.locator('#status').inner_text().lower()
        x,y=visible_point(1)
        dx,dy=35,15
        expected=page.evaluate("""([dx,dy])=>basis()[0].map((n,i)=>(n*dx-basis()[1][i]*dy)/view.zoom)""",[dx,dy])
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+dx,y+dy,steps=6)
        assert placement(1)==free_before
        page.mouse.up()
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        moved=placement(1)
        assert all(abs(moved[i]-free_before[i]-expected[i])<1e-5 for i in range(3)),(moved,free_before,expected)
        assert moved[3:]==free_before[3:] and placement(0)==fixed_before
        assert abs(volume()-2)<1e-6
        page.keyboard.press('Control+z');ready()
        assert placement(1)==free_before
        page.keyboard.press('Control+y');ready()
        assert placement(1)==moved
        assert page.evaluate('model.features.map(f=>f.id)')==occurrence_ids
        # Edit the source using ordinary UI, then switch back to the assembly.
        page.get_by_role('tab',name='part.EZpt',exact=True).click()
        page.locator('#tree .node').last.dblclick()
        page.locator('#f_distance').fill('0.75')
        apply()
        assert abs(volume()-1.5)<1e-6
        page.get_by_role('tab',name='Untitled assembly *',exact=True).click()
        page.wait_for_function("model.features.every(f=>Math.abs(f.document.features.find(x=>x.type==='extrude').distance-19.05)<1e-8)",timeout=15000)
        ready()
        assert abs(volume()-3)<1e-6
        assert page.evaluate('model.features.map(f=>f.id)')==occurrence_ids
        assert placement(1)==moved
        # Close the source so a moved revision can be located explicitly.
        page.get_by_role('button',name='Close part.EZpt',exact=True).click()
        row.click(button='right')
        page.locator('#ez_model_context [data-command=relink]').click()
        wrong=dict(part_doc,document_id='f'*32)
        page.locator('#assembly_relink_file').set_input_files({
            'name':'wrong.EZpt','mimeType':'application/json','buffer':json.dumps(wrong).encode()})
        page.wait_for_function("document.querySelector('#status').textContent.includes('Wrong source document identity')")
        assert abs(volume()-3)<1e-6
        # A valid revision uses the same document identity, not its filename.
        revised=json.loads(part_bytes)
        next(f for f in revised['features'] if f['type']=='extrude')['distance']=25.4
        row.click(button='right')
        page.locator('#ez_model_context [data-command=relink]').click()
        page.locator('#assembly_relink_file').set_input_files({
            'name':'renamed.EZpt','mimeType':'application/json','buffer':json.dumps(revised).encode()})
        page.wait_for_function("model.features.every(f=>f.source_link.filename==='renamed.EZpt')",timeout=15000)
        ready()
        assert abs(volume()-4)<1e-6
        assert page.evaluate('model.features.map(f=>f.id)')==occurrence_ids
        with page.expect_download() as d:
            page.locator('#save').click()
        saved_assembly=d.value
        assert saved_assembly.suggested_filename=='assembly.EZasm'
        assembly_bytes=saved_assembly.path().read_bytes()
        assembly=json.loads(assembly_bytes)
        assert assembly['document_kind']=='assembly'
        assert len(assembly['features'])==2
        assert assembly['features'][0]['grounded'] is True
        assert assembly['features'][0]['source_link']['document_id']==source_id

        new_native('part')
        page.locator('#file').set_input_files({
            'name':'wrong.EZpt','mimeType':'application/json','buffer':assembly_bytes})
        page.wait_for_function("document.querySelector('#status').textContent.includes('Filename does not match')")
        assert page.locator('#docname').inner_text()=='Untitled part'
        assert page.evaluate('model.features.length')==0

        page.locator('#file').set_input_files({
            'name':'assembly.EZasm','mimeType':'application/json','buffer':assembly_bytes})
        page.wait_for_function("document.querySelector('#docname').textContent==='assembly.EZasm'")
        ready()
        assert page.evaluate('model.document_kind')=='assembly'
        assert page.evaluate('model.features.map(f=>f.id)')==occurrence_ids
        assert page.evaluate('model.features[0].grounded') is True
        assert placement(1)==moved
        assert abs(volume()-4)<1e-6
        # Original plate/pin setup; the tested constraint interaction uses
        # real browser clicks and keyboard input, not injected constraint rows.
        plate={'version':1,'units':'in','features':[
            {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':40},
            {'id':'e','type':'extrude','sketch':'s','distance':12,'operation':'join'},
            {'id':'h','type':'hole','plane':'XY','x':0,'y':0,'offset':12,
             'diameter':12,'depth':12,'hole_kind':'plain','start':'surface','extent':'through_all'}]}
        pin={'version':1,'units':'in','features':[
            {'id':'s','type':'sketch','kind':'circle','plane':'XY','x':0,'y':0,'r':5},
            {'id':'e','type':'extrude','sketch':'s','distance':20,'operation':'join'}]}
        mate_fixture={'version':1,'units':'in','document_kind':'assembly','features':[
            {'id':'plate','name':'Plate','type':'component','document':plate,'grounded':True},
            {'id':'pin','name':'Pin','type':'component','document':pin,'grounded':False,'tx':60,'ty':0,'tz':0}]}
        page.locator('#file').set_input_files({'name':'insert-benchmark.EZasm','mimeType':'application/json','buffer':json.dumps(mate_fixture).encode()})
        page.wait_for_function("document.querySelector('#docname').textContent==='insert-benchmark.EZasm'")
        ready()
        page.locator('[data-cad-tab=all]').click()
        page.locator('#fit').click()
        page.locator('#assembly_mates').click()
        page.wait_for_function("document.querySelector('#mate_result')?.textContent.includes('Pick two faces')")
        # Direct planar command buttons, actual viewport face clicks, and exact
        # transient preview. Do not mutate the model on either preview/cancel.
        def planar_point(component):
            return page.evaluate("""component=>{
                const s=assemblyMateSession,rect=c.getBoundingClientRect();
                for(const f of s.faces.filter(f=>f.component===component&&f.kind==='PLANE'&&f.datum)){
                    for(const tri of f.triangles){
                        const pts=tri.map(i=>project(f.vertices[i]));
                        const x=pts.reduce((a,p)=>a+p[0],0)/3,y=pts.reduce((a,p)=>a+p[1],0)/3;
                        if(x<20||y<20||x>rect.width-100||y>rect.height-40)continue;
                        if(frontFace(x,y,{face_meshes:s.faces}).hit===f)return [x+rect.left,y+rect.top];
                    }
                }
                throw Error('No visible planar face for '+component);
            }""",component)
        for kind in ('mate','flush'):
            page.locator('[data-mate-command='+kind+']').click()
            for component in ('plate','pin'):
                x,y=planar_point(component)
                page.mouse.move(x,y)
                assert page.evaluate('assemblyMateSession.hover?.component')==component
                page.mouse.click(x,y)
            assert page.locator('#mate_kind').input_value()==kind
            page.locator('#mate_offset').fill('1/16')
            page.locator('#mate_quick_preview').click()
            page.wait_for_function("!document.querySelector('#mate_apply').disabled")
            assert page.evaluate('!model.mechanical_relationships')
            page.locator('#mate_reset').click()
            page.locator('#mate_rows button').filter(has_text='Remove').last.click()
        page.locator('[data-mate-command=insert]').click()
        def rim_point(component):
            return page.evaluate("""component=>{
                const s=assemblyMateSession,rect=c.getBoundingClientRect();
                for(const rim of s.rims.filter(r=>r.component===component)){
                    for(const p of rim.points){
                        const [x,y]=project(p);
                        if(x<20||y<20||x>rect.width-100||y>rect.height-40)continue;
                        if(pickAssemblyRim(s,x,y)===rim)return [x+rect.left,y+rect.top];
                    }
                }
                throw Error('No visible circular rim for '+component);
            }""",component)
        def pick_insert_pair():
            x,y=rim_point('plate')
            page.mouse.move(x,y)
            page.mouse.click(x,y)
            x,y=rim_point('pin')
            page.mouse.move(x,y)
            page.mouse.click(x,y)
            assert page.locator('#mate_kind').input_value()=='insert'
        pick_insert_pair()
        page.locator('#mate_flip').click()
        assert page.locator('#mate_flip').get_attribute('aria-pressed')=='true'
        page.locator('#mate_offset').fill('1/8')
        page.locator('#mate_quick_preview').click()
        page.wait_for_function("document.querySelector('#mate_result')?.textContent.includes('Remaining DOF: 1')")
        assert page.evaluate("!model.mechanical_relationships")
        page.locator('#mate_reset').click()
        pick_insert_pair()
        page.locator('#mate_flip').click()
        page.locator('#mate_offset').fill('1/4')
        page.locator('#mate_add').click()
        page.locator('#mate_preview').click()
        page.wait_for_function("document.querySelector('#mate_result')?.textContent.includes('Conflicting or unresolved')")
        assert page.locator('#mate_apply').is_disabled()
        assert page.evaluate("!model.mechanical_relationships")
        page.locator('#mate_rows button').filter(has_text='Remove').last.click()
        page.locator('#mate_preview').click()
        page.wait_for_function("document.querySelector('#mate_result')?.textContent.includes('Remaining DOF: 1')")
        page.locator('#mate_apply').click()
        ready()
        constraint=page.evaluate("model.mechanical_relationships.simultaneous.constraints[0]")
        assert constraint['kind']=='insert' and constraint['flip'] is True
        assert abs(constraint['offset_mm']-3.175)<1e-9
        assert constraint['datum_a']['edge_ref']['kind']=='CIRCLE'
        assert constraint['datum_b']['edge_ref']['kind']=='CIRCLE'
        # Nested workflow uses original independent source definitions and actual
        # UI insertion, disclosure, source editing, save/open and cycle rejection.
        import copy
        nested_part=copy.deepcopy(part_doc)
        nested_part['document_id']='1'*32
        nested_sub={'version':1,'units':'in','document_kind':'assembly','document_id':'2'*32,'features':[
            {'id':'leg','name':'Leg','type':'component','document':nested_part,'grounded':True,
             'source_link':{'document_id':'1'*32,'filename':'Leg.EZpt'}}]}
        sub_bytes=json.dumps(nested_sub).encode()
        # Avoid accumulating tabs from unrelated benchmarks.
        page.once('dialog',lambda d:d.accept())
        page.reload()
        ready()
        new_native('assembly')
        page.locator('[data-cad-tab=all]').click()
        for i in range(2):
            page.locator('#component_file').set_input_files({
                'name':'Frame.EZasm','mimeType':'application/json','buffer':sub_bytes})
            if i:page.locator('#f_tx').fill('6')
            apply()
        assert abs(volume()-2)<1e-6
        root_ids=page.evaluate('model.features.map(f=>f.id)')
        for _ in root_ids:
            page.locator('#tree .ez-occurrence-toggle').filter(has_text='▸').first.click()
        rows=page.locator('#tree .ez-occurrence-row')
        assert rows.count()==2
        assert rows.first.get_attribute('data-occurrence-path')!=rows.last.get_attribute('data-occurrence-path')
        rows.last.locator('.ez-occurrence-label').click()
        page.wait_for_function("document.querySelector('#docname').textContent==='Leg.EZpt'")
        ready()
        page.locator('#tree .node').last.dblclick()
        page.locator('#f_distance').fill('1')
        apply()
        assert abs(volume()-2)<1e-6
        page.get_by_role('tab',name='Untitled assembly *',exact=True).click()
        page.wait_for_function("model.features.every(f=>f.document.features[0].document.features.find(x=>x.type==='extrude').distance===25.4)")
        ready()
        assert abs(volume()-4)<1e-6
        assert page.evaluate('model.features.map(f=>f.id)')==root_ids
        with page.expect_download() as d:
            page.locator('#save').click()
        parent_bytes=d.value.path().read_bytes()
        # Placing a document into itself must never create even a draft.
        page.locator('#component_file').set_input_files({
            'name':'assembly.EZasm','mimeType':'application/json','buffer':parent_bytes})
        page.wait_for_function("document.querySelector('#status').textContent.includes('Circular assembly reference')")
        assert page.evaluate('draft===null')
        assert page.evaluate('model.features.map(f=>f.id)')==root_ids
        page.reload()
        ready()
        page.locator('#file').set_input_files({
            'name':'assembly.EZasm','mimeType':'application/json','buffer':parent_bytes})
        page.wait_for_function("document.querySelector('#docname').textContent==='assembly.EZasm'")
        ready()
        assert abs(volume()-4)<1e-6
        assert page.evaluate('model.features.map(f=>f.id)')==root_ids
        page.locator('#tree .ez-occurrence-toggle').first.click()
        assert page.locator('#tree .ez-occurrence-row').count()==1
        # Pattern a linked subassembly using its ordinary context menu.
        page.locator('#tree .node').first.click(button='right')
        page.locator('#ez_model_context [data-command=component_pattern]').click()
        page.locator('#cp_nx').fill('2')
        page.locator('#cp_ny').fill('2')
        page.locator('#cp_dx').fill('12')
        page.locator('#cp_dy').fill('8')
        page.locator('#cp_apply').click()
        page.wait_for_function("model.features.filter(f=>f.pattern_owner).length===3")
        ready()
        assert abs(volume()-10)<1e-6
        generated=page.evaluate("model.features.filter(f=>f.pattern_owner).map(f=>f.id)")
        page.locator('#tree .node').first.click(button='right')
        page.locator('#ez_model_context [data-command=edit_pattern_0]').click()
        page.locator('#cp_dx').fill('14')
        page.locator('#cp_apply').click()
        page.wait_for_function("model.component_patterns[0].dx===355.6")
        ready()
        assert page.evaluate("model.features.filter(f=>f.pattern_owner).map(f=>f.id)")==generated
        assert abs(volume()-10)<1e-6
        assert not errors, errors
        browser.close();print('PASS: workshop, nested linked assembly and associative component pattern')
finally:
    server.terminate();server.wait(timeout=10)
