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
        page.locator('[data-cad-tab=all]').click()
        def ready():page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=15000)
        def apply():page.locator('#apply').click();ready()
        def volume():return float(page.locator('#vol').inner_text().split()[0].replace(',',''))
        def tool(name):page.locator('[data-work="'+name+'"]').click()
        page.locator('#new_sketch').click()
        page.locator('#new_plane_offset').fill('10')
        page.locator('[data-plane="XZ"]').click()
        assert page.locator('#finish_sketch').is_disabled()
        page.locator('[data-profile="rectangle"]').click()
        assert page.locator('#f_plane').input_value()=='XZ'
        assert page.locator('#f_offset').input_value()=='10'
        page.locator('#f_w').fill('20');page.locator('#f_h').fill('10')
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-feature="extrude"]').click();apply()
        assert abs(volume()-2000)<.02
        page.get_by_text('Sketch 1',exact=True).dblclick()
        # A committed solid must remain visible and aligned to the active sketch.
        # Check actual canvas pixels, not just the presence of mesh data.
        def reference_pixels():
            return page.evaluate("""()=>{const im=ctx.getImageData(0,0,c.width,c.height).data;
                let count=0;for(let i=0;i<im.length;i+=4)if(im[i+3]>=120 &&
                    im[i+2]>im[i] && im[i+1]>im[i] && im[i]>45)count++;return count}""")
        assert page.evaluate("mode==='sketch' && mesh.triangles.length>0")
        assert reference_pixels()>100,'Solid disappeared while reopening sketch'
        box=page.locator('#canvas').bounding_box()
        corner=page.evaluate('sketchProject([10,5])');target=page.evaluate('sketchProject([15,5])')
        page.mouse.move(box['x']+corner[0],box['y']+corner[1]);page.mouse.down();page.mouse.move(box['x']+target[0],box['y']+target[1],steps=5);page.mouse.up()
        assert abs(float(page.locator('#f_w').input_value())-30)<.3
        page.locator('#finish_sketch').click();ready();assert abs(volume()-3000)<60
        committed=page.evaluate("JSON.stringify(model)")
        page.locator('#new_sketch').click()
        page.locator('#setup_on_face').click()
        face_point=page.evaluate("""()=>{for(const face of mesh.face_meshes||[]){
            if(face.ref.kind!=='PLANE')continue;
            for(const tri of face.triangles){const pts=tri.map(i=>project(face.vertices[i]));
                const p=[0,1].map(i=>pts.reduce((sum,v)=>sum+v[i],0)/3);
                if(p[0]<0||p[0]>W()||p[1]<0||p[1]>H())continue;
                const hit=frontFace(...p,mesh).hit;if(hit&&same(hit.ref,face.ref))return p;
            }}return null}""")
        assert face_point is not None
        page.mouse.click(box['x']+face_point[0],box['y']+face_point[1])
        assert page.evaluate("mode==='sketch' && !!draft.sketch_face && !!draft.face_source")
        assert reference_pixels()>100,'Solid disappeared on entering a face sketch'
        page.locator('[data-profile=circle]').click()
        assert reference_pixels()>100,'Solid disappeared when choosing a profile'
        assert page.evaluate("JSON.stringify(model)")==committed
        page.locator('#cancel_sketch').click()
        assert page.evaluate("mode==='model' && JSON.stringify(model)")==committed
        page.on('dialog',lambda d:d.accept());page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane="XY"]').click();page.locator('[data-profile="polygon"]').click()
        for pt in [[0,0],[20,.5],[20.5,10],[.5,10.5],[.2,.2]]:
            x,y=page.evaluate('(p)=>sketchProject(p)',pt);page.mouse.click(box['x']+x,box['y']+y)
        pts=json.loads(page.locator('#f_points').input_value());assert len(pts)==4,pts
        assert pts[0][1]==pts[1][1] and pts[1][0]==pts[2][0] and pts[2][1]==pts[3][1],pts
        page.locator('#finish_sketch').click();ready();page.locator('[data-feature="extrude"]').click();apply();assert volume()>1900
        # Direct viewport selection and inline driving dimensions, then downstream regeneration.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click()
        box=page.locator('#canvas').bounding_box()
        # Click the actual projected Top plane, not the legacy Properties button.
        x,y=page.evaluate("""()=>{const s=Math.max(.001,Math.min(W(),H())*.23/view.zoom);return project([-s/2,-s/2,0])}""")[:2]
        page.mouse.move(box['x']+x,box['y']+y);page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.type==='sketch' && draft.plane==='XY'")
        page.locator('[data-profile=rectangle]').click()
        # The Dimension ribbon command must select and place, not restart a profile.
        page.locator('#ribbon_sketch_dimension').click()
        edge=page.evaluate("()=>sketchProject([draft.x,draft.y-draft.h/2])")
        page.mouse.click(box['x']+edge[0],box['y']+edge[1])
        assert 'Click to place' in page.locator('#status').inner_text()
        page.mouse.click(box['x']+edge[0],box['y']+edge[1]+32)
        page.locator('#profile_inline_dimension').wait_for()
        page.locator('#profile_inline_dimension').press('Escape')
        assert page.evaluate("draft.w===60 && draft.h===40 && mode==='sketch'")
        # Double-click the rendered width dimension below the rectangle.
        x,y=page.evaluate("()=>{const p=sketchProject([draft.x,draft.y-draft.h/2]);return [p[0],p[1]+32]}")
        page.mouse.dblclick(box['x']+x,box['y']+y)
        inline=page.locator('#profile_inline_dimension');inline.wait_for();inline.fill('width=25');inline.press('Tab')
        page.wait_for_function("draft.w===25 && document.activeElement?.getAttribute('aria-label')==='Height'")
        inline.fill('height=width/2');inline.press('Enter')
        page.wait_for_function("Math.abs(draft.h-12.5)<1e-6 && !document.querySelector('#profile_inline_dimension')")
        def open_width():
            x,y=page.evaluate("()=>{const p=sketchProject([draft.x,draft.y-draft.h/2]);return [p[0],p[1]+32]}")
            page.mouse.dblclick(box['x']+x,box['y']+y)
            inline.wait_for()
        # A circular equation must reject without closing the editor or mutating either value.
        open_width()
        inline.fill('height');inline.press('Enter')
        page.wait_for_function("document.querySelector('#status').textContent.includes('Circular dimension reference')")
        assert inline.input_value()=='height'
        assert inline.evaluate("(e)=>document.activeElement===e && !e.readOnly")
        assert page.evaluate("draft.w===25 && draft.h===12.5")
        inline.press('Escape')
        assert page.evaluate("mode==='sketch' && draft.w===25")
        # Local undo and redo restore both the changed dimension and dependent formula result.
        open_width()
        inline.fill('30');inline.press('Enter')
        page.wait_for_function("draft.w===30 && draft.h===15 && !document.querySelector('#profile_inline_dimension')")
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        assert page.evaluate("mode==='sketch' && draft.w===25 && draft.h===12.5")
        page.keyboard.press('Control+y')
        assert page.evaluate("mode==='sketch' && draft.w===30 && draft.h===15")
        page.keyboard.press('Control+z')
        assert page.evaluate("draft.w===25 && draft.h===12.5")
        page.locator('#finish_sketch').click();ready()
        assert page.evaluate("model.parameters.width.field==='w' && Object.values(model.parameters).some(r=>r.expression==='=width/2')")
        assert page.locator('#tree [data-feature-id]').count()==1
        page.locator('[data-feature=extrude]').click()
        feature=page.locator('#native_feature_value');feature.wait_for();feature.fill('8')
        page.wait_for_function("document.querySelector('#native_feature_inline [role=status]')?.textContent==='Exact preview'")
        assert page.evaluate('model.features.length')==1
        # Drag the signed native extrusion manipulator. Exact preview remains
        # transient, and pointer displacement is measured along the projected normal.
        page.evaluate("setView('iso');draw()")
        handle=page.locator('#native_extrude_handle');handle.wait_for(state='visible')
        projected=page.evaluate("""()=>{const f=model.features.find(x=>x.id===draft.sketch);
            const frame=mesh.sketch_frames?.[f.id]||currentConstructionFrame(f);
            const a=project(frame.origin),b=project(frame.origin.map((v,i)=>v+frame.normal[i]));
            return [b[0]-a[0],b[1]-a[1]]}""")
        rect=handle.bounding_box();cx=rect['x']+rect['width']/2;cy=rect['y']+rect['height']/2
        page.mouse.move(cx,cy);page.mouse.down()
        page.mouse.move(cx+4*projected[0],cy+4*projected[1],steps=6);page.mouse.up()
        page.wait_for_function("Math.abs(parseLength(document.querySelector('#native_feature_value').value)-12)<.4")
        page.wait_for_function("document.querySelector('#native_feature_inline [role=status]')?.textContent==='Exact preview'")
        assert page.evaluate('model.features.length')==1
        feature.fill('8')
        feature.press('Enter');ready();assert abs(volume()-2500)<.02
        assert page.locator('#tree [data-feature-id]').count()==2
        assert page.locator('#tree .browser-expand').count()==1
        # Reopen the real equation-driven native file and change its driving dimension.
        with page.expect_download() as pending:
            page.locator('#save').click()
        formula_bytes=Path(pending.value.path()).read_bytes()
        page.locator('#new').click();ready()
        with page.expect_file_chooser() as opening:
            page.locator('#open').click()
        opening.value.set_files({'name':'formula-rectangle.ezcad','mimeType':'application/json','buffer':formula_bytes})
        ready()
        assert abs(volume()-2500)<.02
        page.get_by_text('Sketch 1',exact=True).dblclick()
        open_width()
        inline.fill('40');inline.press('Enter')
        page.wait_for_function("draft.w===40 && draft.h===20 && !document.querySelector('#profile_inline_dimension')")
        page.locator('#finish_sketch').click();ready()
        assert abs(volume()-6400)<.02
        assert page.evaluate("model.parameters.height.expression==='=width/2'")
        # Edit a native circle diameter through the displayed dimension.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click();page.locator('[data-profile=circle]').click()
        x,y=page.evaluate("()=>{const p=sketchProject([draft.x,draft.y]);return [p[0],p[1]+32]}")
        page.mouse.dblclick(box['x']+x,box['y']+y)
        inline=page.locator('#profile_inline_dimension');inline.wait_for();inline.fill('bore=10*2');inline.press('Enter')
        page.wait_for_function('Math.abs(draft.r-10)<1e-6 && !document.querySelector("#profile_inline_dimension")')
        page.locator('#finish_sketch').click();ready()
        assert page.evaluate("model.parameters.bore.display_factor===2 && model.parameters.bore.expression==='=10*2'")
        page.get_by_text('Sketch 1',exact=True).dblclick()
        page.locator('#finish_sketch').click();ready()
        assert page.evaluate("model.parameters.bore.display_factor===2 && model.parameters.bore.expression==='=10*2'")
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        # Owner regression: two rectangle modes keep the first click anchored
        # through mouse motion, width/height entry and subsequent canvas clicks.
        for tool, center in [('rectangle',False),('center_rectangle',True)]:
            page.locator('#new_sketch').click()
            page.locator('[data-plane=XY]').click()
            page.locator('[data-cad-tab=sketch]').click()
            family=page.locator('[data-ribbon-family=rectangle]')
            family.locator('.cad-split-toggle').click()
            page.get_by_role('menuitemradio',name='Center Rectangle' if center else 'Corner Rectangle',exact=True).click()
            assert family.locator('[data-tool='+tool+']').is_visible()
            assert page.evaluate("placementState(draft).mode")==('center' if center else 'corner')
            assert page.locator('[data-rectangle-mode='+tool+']').is_visible()
            box=page.locator('#canvas').bounding_box()
            first=[-24,-18] if not center else [12,10]
            def at(p):
                x,y=page.evaluate('(p)=>sketchProject(p)',p)
                return box['x']+x,box['y']+y
            page.mouse.click(*at(first))
            anchored=page.evaluate('placementState(draft).anchor')
            assert max(abs(a-b) for a,b in zip(anchored,first))<.3
            for target in [[20,8],[-10,-3],[32,25]]:
                page.mouse.move(*at(target))
                assert page.evaluate('placementState(draft).anchor')==anchored
                assert page.evaluate("""()=>{const s=placementState(draft);
                    const q=s.mode==='center'?[draft.x,draft.y]:
                        [draft.x-s.sign[0]*draft.w/2,draft.y-s.sign[1]*draft.h/2];
                    return q.every((v,i)=>Math.abs(v-s.anchor[i])<1e-8)}""")
            if center:
                # Type immediately after selecting the center, without clicking
                # the second point. Entry freezes rubber-band motion.
                page.keyboard.press('4')
            else:
                page.mouse.click(*at([32,25]))
            inline=page.locator('#profile_inline_dimension')
            inline.wait_for()
            if center:
                assert inline.input_value()=='4'
                assert page.evaluate("placementState(draft).phase")=='placed'
            inline.fill('40');inline.press('Tab')
            page.wait_for_function("draft.w===40 && document.activeElement?.getAttribute('aria-label')==='Height'")
            inline.fill('30');inline.press('Enter')
            page.wait_for_function("draft.h===30 && !document.querySelector('#profile_inline_dimension')")
            before=page.evaluate('JSON.stringify([draft.x,draft.y,draft.w,draft.h])')
            page.mouse.move(*at([-35,35]));page.mouse.click(*at([-35,35]))
            page.mouse.move(*at([0,-30]))
            assert page.evaluate('JSON.stringify([draft.x,draft.y,draft.w,draft.h])')==before
            assert page.evaluate("""()=>{const s=placementState(draft);
                const q=s.mode==='center'?[draft.x,draft.y]:
                    [draft.x-s.sign[0]*draft.w/2,draft.y-s.sign[1]*draft.h/2];
                return q.every((v,i)=>Math.abs(v-s.anchor[i])<1e-8)}""")
            page.keyboard.press('Escape')
            assert page.evaluate("mode==='sketch' && placementState(draft).phase==='inactive'")
            page.locator('#finish_sketch').click();ready()
            assert page.evaluate("model.features[0].kind==='rectangle' && model.features[0].w===40 && model.features[0].h===30")
            page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('[data-cad-tab=all]').click()
        # Inventor-style 3-point arc: start, end, then through-point. The
        # kernel's persistent entity order must remain start, through, end.
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_arc').click()
        box=page.locator('#canvas').bounding_box()
        arc_model=page.evaluate("JSON.stringify(model)")
        def arc_click(pt):
            x,y=page.evaluate('(p)=>sketchProject(p)',pt)
            page.mouse.click(box['x']+x,box['y']+y)
        arc_click([-20,0])
        arc_click([20,0])
        assert page.evaluate("draft.region_entities.length===0")
        # Moving over the chord must remain drawable without creating an arc.
        x,y=page.evaluate("sketchProject([0,0])")
        page.mouse.move(box['x']+x,box['y']+y)
        arc_click([0,15])
        arc=page.evaluate("draft.region_entities[0].arc")
        assert len(arc)==3,arc
        for actual,expected in zip(arc,[[-20,0],[0,15],[20,0]]):
            assert math.dist(actual,expected)<1,arc
        assert page.evaluate("JSON.stringify(model)")==arc_model
        page.locator('#cancel_sketch').click()
        assert page.evaluate("mode==='model' && JSON.stringify(model)")==arc_model
        # Multi-entity circle: D, select, place, enter, then finish a solver-backed sketch.
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_circle').click()
        def click_sketch(pt):
            x,y=page.evaluate('(p)=>sketchProject(p)',pt);page.mouse.click(box['x']+x,box['y']+y)
        click_sketch([0,0]);click_sketch([10,0])
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='3 DOF remaining'")
        # Draft history must never undo the underlying document, even with an empty stack.
        snapshot_js="""()=>JSON.stringify({entities:draft.region_entities,constraints:draft.region_constraints,
            construction:draft.region_construction,positions:draft.region_dimension_positions||{},
            parameters:draftParameterRows.get(draft)||{}})"""
        before=page.evaluate(snapshot_js)
        committed=page.evaluate("JSON.stringify(model)")
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        assert page.evaluate("mode==='sketch' && draft.region_entities.length===0")
        page.keyboard.press('Control+z')
        assert page.evaluate("JSON.stringify(model)")==committed
        page.keyboard.press('Control+Shift+z')
        assert page.evaluate(snapshot_js)==before
        page.locator('#entity_undo').click()
        assert page.evaluate("draft.region_entities.length===0")
        page.locator('#entity_redo').click()
        assert page.evaluate(snapshot_js)==before
        page.keyboard.press('d');click_sketch([10,0]);click_sketch([23,12])
        inline=page.locator('#sketch_inline_dimension');inline.wait_for();inline.fill('history_bore=24');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='radius' && Math.abs(c.value-12)<1e-6) && !document.querySelector('#sketch_inline_dimension')")
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='2 DOF remaining'")
        after=page.evaluate(snapshot_js)
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        assert page.evaluate(snapshot_js)==before
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='3 DOF remaining'")
        page.keyboard.press('Control+y')
        assert page.evaluate(snapshot_js)==after
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='2 DOF remaining'")
        # Moving the on-canvas annotation is a single independent history entry.
        x,y=page.evaluate("sketchProject(draft.region_dimension_positions[draft.region_constraints[0].parameter_id])")
        page.mouse.move(box['x']+x,box['y']+y);page.mouse.down()
        page.mouse.move(box['x']+x+35,box['y']+y-20,steps=8);page.mouse.up()
        moved=page.evaluate(snapshot_js)
        assert moved!=after
        old_state,new_state=json.loads(after),json.loads(moved)
        assert old_state.pop('positions')!=new_state.pop('positions')
        assert old_state==new_state
        page.keyboard.press('Control+z')
        assert page.evaluate(snapshot_js)==after
        page.keyboard.press('Control+y')
        assert page.evaluate(snapshot_js)==moved
        page.keyboard.press('Control+z')
        assert page.evaluate(snapshot_js)==after
        # A new committed gesture after undo invalidates redo; a construction line is
        # a separate transaction and cannot overwrite the recovered circle geometry.
        page.keyboard.press('Control+z')
        page.locator('#entity_construction').click()
        click_sketch([-20,-20]);click_sketch([-20,20])
        assert page.evaluate("draft.region_construction.length===1 && draft.region_constraints.length===0")
        assert page.locator('#entity_redo').is_disabled()
        page.locator('#entity_undo').click()
        assert page.evaluate(snapshot_js)==before
        page.locator('#canvas').focus();page.keyboard.press('d')
        click_sketch([10,0]);click_sketch([23,12])
        inline.wait_for();inline.fill('history_bore=24');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='radius' && Math.abs(c.value-12)<1e-6) && !document.querySelector('#sketch_inline_dimension')")
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='2 DOF remaining'")
        page.locator('#finish_sketch').click();ready()
        assert page.locator('#sketch_dof').is_hidden()
        assert page.evaluate("model.features.at(-1).region_constraints.some(c=>c.type==='radius' && Math.abs(c.value-12)<1e-6)")
        assert page.evaluate("model.parameters.history_bore.display_factor===2")
        # Drive distances and angles on independent geometry using the actual annotation editor.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click();page.locator('#multi_entity_start').click()
        page.locator('#entity_line').click()
        click_sketch([-20,0]);click_sketch([0,0]);page.locator('#entity_end').click()
        click_sketch([10,10]);click_sketch([25,25]);page.locator('#entity_end').click()
        page.locator('#entity_dimension').click();page.locator('#dim_mode_distance_x').click()
        click_sketch([-20,0]);click_sketch([25,25]);click_sketch([5,-28])
        inline=page.locator('#sketch_inline_dimension');inline.wait_for();inline.fill('40');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='distance_x' && c.value===40)")
        page.locator('#dim_mode_angle').click()
        p,q=page.evaluate("draft.region_entities.map(e=>[(e[0][0]+e[1][0])/2,(e[0][1]+e[1][1])/2])")
        click_sketch(p);click_sketch(q);click_sketch([0,35])
        inline=page.locator('#sketch_inline_dimension');inline.wait_for();inline.fill('60');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='angle' && c.value===60)")
        page.locator('#cancel_sketch').click()
        # Infer point-to-line and two-point horizontal dimensions from the actual canvas.
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        click_sketch([-25,0]);click_sketch([20,0]);page.locator('#entity_end').click()
        page.locator('#entity_circle').click()
        click_sketch([0,15]);click_sketch([4,15])
        click_sketch([25,28]);click_sketch([29,28])
        page.keyboard.press('d')
        click_sketch([0,15]);click_sketch([-10,0]);click_sketch([-25,9])
        inline=page.locator('#sketch_inline_dimension')
        inline.wait_for();assert inline.get_attribute('aria-label')=='Perpendicular distance'
        inline.fill('edge_offset=12');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='point_line_distance' && c.value===12) && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("""()=>{const [line,c]=draft.region_entities;
            const [a,b]=line,[x,y]=c.circle,dx=b[0]-a[0],dy=b[1]-a[1];
            return Math.abs(Math.abs((dx*(y-a[1])-dy*(x-a[0]))/Math.hypot(dx,dy))-12)<1e-6}""")
        page.keyboard.press('d')
        centers=page.evaluate("draft.region_entities.slice(1).map(e=>e.circle.slice(0,2))")
        click_sketch(centers[0]);click_sketch(centers[1])
        # Place above both endpoints, midway in screen X; this infers horizontal.
        x,y=page.evaluate("""(p)=>{const a=sketchProject(p[0]),b=sketchProject(p[1]);
            return [(a[0]+b[0])/2,Math.min(a[1],b[1])-35]}""",centers)
        page.mouse.move(box['x']+x,box['y']+y);page.mouse.click(box['x']+x,box['y']+y)
        inline.wait_for();inline.fill('30');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='distance_x' && c.value===30) && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("Math.abs(Math.abs(draft.region_entities[1].circle[0]-draft.region_entities[2].circle[0])-30)<1e-6")
        page.locator('#cancel_sketch').click()
        # Full diameter across a dashed construction axis (not an added material edge).
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click()
        page.locator('#entity_construction').click()
        click_sketch([0,-25]);click_sketch([0,25])
        page.locator('#entity_line').click()
        click_sketch([12,-10]);click_sketch([18,10])
        page.locator('#entity_end').click()
        page.locator('#entity_dimension').click()
        page.locator('#dim_mode_centerline_diameter').click()
        click_sketch([12,-10]);click_sketch([0,5]);click_sketch([0,-30])
        inline=page.locator('#sketch_inline_dimension');inline.wait_for()
        assert inline.get_attribute('aria-label')=='Diameter'
        inline.fill('rim_dia=30');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='centerline_diameter' && c.value===30) && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("Math.abs(draft.region_entities[0][0][0]-15)<1e-6 && draft.region_entities.length===1 && draft.region_construction.length===1")
        page.locator('#entity_undo').click()
        assert page.evaluate("draft.region_constraints.length===0 && Math.abs(draft.region_entities[0][0][0]-12)<.5")
        # Dimension the dashed reference itself, then rotate it with a persistent angle.
        page.locator('#entity_dimension').click()
        page.locator('#dim_mode_construction_length').click()
        click_sketch([0,5]);click_sketch([-20,0])
        inline.wait_for();inline.fill('axis_length=35');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='construction_length' && c.value===35) && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("""()=>{const [a,b]=draft.region_construction[0];
            return Math.abs(Math.hypot(b[0]-a[0],b[1]-a[1])-35)<1e-6 && draft.region_entities.length===1}""")
        page.locator('#dim_mode_construction_angle').click()
        midpoint=page.evaluate("draft.region_construction[0].reduce((p,q)=>[p[0]+q[0]/2,p[1]+q[1]/2],[0,0])")
        click_sketch(midpoint);click_sketch([-15,-20])
        inline.wait_for();inline.fill('0');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='construction_angle' && c.value===0) && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("""()=>{const [a,b]=draft.region_construction[0];
            return Math.abs(b[0]-a[0]-35)<1e-6 && Math.abs(b[1]-a[1])<1e-6}""")
        page.locator('#cancel_sketch').click()
        # Dynamic line input: draw by keyboard after selecting only the start point.
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        click_sketch([0,0])
        length=page.locator('#live_line_length');angle=page.locator('#live_line_angle')
        length.wait_for();length.fill('side_length=20');length.press('Tab')
        assert page.evaluate("document.activeElement.id==='live_line_angle'")
        angle.fill('45');angle.press('Enter')
        page.wait_for_function("draft.region_constraints?.some(c=>c.type==='line_angle' && c.value===45)")
        assert page.evaluate("""()=>{const [a,b]=draft.region_entities[0];
            return Math.abs(Math.hypot(b[0]-a[0],b[1]-a[1])-20)<1e-6
                && Math.abs(Math.atan2(b[1]-a[1],b[0]-a[0])*180/Math.PI-45)<1e-6}""")
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='2 DOF remaining'")
        # Hold the real solver response; Escape must invalidate the pending edit.
        before=page.evaluate("JSON.stringify([draft.region_entities,draft.region_constraints])")
        page.evaluate("""()=>{const original=window.fetch;window.lineCancel={ready:false,returned:false};
            window.fetch=async(path,options)=>{const response=await original(path,options);
                if(path==='/api/sketch-constraints' && JSON.parse(options.body).segments.length===2){
                    await new Promise(resolve=>{window.lineCancel.release=resolve;window.lineCancel.ready=true});
                    window.lineCancel.returned=true;window.fetch=original;
                }return response}}""")
        length.wait_for();length.fill('10');length.press('Enter')
        page.wait_for_function("window.lineCancel.ready")
        length.press('Escape')
        page.evaluate("window.lineCancel.release()")
        page.wait_for_function("window.lineCancel.returned")
        page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
        assert page.evaluate("JSON.stringify([draft.region_entities,draft.region_constraints])")==before
        assert page.evaluate("mode==='sketch'")
        page.locator('#entity_end').click()
        assert page.locator('#live_line_dimensions').count()==0
        page.locator('#cancel_sketch').click()
        # Click an existing dimension into another dimension's equation.
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_circle').click()
        click_sketch([-25,0]);click_sketch([-18,0])
        click_sketch([25,0]);click_sketch([32,0])
        page.keyboard.press('d');click_sketch([-18,0]);click_sketch([-35,20])
        inline=page.locator('#sketch_inline_dimension')
        inline.wait_for();inline.fill('source_dia=14');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.length===1 && !document.querySelector('#sketch_inline_dimension')")
        second=page.evaluate("draft.region_entities[1].circle")
        click_sketch([second[0]+second[2],second[1]]);click_sketch([35,20])
        inline.wait_for()
        first_label=page.evaluate("sketchProject(draft.region_dimension_positions[draft.region_constraints[0].parameter_id])")
        page.mouse.click(box['x']+first_label[0],box['y']+first_label[1])
        assert inline.input_value()=='=source_dia'
        inline.press('End');inline.press('*');inline.press('2');inline.press('Enter')
        page.wait_for_function("draft.region_constraints?.length===2 && !document.querySelector('#sketch_inline_dimension')")
        assert page.evaluate("Math.abs(draft.region_entities[1].circle[2]-14)<1e-6")
        page.locator('#finish_sketch').click();ready()
        assert page.evaluate("Object.values(model.parameters||{}).some(r=>r.expression==='=source_dia*2')")
        # Share one consumed sketch without copying its native definition.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'shared_s',type:'sketch',name:'Reusable profile',kind:'rectangle',plane:'XY',x:0,y:0,w:20,h:10,offset:0},
            {id:'shared_e',type:'extrude',name:'First extrusion',sketch:'shared_s',distance:10,operation:'join'}
        ]},null)""");ready()
        tree=page.locator('#tree')
        profile=tree.locator('[data-feature-id=shared_s][data-browser-role=definition]')
        assert profile.get_attribute('data-parent-feature-id')=='shared_e'
        disclosure=tree.locator('[data-feature-id=shared_e] .browser-expand')
        disclosure.focus();disclosure.press('Enter')
        assert disclosure.get_attribute('aria-expanded')=='false'
        assert profile.is_hidden()
        disclosure.press('Space')
        assert disclosure.get_attribute('aria-expanded')=='true'
        assert profile.is_visible()
        profile.dblclick()
        assert profile.is_visible()
        disclosure.click()
        assert disclosure.get_attribute('aria-expanded')=='true'
        assert page.evaluate("draft.id==='shared_s' && mode==='sketch'")
        page.locator('#cancel_sketch').click()
        profile.click(button='right')
        page.get_by_role('menuitem',name='Share sketch',exact=True).click();ready()
        assert profile.get_attribute('data-parent-feature-id') is None
        assert tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').count()==1
        assert page.evaluate("model.features[0].browser_shared===true")
        profile.click(button='right')
        page.get_by_role('menuitem',name='Extrude this sketch',exact=True).click()
        page.locator('#f_distance').fill('-5')
        page.locator('#apply').click();ready()
        assert page.evaluate("model.features.filter(f=>f.type==='sketch').length===1 && model.features.filter(f=>f.type==='extrude').every(f=>f.sketch==='shared_s')")
        assert tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').count()==2
        assert abs(volume()-3000)<.02
        # Edit the one definition through its second feature alias.
        tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').last.dblclick()
        page.locator('#f_w').fill('30');page.locator('#finish_sketch').click();ready()
        assert abs(volume()-4500)<.02
        assert tree.locator('[data-feature-id=shared_s][data-browser-role=definition]').count()==1
        # Visibility changes the rendered sketch, not native geometry or feature identities.
        profile.click()
        hidden_canvas=page.locator('#canvas').evaluate("(c)=>c.toDataURL()")
        profile.click(button='right')
        page.get_by_role('menuitem',name='Show sketch',exact=True).click();ready()
        assert tree.locator('[data-feature-id=shared_s][data-sketch-visible=true]').count()==3
        assert page.locator('#canvas').evaluate("(c)=>c.toDataURL()")!=hidden_canvas
        assert abs(volume()-4500)<.02
        # Select the actual visible outline, then double-click it to edit the existing definition.
        tree.locator('[data-feature-id=shared_e]').click()
        x,y=page.evaluate("project([0,5,0])")[:2]
        page.mouse.move(box['x']+x,box['y']+y)
        page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("selected==='shared_s' && !draft")
        page.mouse.dblclick(box['x']+x,box['y']+y)
        assert page.evaluate("draft.id==='shared_s' && mode==='sketch'")
        page.locator('#cancel_sketch').click()
        # Save and reopen using the actual native file controls, not commit injection.
        identities=page.evaluate("model.features.map(f=>f.id)")
        with page.expect_download() as pending:
            page.locator('#save').click()
        saved=pending.value
        native_bytes=Path(saved.path()).read_bytes()
        assert json.loads(native_bytes)['features'][0]['browser_shared'] is True
        assert json.loads(native_bytes)['features'][0]['browser_visible'] is True
        page.locator('#new').click();ready()
        assert page.evaluate("model.features.length===0")
        with page.expect_file_chooser() as opening:
            page.locator('#open').click()
        opening.value.set_files({'name':'shared-profile.ezcad','mimeType':'application/json','buffer':native_bytes})
        ready()
        assert page.evaluate("model.features.map(f=>f.id)")==identities
        assert page.evaluate("model.features[0].browser_shared===true")
        assert tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').count()==2
        assert abs(volume()-4500)<.02
        assert tree.locator('[data-feature-id=shared_s][data-sketch-visible=true]').count()==3
        tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').last.click(button='right')
        page.get_by_role('menuitem',name='Hide sketch',exact=True).click();ready()
        assert tree.locator('[data-feature-id=shared_s][data-sketch-visible=false]').count()==3
        assert abs(volume()-4500)<.02
        # Edit through the reopened alias and prove both downstream features regenerate.
        tree.locator('[data-feature-id=shared_s][data-browser-role=reference]').last.dblclick()
        page.locator('#f_w').fill('40');page.locator('#finish_sketch').click();ready()
        assert abs(volume()-6000)<.02
        assert page.evaluate("model.features.map(f=>f.id)")==identities
        # Convert a free line to construction, undo, and convert back.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        click_sketch([-20,-15]);click_sketch([20,-15]);page.locator('#entity_end').click()
        page.locator('#entity_to_construction').click();click_sketch([0,-15])
        assert page.evaluate("draft.region_entities.length===0 && draft.region_construction.length===1")
        page.locator('#entity_undo').click()
        assert page.evaluate("draft.region_entities.length===1 && draft.region_construction.length===0")
        page.locator('#entity_to_construction').click();click_sketch([0,-15])
        page.locator('#entity_to_profile').click();click_sketch([0,-15])
        assert page.evaluate("draft.region_entities.length===1 && draft.region_construction.length===0")
        page.locator('#cancel_sketch').click()
        # Select a native revolve axis from visible sketch geometry.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'revolve_s',type:'sketch',name:'Revolve profile',kind:'regions',plane:'XY',
             regions:[{id:'r',outer:[[2,0],[4,0],[4,5],[2,5]],holes:[]}],
             region_construction:[[[1,-5],[1,10]]]}
        ]},'revolve_s')""");ready()
        page.locator('[data-feature=revolve]').click()
        assert page.evaluate("draft.axis_ref?.kind==='construction' && draft.axis_ref.index===0")
        page.locator('#revolve_pick_axis').click()
        page.evaluate("setView('top');draw()")
        box=page.locator('#canvas').bounding_box()
        x,y=page.evaluate("project([1,8,0]).slice(0,2)")
        page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.axis_ref?.index===0")
        page.locator('#apply').click();ready();assert abs(volume()-40*math.pi)<.02
        # Drill directly on the top face of a 40 x 30 x 10 plate.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'hole_s',type:'sketch',name:'Plate',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:30,offset:0},
            {id:'hole_e',type:'extrude',sketch:'hole_s',distance:10,operation:'join'}
        ]},null)""");ready()
        page.evaluate("setView('top');fit()")
        page.locator('[data-work=hole]').click()
        page.locator('#hole_pick_center').click()
        box=page.locator('#canvas').bounding_box()
        x,y=page.evaluate("project([8,4,10]).slice(0,2)")
        page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.plane==='XY' && draft.extent==='through_all' && Math.abs(draft.x-8)<.4 && Math.abs(draft.y-4)<.4")
        page.locator('#native_feature_value').fill('4')
        page.locator('#apply').click();ready()
        assert abs(volume()-(12000-40*math.pi))<.05
        # Delete an unbound profile line through its viewport context menu.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        click_sketch([-20,-15]);click_sketch([20,-15]);page.locator('#entity_end').click()
        x,y=page.evaluate("sketchProject([0,-15])")
        page.mouse.click(box['x']+x,box['y']+y,button='right')
        page.get_by_role('menuitem',name='Delete geometry',exact=True).click()
        assert page.evaluate("draft.region_entities.length===0")
        page.locator('#entity_undo').click()
        assert page.evaluate("draft.region_entities.length===1")
        page.locator('#cancel_sketch').click()
        # All three origin planes must be separately clickable from the same isometric view.
        for expected,world in [('XY',[-.5,-.5,0]),('XZ',[.5,0,.5]),('YZ',[0,.5,.5])]:
            page.locator('#new_sketch').click()
            x,y=page.evaluate("""(v)=>{const s=Math.max(.001,Math.min(W(),H())*.23/view.zoom);return project(v.map(n=>n*s))}""",world)[:2]
            page.mouse.click(box['x']+x,box['y']+y)
            assert page.evaluate('draft.plane')==expected
            page.locator('#cancel_sketch').click()
        # Select an origin plane through the left browser without the Properties form.
        page.locator('.tree .origin summary').click()
        page.locator('[data-browser-plane=XZ]').click()
        assert page.evaluate("draft.type==='sketch' && draft.plane==='XZ'")
        assert page.locator('#tree .sketch-draft-node').is_visible()
        page.locator('#cancel_sketch').click()
        # Construction plane picking must retain the real datum reference.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'wp',type:'datum_plane',name:'Work plane 1',plane:'XY',offset:40}
        ]},null)""");ready()
        page.locator('#new_sketch').click()
        x,y=page.evaluate("project(mesh.datums.find(d=>d.id==='wp').origin)")[:2]
        page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.type==='sketch' && draft.datum_ref==='wp'")
        page.locator('#cancel_sketch').click()
        # Pick a solid face directly, without activating a separate Properties command.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'remote_s',type:'sketch',name:'Offset plate',kind:'rectangle',plane:'XY',x:120,y:0,w:30,h:20,offset:0},
            {id:'remote_e',type:'extrude',name:'Offset extrusion',sketch:'remote_s',distance:10}
        ]},null)""");ready()
        page.locator('#new_sketch').click()
        x,y=page.evaluate('project([120,0,10])')[:2]
        page.mouse.move(box['x']+x,box['y']+y);page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.type==='sketch' && draft.face_source==='remote_e' && draft.sketch_face.kind==='PLANE'")
        page.locator('#cancel_sketch').click()
        # Exercise real projection controls, no injected geometry receipts.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'ps',type:'sketch',name:'Projection base',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20,offset:0},
            {id:'pe',type:'extrude',name:'Projection extrusion',sketch:'ps',distance:10}
        ]},null)""");ready()
        page.locator('#new_sketch').click()
        page.locator('#new_plane_offset').fill('20')
        page.locator('[data-plane=XY]').click()
        page.locator('#ribbon_project_geometry').click()
        page.locator('#projection_edge').wait_for()
        ids=page.evaluate("mesh.edge_refs.map((r,i)=>[r,i]).filter(([r])=>r.topology?.role?.[2]==='max').map(([,i])=>String(i))")
        assert len(ids)==4
        for idx in ids:
            page.locator('#projection_edge').select_option(idx)
            page.locator('#projection_add').click()
        page.locator('#projection_profile').check()
        assert page.locator('#f_points').is_disabled()
        page.locator('#finish_sketch').click();ready()
        sketch_id=page.evaluate('selected')
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_distance').fill('5');apply()
        assert abs(volume()-12000)<.02
        page.get_by_text('Projection base',exact=True).dblclick()
        page.locator('#f_w').fill('60');apply()
        assert abs(volume()-18000)<.02
        page.evaluate("(id)=>edit(model.features.find(f=>f.id===id))",sketch_id)
        page.locator('#projection_break').click()
        page.wait_for_function("document.querySelector('#status').textContent.startsWith('Link broken in draft')")
        assert page.locator('#f_points').is_enabled()
        page.locator('#finish_sketch').click();ready()
        page.get_by_text('Projection base',exact=True).dblclick()
        page.locator('#f_w').fill('80');apply()
        assert abs(volume()-22000)<.02
        # Native multi-entity rectangle: shape before size, atomic history, equations,
        # stable region identity, actual Save/Open and downstream solid regeneration.
        page.locator('#new').click();ready()
        assert page.evaluate("model.units==='in'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_rect').click()
        click_sketch([-20,-12]);click_sketch([20,12])
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='4 DOF remaining'")
        assert page.evaluate("draft.region_entities.length===4 && draft.region_constraints.length===8")
        rect_before=page.evaluate(snapshot_js)
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        assert page.evaluate("draft.region_entities.length===0 && draft.region_constraints.length===0")
        page.keyboard.press('Control+y')
        assert page.evaluate(snapshot_js)==rect_before
        def rect_dimension(edge,placement,value,existing=False):
            page.locator('#canvas').focus();page.keyboard.press('d')
            mid=page.evaluate("(i)=>draft.region_entities[i][0].map((v,j)=>(v+draft.region_entities[i][1][j])/2)",edge)
            click_sketch(mid)
            if not existing:click_sketch(placement)
            field=page.locator('#sketch_inline_dimension');field.wait_for()
            field.fill(value);field.press('Enter')
            page.wait_for_function("!document.querySelector('#sketch_inline_dimension')")
        rect_dimension(0,[0,-32],'frame_width=2')
        rect_dimension(1,[45,0],'frame_height=frame_width/2')
        page.wait_for_function("document.querySelector('#sketch_dof').textContent==='2 DOF remaining'")
        def rect_size(w,h):
            assert page.evaluate("""([w,h])=>{const e=draft.region_entities;
                return e.length===4 && e.every((a,i)=>a[1].every((v,j)=>Math.abs(v-e[(i+1)%4][0][j])<1e-6))
                && e.every((a,i)=>Math.abs(a[0][i%2?0:1]-a[1][i%2?0:1])<1e-6)
                && e.every((a,i)=>Math.abs(Math.hypot(a[1][0]-a[0][0],a[1][1]-a[0][1])-(i%2?h:w))<1e-5)}""",[w,h])
        rect_size(50.8,25.4)
        rect_after=page.evaluate(snapshot_js)
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        assert page.evaluate("draft.region_constraints.filter(c=>c.type==='length').length===1")
        page.keyboard.press('Control+y')
        assert page.evaluate(snapshot_js)==rect_after
        page.locator('#finish_sketch').click();ready()
        sk_id=page.evaluate('selected')
        region_id=page.evaluate("model.features.find(f=>f.id===selected).regions[0].id")
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/2');apply()
        assert abs(volume()-1)<1e-5,volume()
        ex_id=page.evaluate('selected')
        with page.expect_download() as pending:
            page.locator('#save').click()
        rect_bytes=Path(pending.value.path()).read_bytes()
        page.locator('#new').click();ready()
        with page.expect_file_chooser() as opening:
            page.locator('#open').click()
        opening.value.set_files({'name':'history-frame.ezcad','mimeType':'application/json','buffer':rect_bytes})
        ready()
        assert abs(volume()-1)<1e-5
        page.get_by_text('Sketch 1',exact=True).dblclick()
        page.locator('#entity_line').wait_for()
        rect_size(50.8,25.4)
        assert page.locator('#entity_undo').is_disabled()
        rect_dimension(0,None,'3',existing=True)
        rect_size(76.2,38.1)
        page.locator('#canvas').focus();page.keyboard.press('Control+z')
        rect_size(50.8,25.4)
        page.keyboard.press('Control+y')
        rect_size(76.2,38.1)
        page.locator('#finish_sketch').click();ready()
        assert abs(volume()-2.25)<1e-5,volume()
        assert page.evaluate("""([s,e,r])=>model.features.some(f=>f.id===s&&f.regions[0].id===r)
            && model.features.some(f=>f.id===e&&f.sketch===s)
            && model.parameters.frame_height.expression==='=frame_width/2'""",[sk_id,ex_id,region_id])
        # Independent inclined support: a closed right-triangular profile, drawn freely.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        for pt in [[-20,-15],[20,-15],[-20,15],[-20,-15]]:
            click_sketch(pt)
        page.locator('#entity_end').click()
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('8');apply()
        assert abs(volume()-4800)<80,volume()
        # Independent two-hole layout in one closed multi-region sketch.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_rect').click()
        click_sketch([-30,-20]);click_sketch([30,20])
        page.locator('#entity_circle').click()
        click_sketch([-15,0]);click_sketch([-10,0])
        click_sketch([15,0]);click_sketch([20,0])
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('6');apply()
        assert abs(volume()-6*(2400-50*math.pi))<100,volume()
        # Independent stepped wineglass: closed hollow section, foot and stem, graphical axis.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click()
        page.locator('#entity_construction').click()
        click_sketch([0,-40]);click_sketch([0,40])
        page.locator('#entity_line').click()
        for pt in [[0,-30],[14,-30],[14,-25],[5,-25],[5,-10],[24,-10],
                   [24,20],[19,20],[19,-5],[0,-5],[0,-30]]:
            click_sketch(pt)
        page.locator('#entity_end').click()
        page.locator('#finish_sketch').click();ready()
        sketch_id=page.evaluate("selected")
        assert page.evaluate("model.features.find(f=>f.id===selected).region_construction.length===1")
        page.locator('[data-feature=revolve]').click()
        page.locator('#revolve_pick_axis').click()
        x,y=page.evaluate("project([0,32,0])")[:2]
        page.mouse.move(box['x']+x,box['y']+y)
        page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate("draft.axis_ref.kind==='construction' && draft.axis_ref.index===0")
        page.locator('#f_angle').fill('360');apply()
        expected=math.pi*(14**2*5+5**2*15+24**2*30-19**2*25)
        assert abs(volume()-expected)<expected*.025,volume()
        assert page.evaluate("(id)=>model.features.at(-1).sketch===id && model.features.at(-1).axis_ref.kind==='construction'",sketch_id)
        # Persist the chosen axis and verify the rebuilt hollow body after a real file reopen.
        with page.expect_download() as pending:
            page.locator('#save').click()
        native_bytes=Path(pending.value.path()).read_bytes()
        page.locator('#new').click();ready()
        with page.expect_file_chooser() as opening:
            page.locator('#open').click()
        opening.value.set_files({'name':'wineglass.ezcad','mimeType':'application/json','buffer':native_bytes})
        ready()
        assert abs(volume()-expected)<expected*.025,volume()
        assert page.evaluate("(id)=>model.features.at(-1).sketch===id && model.features.at(-1).axis_ref.kind==='construction'",sketch_id)
        # A regular hexagon is created by two clicks, with persistent regularity.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_polygon').click()
        page.locator('#polygon_sides').fill('6')
        page.locator('#polygon_fit').select_option('circumscribed')
        click_sketch([0,0]);click_sketch([20,0])
        assert page.evaluate("""()=>{const es=draft.region_entities;
            return es.length===6 && es.every(e=>Math.abs(Math.hypot(e[1][0]-e[0][0],e[1][1]-e[0][1])-40/Math.sqrt(3))<.2)
            && draft.region_constraints.filter(c=>c.type==='equal').length===5}""")
        page.locator('#finish_sketch').click();ready()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('5');apply()
        assert abs(volume()-5*6*400*math.tan(math.pi/6))<50
        # General Dimension infers spacing when two parallel lines are selected.
        page.locator('#new').click();ready();page.evaluate("model.units='mm'")
        page.locator('#new_sketch').click();page.locator('[data-plane=XY]').click()
        page.locator('#multi_entity_start').click();page.locator('#entity_line').click()
        click_sketch([-25,-12]);click_sketch([25,-12]);page.locator('#entity_end').click()
        click_sketch([-25,12]);click_sketch([25,12]);page.locator('#entity_end').click()
        page.keyboard.press('d')
        click_sketch([-8,-12]);click_sketch([-8,12]);click_sketch([40,0])
        inline=page.locator('#sketch_inline_dimension');inline.wait_for()
        assert inline.get_attribute('aria-label')=='Parallel spacing'
        inline.fill('30');inline.press('Enter')
        page.wait_for_function("draft.region_constraints.some(c=>c.type==='parallel_distance' && c.value===30) && !document.querySelector('#sketch_inline_dimension')")
        page.locator('#direct_relation_horizontal').click()
        line_mid=page.evaluate("draft.region_entities[0].reduce((a,p)=>a.map((v,i)=>v+p[i]/2),[0,0])")
        click_sketch(line_mid)
        page.wait_for_function("draft.region_constraints.some(c=>c.type==='horizontal')")
        page.locator('#cancel_sketch').click()
        # One Hole command recognizes multiple native sketch-circle centers.
        page.evaluate("""async()=>await commit({version:1,units:'mm',features:[
            {id:'linked_plate',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:50,h:30},
            {id:'linked_base',type:'extrude',sketch:'linked_plate',distance:10,operation:'join'},
            {id:'linked_centers',name:'Hole layout',type:'sketch',kind:'regions',plane:'XY',offset:10,
             regions:[{id:'a',outer:{circle:[-10,0,1]},holes:[]},{id:'b',outer:{circle:[10,0,1]},holes:[]}],
             region_entities:[{circle:[-10,0,1]},{circle:[10,0,1]}]}
        ]},'linked_centers')""");ready()
        page.locator('[data-work=hole]').click()
        page.locator('#hole_center_sketch').select_option('linked_centers')
        page.locator('#native_feature_value').fill('4')
        page.wait_for_function("document.querySelector('#native_feature_inline [role=status]')?.textContent==='Exact preview'")
        page.locator('#apply').click();ready()
        assert page.evaluate("model.features.filter(f=>f.type==='hole' && f.center_ref?.sketch==='linked_centers').length===2")
        assert abs(volume()-(15000-80*math.pi))<.05
        assert not errors,errors
        print('PASS: new sketch, plane offset, unconstrained extrusion, drag regeneration, soft snap and closure')
finally:
    server.terminate();server.wait(timeout=10)
