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
        # Navigation must operate on the real canvas without changing the document.
        original_model=page.evaluate('JSON.stringify(model)')
        box=page.locator('#canvas').bounding_box()
        x=box['x']+box['width']*.42;y=box['y']+box['height']*.43
        def camera():
            return page.evaluate('({zoom:view.zoom,px:view.px,py:view.py,b:basis()})')
        def middle_drag(dx,dy,shift=False):
            page.mouse.move(x,y)
            if shift:page.keyboard.down('Shift')
            page.mouse.down(button='middle')
            page.mouse.move(x+dx,y+dy)
            page.mouse.up(button='middle')
            if shift:page.keyboard.up('Shift')
        # Off-center wheel zoom preserves the world point under the pointer.
        local=[x-box['x'],y-box['y']]
        anchor=page.evaluate("""([x,y])=>{const b=basis(),u=(x-W()/2-view.px)/view.zoom,v=(H()/2+view.py-y)/view.zoom;
            return view.center.map((c,i)=>c+u*b[0][i]+v*b[1][i])}""",local)
        before=camera()
        page.mouse.move(x,y);page.mouse.wheel(0,-120)
        page.wait_for_function('(z)=>view.zoom>z',arg=before['zoom'])
        screen=page.evaluate('(p)=>project(p)',anchor)
        assert math.hypot(screen[0]-local[0],screen[1]-local[1])<.01,screen
        # Consecutive drags are never misclassified as a double-middle click.
        before=camera();middle_drag(28,15);middle_drag(25,12)
        after=camera()
        assert abs(after['px']-before['px']-53)<.01,after
        assert abs(after['py']-before['py']-27)<.01,after
        before=camera();middle_drag(35,20,shift=True)
        assert camera()['b']!=before['b'],'Shift+middle did not orbit'
        # Exercise continuous camera travel through both Euler poles using real
        # mouse input, not injected orientation or a synthetic success receipt.
        page.locator('[data-view=front]').click()
        assert camera()['b'][2][1]<-.999999
        pivot=page.evaluate('project(view.center).slice(0,2)')
        for _ in range(4):middle_drag(0,98,shift=True)
        assert camera()['b'][2][1]>.999,'Vertical orbit cannot reach back view'
        assert page.evaluate('project(view.center).slice(0,2)')==pivot
        for _ in range(4):middle_drag(0,98,shift=True)
        assert camera()['b'][2][1]<-.999,'Vertical orbit cannot return to front'
        for _ in range(8):middle_drag(98,0,shift=True)
        assert camera()['b'][2][1]<-.999,'Horizontal orbit cannot complete a turn'
        b=camera()['b']
        assert all(abs(math.sqrt(sum(x*x for x in v))-1)<1e-9 for v in b)
        assert all(abs(sum(x*y for x,y in zip(b[i],b[j])))<1e-9 for i,j in ((0,1),(0,2),(1,2)))
        page.locator('[data-view=front]').click()
        assert camera()['b'][2][1]<-.999999
        middle_drag(30,0,shift=True)
        assert camera()['b'][2][0]<0,'Rightward orbit direction incorrect'
        page.locator('[data-view=front]').click()
        middle_drag(0,30,shift=True)
        assert camera()['b'][2][2]>0,'Downward orbit direction incorrect'
        page.locator('[data-view=iso]').click()
        assert page.evaluate('view.orientation===null'),'Preset did not reset free orientation'
        # Real clicks on all 26 canonical cube directions. Each orthogonal
        # starting view exposes its face, four edge strips and four corners.
        page.locator('#ez_viewcube').wait_for()
        # Drag the actual ViewCube, including outside its bounds. The shared
        # orbit must preserve pan/zoom/pivot and must not snap on release.
        page.locator('[data-view=front]').click()
        cube=page.locator('#ez_viewcube')
        cb=cube.bounding_box()
        cx,cy=cb['x']+cb['width']/2,cb['y']+cb['height']/2
        before=camera()
        page.mouse.move(cx,cy);page.mouse.down()
        page.mouse.move(cx+31,cy+19,steps=6)
        during=camera()
        assert during['b']!=before['b'],'ViewCube drag did not orbit'
        assert cube.get_attribute('data-orbiting')=='true'
        page.mouse.move(cx-85,cy+75,steps=8)
        outside=camera()
        assert outside['b']!=during['b'],'ViewCube lost pointer outside SVG'
        page.mouse.up()
        assert camera()==outside,'ViewCube drag release snapped orientation'
        assert cube.get_attribute('data-orbiting') is None
        assert all(outside[k]==before[k] for k in ('zoom','px','py'))
        assert page.evaluate('project(view.center).slice(0,2)')==pivot
        assert page.evaluate('JSON.stringify(model)')==original_model
        # Sub-threshold motion must still activate a discrete face.
        page.locator('[data-view=front]').click()
        page.mouse.move(cx,cy);page.mouse.down();page.mouse.move(cx+2,cy+1);page.mouse.up()
        assert camera()['b'][2][1]<-.999999
        checked=set()
        for preset in ('front','right','back','left','top','bottom'):
            page.locator('[data-view="'+preset+'"]').click()
            directions=page.locator('#ez_viewcube polygon').evaluate_all("(els)=>els.map(e=>e.dataset.cubeDir)")
            assert len(directions)==9,(preset,directions)
            for direction in directions:
                if direction in checked:continue
                page.locator('[data-view="'+preset+'"]').click()
                target=page.locator('#ez_viewcube [data-cube-dir="'+direction+'"]')
                assert target.count()==1
                # Polygon centroid lies inside even an oblique projected patch.
                point=target.evaluate("""e=>{
                    const p=e.points,xy=[0,0];for(let i=0;i<p.numberOfItems;i++){
                      xy[0]+=p.getItem(i).x/p.numberOfItems;xy[1]+=p.getItem(i).y/p.numberOfItems;
                    }
                    return new DOMPoint(...xy).matrixTransform(e.getScreenCTM()).toJSON();
                }""")
                page.mouse.click(point['x'],point['y'])
                d=[int(v) for v in direction.split(',')]
                n=math.sqrt(sum(v*v for v in d))
                actual=camera()['b'][2]
                assert all(abs(a-v/n)<1e-9 for a,v in zip(actual,d)),(direction,actual)
                checked.add(direction)
        assert len(checked)==26,checked
        page.locator('[data-view=front]').click()
        before=camera()
        page.get_by_role('button',name='Roll view right 90 degrees').click()
        rolled=camera()
        assert all(abs(a-b)<1e-9 for a,b in zip(rolled['b'][2],before['b'][2]))
        assert abs(sum(a*b for a,b in zip(rolled['b'][0],before['b'][0])))<1e-9
        assert abs(sum(a*b for a,b in zip(rolled['b'][1],before['b'][0]))+1)<1e-9
        page.get_by_role('button',name='Roll view left 90 degrees').click()
        assert all(abs(a-b)<1e-9 for u,v in zip(camera()['b'],before['b']) for a,b in zip(u,v))
        assert page.evaluate('project(view.center).slice(0,2)')==pivot
        assert page.evaluate('JSON.stringify(model)')==original_model
        page.locator('[data-view=iso]').click()
        # A drag followed by a click must not fit; two actual clicks must fit.
        middle_drag(24,12);before=camera()
        page.mouse.click(x,y,button='middle')
        assert camera()==before,'Drag followed by click unexpectedly fit'
        page.wait_for_timeout(350)
        page.mouse.dblclick(x,y,button='middle')
        assert abs(camera()['px'])<.01 and abs(camera()['py'])<.01,'Double middle did not fit'
        assert page.evaluate('JSON.stringify(model)')==original_model
        # Zoom Window is a temporary camera gesture, not a feature edit.
        def zoom_window(a,b):
            page.locator('#nav_zoom_window').click()
            assert page.locator('#nav_zoom_window').get_attribute('aria-pressed')=='true'
            page.mouse.move(box['x']+a[0],box['y']+a[1])
            page.mouse.down()
            page.mouse.move(box['x']+b[0],box['y']+b[1],steps=6)
            page.mouse.up()
            assert page.locator('#nav_zoom_window').get_attribute('aria-pressed')=='false'
        def check_zoom_window(a,b,sketch=False):
            before=camera()
            w,h=page.evaluate('[W(),H()]')
            mid=[(a[i]+b[i])/2 for i in range(2)]
            origin=page.evaluate('view.center.slice()')
            anchor=page.evaluate("""([x,y,sketch])=>{
                const u=(x-W()/2-view.px)/view.zoom,v=(H()/2+view.py-y)/view.zoom;
                if(sketch)return [u,v];
                const b=basis();return view.center.map((c,i)=>c+u*b[0][i]+v*b[1][i])
            }""",mid+[sketch])
            zoom_window(a,b)
            after=camera()
            expect=min(500,max(.02,before['zoom']*.9*min(w/abs(a[0]-b[0]),h/abs(a[1]-b[1]))))
            # Chromium may quantize CSS pointer coordinates by a pixel.
            assert abs(after['zoom']-expect)<max(.001,expect*.012),(before,after,expect)
            q=page.evaluate('([p,s])=>s?sketchProject(p):project(p)',[anchor,sketch])
            assert math.hypot(q[0]-w/2,q[1]-h/2)<4,(q,w,h)
            assert before['b']==after['b']
            assert page.evaluate('view.center.slice()')==origin
        a=[box['width']*.23,box['height']*.24]
        b=[box['width']*.61,box['height']*.66]
        middle_drag(20,-15)
        check_zoom_window(a,b)
        check_zoom_window(b,a)
        before=camera()
        zoom_window(a,[a[0]+2,a[1]+3])
        assert camera()==before,'Tiny rectangle changed view'
        page.locator('#nav_zoom_window').click()
        page.mouse.move(box['x']+a[0],box['y']+a[1])
        page.mouse.down()
        page.mouse.move(box['x']+b[0],box['y']+b[1],steps=4)
        page.keyboard.press('Escape')
        page.mouse.up()
        assert camera()==before,'Canceled rectangle changed view'
        assert page.locator('#nav_zoom_window').get_attribute('aria-pressed')=='false'
        assert page.evaluate('JSON.stringify(model)')==original_model
        page.locator('#nav_zoom_window').click()
        before=camera()
        middle_drag(18,11)
        assert abs(camera()['px']-before['px']-18)<.01
        assert page.locator('#nav_zoom_window').get_attribute('aria-pressed')=='true'
        page.keyboard.press('Escape')
        assert page.locator('#nav_zoom_window').get_attribute('aria-pressed')=='false'
        page.locator('#fit').click()
        # Explicit navigation picking uses actual native face geometry, including
        # hidden candidates. No injected camera success or synthetic selection.
        page.locator('[data-view=top]').click()
        page.locator('#nav_zoom_selected').click()
        # Interrupt an armed geometry pick with a zoom window, then resume it.
        check_zoom_window(a,b)
        assert page.locator('#nav_zoom_selected').get_attribute('aria-pressed')=='true'
        page.locator('#fit').click()
        pt=page.evaluate('project([25,0,12]).slice(0,2)')
        assert page.evaluate("p=>frontFace(...p,mesh).hit?.plane_frame?.normal?.[2]>.99",pt)
        page.mouse.click(box['x']+pt[0],box['y']+pt[1])
        assert page.locator('#status').inner_text()=='Selected geometry fitted'
        assert abs(camera()['px'])<1e-9 and abs(camera()['py'])<1e-9
        page.locator('[data-view=iso]').click()
        page.locator('#nav_view_face').click()
        hit=page.evaluate("""()=>{
            for(const f of mesh.face_meshes){
                if(!f.plane_frame||dot(f.plane_frame.normal,basis()[2])<.2)continue;
                for(const tri of f.triangles){
                    const vs=tri.map(i=>f.vertices[i]),p=vs[0].map((_,j)=>vs.reduce((s,v)=>s+v[j]/3,0));
                    const q=project(p);if(q[0]<20||q[0]>W()-130||q[1]<20||q[1]>H()-20)continue;
                    if(frontFace(q[0],q[1],mesh).hit===f)return {point:q.slice(0,2),normal:f.plane_frame.normal,vertices:f.vertices};
                }
            }return null;
        }""")
        assert hit is not None
        page.mouse.click(box['x']+hit['point'][0],box['y']+hit['point'][1])
        assert page.locator('#status').inner_text()=='View normal to face'
        assert all(abs(a-b)<1e-9 for a,b in zip(camera()['b'][2],hit['normal']))
        # Every selected face vertex fits the viewport after centering.
        assert page.evaluate("""pts=>pts.every(p=>{const q=project(p);return q[0]>=W()*.13&&q[0]<=W()*.87&&q[1]>=H()*.13&&q[1]<=H()*.87})""",hit['vertices'])
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        page.locator('#nav_select_through').click()
        page.locator('#nav_view_face').click()
        pt=page.evaluate('project([25,0,12]).slice(0,2)')
        page.mouse.click(box['x']+pt[0],box['y']+pt[1])
        choices=page.locator('#nav_candidates [data-nav-candidate]')
        assert choices.count()>=2,'Overlapping front/back faces missing'
        back=choices.last.get_attribute('data-nav-candidate')
        expected=page.evaluate("(key)=>mesh.face_meshes[Number(key.split(':')[1])].plane_frame.normal",back)
        choices.last.click()
        assert all(abs(a-b)<1e-9 for a,b in zip(camera()['b'][2],expected))
        page.locator('#nav_select_through').click()
        page.locator('#nav_view_face').click()
        page.keyboard.press('Escape')
        assert page.locator('#nav_view_face').get_attribute('aria-pressed')=='false'
        assert page.evaluate('JSON.stringify(model)')==original_model
        page.locator('[data-view=iso]').click()
        page.get_by_text('Sketch 1 · Plate',exact=True).dblclick()
        # Navigation remains available during an active 2D sketch edit.
        assert not page.locator('#ez_viewcube').is_visible(),'2D sketch must remain plane-locked'
        sketch_before=page.evaluate('JSON.stringify(draft)')
        before=camera();middle_drag(20,10)
        assert abs(camera()['px']-before['px']-20)<.01
        page.mouse.move(x,y);before=camera();page.mouse.wheel(0,-120)
        page.wait_for_function('(z)=>view.zoom>z',arg=before['zoom'])
        assert page.evaluate('JSON.stringify(draft)')==sketch_before
        check_zoom_window(a,b,sketch=True)
        assert page.evaluate('JSON.stringify(draft)')==sketch_before
        page.locator('#nav_zoom_window').click()
        page.keyboard.press('Escape')
        assert page.evaluate('JSON.stringify(draft)')==sketch_before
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
        page.locator('#spatial_legacy_path').click()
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
                if(z>=frontFace(x,y).z-Math.max(.2,1/view.zoom))return [x,y,i];
            }
            return null;
        }""")
        assert hit is not None
        page.locator('#clear_refs').click()
        page.locator('#canvas').click(position={'x':hit[0],'y':hit[1]})
        if page.locator('#nav_candidates').is_visible():
            page.locator(f'[data-nav-candidate="edge:{hit[2]}"]').click()
        assert page.evaluate('draft.edge_refs.length')==1
        assert page.evaluate('(i)=>same(draft.edge_refs[0],selectionGeometry().edge_refs[i])',hit[2])
        page.locator('#f_size').fill('2')
        page.locator('#apply').click();ready()
        assert abs(page.evaluate('mesh.properties.volume')-7980)<1e-5
        assert page.evaluate('selectionGeometry()===mesh')
        # Hidden-edge hover and disambiguation in both edge-treatment commands.
        page.evaluate("""async () => {
            const s={id:'hidden_s',type:'sketch',name:'Base',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:40,h:20};
            const e={id:'hidden_e',type:'extrude',name:'Base extrusion',sketch:s.id,distance:10};
            await commit({version:1,units:'mm',features:[s,e]},e.id);
        }""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        for command in ('fillet','chamfer'):
            page.locator(f'[data-feature="{command}"]').click()
            # Bottom and top straight edges coincide in this projection.
            hit=page.evaluate("""() => {
                const d=selectionGeometry(),i=d.edge_refs.findIndex(r=>r.topology?.role?.join(',')==='mid,min,min');
                const top=d.edge_refs.findIndex(r=>r.topology?.role?.join(',')==='mid,min,max');
                const p=project([0,-10,0]);return {i,top,x:p[0],y:p[1],basis:basis()};
            }""")
            assert hit['i']>=0 and hit['top']>=0
            box=page.locator('#canvas').bounding_box()
            page.mouse.move(box['x']+hit['x'],box['y']+hit['y'])
            page.mouse.click(box['x']+hit['x'],box['y']+hit['y'])
            page.locator('#nav_candidates').wait_for(state='visible')
            assert page.locator(f'[data-nav-candidate="edge:{hit["top"]}"]').is_visible()
            hidden=page.locator(f'[data-nav-candidate="edge:{hit["i"]}"]')
            hidden.hover();hidden.click()
            assert page.evaluate('(i)=>draft.edge_refs.length===1&&same(draft.edge_refs[0],selectionGeometry().edge_refs[i])',hit['i'])
            assert page.evaluate('basis()')==hit['basis']
            # Selecting the same hidden edge again toggles it off.
            page.mouse.click(box['x']+hit['x'],box['y']+hit['y'])
            hidden.click()
            assert page.evaluate('draft.edge_refs.length')==0
            page.mouse.click(box['x']+hit['x'],box['y']+hit['y'])
            hidden.click()
            page.locator('#f_size').fill('1')
            page.locator('#apply').click();ready()
            removed=40*(1-math.pi/4) if command=='fillet' else 20
            assert abs(volume()-(8000-removed))<1e-5
            page.locator('#undo').click();ready()
            assert abs(volume()-8000)<1e-6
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
        # Pick actual visible component faces, preview, cancel, apply and undo.
        page.evaluate("""async () => {
            function part(id,x,z){return {id,type:'component',name:id,tx:x,ty:0,tz:z,rx:0,ry:0,rz:0,joint:{kind:'fixed'},
                document:{version:1,units:'mm',features:[{id:'s',type:'sketch',kind:'circle',plane:'XY',x:0,y:0,r:8},
                {id:'e',type:'extrude',sketch:'s',distance:12,operation:'join'}]}}}
            await commit({version:1,units:'mm',features:[part('A',-25,0),part('B',25,20)]},null);fit()
        }""");ready()
        page.locator('[data-cad-tab=assembly]').click()
        original=page.evaluate('JSON.stringify(model)')
        def pick_mate_faces():
            page.locator('#assembly_mates').click()
            page.wait_for_function("assemblyMateSession && !assemblyMateSession.busy")
            for component in ('A','B'):
                xy=page.evaluate("""id=>{
                    const data={face_meshes:assemblyMateSession.faces};
                    for(const f of data.face_meshes.filter(f=>f.component===id&&f.kind==='CYLINDER'))
                        for(const t of f.triangles){
                            const vs=t.map(i=>project(f.vertices[i]));
                            const x=vs.reduce((a,p)=>a+p[0],0)/3,y=vs.reduce((a,p)=>a+p[1],0)/3;
                            if(x>1&&y>1&&x<c.clientWidth-1&&y<c.clientHeight-1&&frontFace(x,y,data).hit===f)return [x,y]
                        }
                    return null
                }""",component)
                assert xy is not None
                page.locator('#canvas').click(position={'x':xy[0],'y':xy[1]})
            page.locator('#mate_kind').select_option('coaxial')
            page.locator('#mate_add').click()
            page.locator('#mate_preview').click()
            page.wait_for_function("document.querySelector('#mate_result')?.textContent.includes('Remaining DOF: 2')")
            assert 'T1 / R1' in page.locator('#mate_diagnostics').inner_text()
            assert 'Grounded' in page.locator('#mate_diagnostics').inner_text()
        pick_mate_faces()
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#mate_cancel').click()
        assert page.evaluate('JSON.stringify(model)')==original
        pick_mate_faces()
        page.locator('#mate_apply').click();ready()
        assert page.evaluate('model.mechanical_relationships.simultaneous.constraints.length')==1
        page.locator('#undo').click();ready()
        assert page.evaluate('JSON.stringify(model)')==original
        # Synchronized graphical keyframes with separate cylindrical coordinates.
        page.evaluate("""async () => {
            const d={version:1,units:'mm',features:[{id:'s',type:'sketch',kind:'circle',plane:'XY',x:0,y:0,r:1},{id:'e',type:'extrude',sketch:'s',distance:2}]};
            const a={id:'Base',name:'Base',type:'component',document:d};
            const b={id:'Cylinder',name:'Cylinder',type:'component',document:d,parent:'Base',tz:10,joint:{kind:'cylindrical',axis:[0,0,1],pivot:[0,0,10],min:{translation_mm:0,rotation_deg:0},max:{translation_mm:20,rotation_deg:90},value:{translation_mm:0,rotation_deg:0}}};
            const c={id:'Slider',name:'Slider',type:'component',document:d,parent:'Cylinder',tx:10,joint:{kind:'slider',axis:[1,0,0],min:0,max:10,value:0}};
            await commit({version:1,units:'mm',features:[a,b,c]},null)
        }""");ready()
        page.locator('[data-cad-tab=assembly]').click()
        original=page.evaluate('JSON.stringify(model)')
        page.locator('#motion_sequence_editor').click()
        page.get_by_label('Keyframe 2 Cylinder translation (mm)',exact=True).fill('7')
        page.get_by_label('Keyframe 2 Cylinder rotation (deg)',exact=True).fill('60')
        page.get_by_label('Keyframe 2 Slider (mm)',exact=True).fill('5')
        page.locator('#seq_check').click()
        page.wait_for_function("sequenceSession?.index===0")
        assert '0 / 5 sampled poses interfere' in page.locator('#seq_status').inner_text()
        page.locator('#seq_scrub').evaluate("(e)=>{e.value='4';e.dispatchEvent(new Event('input'))}")
        page.wait_for_function("sequenceSession?.index===4")
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#seq_apply').click();ready()
        assert page.evaluate("model.features[1].joint.value.rotation_deg")==60
        assert page.evaluate("model.features[2].joint.value")==5
        assert page.evaluate("model.motion_program.keyframes.length")==2
        page.locator('#motion_sequence_editor').click()
        assert page.get_by_label('Keyframe 2 Cylinder rotation (deg)',exact=True).input_value()=='60'
        page.locator('#seq_close').click()
        page.locator('#undo').click();ready()
        assert page.evaluate('JSON.stringify(model)')==original
        # Native obstacle detour imported and rechecked in the graphical timeline.
        page.evaluate("""async () => {
            function part(id,w,h,d,t,parent=null,joint={kind:'fixed'}) {
                return {id,name:id,type:'component',parent,tx:t[0],ty:t[1],tz:t[2],joint,document:{version:1,units:'mm',features:[{id:'s',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w,h},{id:'e',type:'extrude',sketch:'s',distance:d}]}};
            }
            const slide=(axis,min,max)=>({kind:'slider',axis,min,max,value:0});
            await commit({version:1,units:'mm',features:[part('Base',1,1,1,[0,0,-20]),part('X',1,1,1,[0,0,10],'Base',slide([1,0,0],0,12)),part('Tip',2,2,2,[0,0,10],'X',slide([0,1,0],-6,6)),part('Obstacle',4,4,4,[6,0,0])]},null)
        }""");ready()
        page.locator('[data-cad-tab=assembly]').click()
        original=page.evaluate('JSON.stringify(model)')
        page.locator('#motion_sequence_editor').click()
        page.get_by_label('Keyframe 2 X (mm)',exact=True).fill('12')
        page.locator('#seq_clearance').fill('2')
        page.locator('#seq_clear_a').select_option('Tip')
        page.locator('#seq_clear_b').select_option('Obstacle')
        page.locator('#seq_trace').select_option('Tip')
        page.locator('#seq_plan').click()
        page.wait_for_function("sequenceSession?.report?.passed && sequenceSession?.index===0",timeout=120000)
        assert page.evaluate('sequenceSession.rows.length')>=3
        assert page.evaluate('sequenceSession.report.frames.every(f=>f.minimum_clearance_mm>=2-1e-7 && f.trace_mm.length===3)')
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#seq_save').click();ready()
        assert page.evaluate('model.motion_program.minimum_clearance_mm')==2
        assert page.evaluate('model.motion_program.trace_component')=='Tip'
        page.locator('#undo').click();ready()
        assert page.evaluate('JSON.stringify(model)')==original
        # Time-limited program: checked preview, persistence, recheck and undo.
        page.locator('#motion_sequence_editor').click()
        page.get_by_label('Keyframe 2 X (mm)',exact=True).fill('2')
        page.locator('#seq_timed').check()
        for name in ('X','Tip'):
            page.get_by_label(name+' Maximum velocity (mm/s)',exact=True).fill('6')
            page.get_by_label(name+' Maximum acceleration (mm/s²)',exact=True).fill('12')
        page.locator('#seq_check').click()
        page.wait_for_function("sequenceSession?.report?.profile==='quintic_rest_to_rest' && sequenceSession?.index===0",timeout=120000)
        assert page.evaluate("sequenceSession.report.frames.every(f=>Math.abs(f.velocity.X)<=6+1e-9 && Math.abs(f.acceleration.X)<=12+1e-9)")
        assert 's synchronized duration' in page.locator('#seq_status').inner_text()
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#seq_save').click();ready()
        assert page.evaluate('model.motion_program.timing.velocity_limits.X')==6
        page.locator('#motion_sequence_editor').click()
        assert page.locator('#seq_timed').is_checked()
        assert page.get_by_label('X Maximum acceleration (mm/s²)',exact=True).input_value()=='12'
        assert page.locator('#seq_save').is_disabled()
        page.locator('#seq_check').click()
        page.wait_for_function("sequenceSession?.report?.profile==='quintic_rest_to_rest' && sequenceSession?.index===0",timeout=120000)
        page.locator('#seq_scrub').evaluate("(e)=>{e.value=e.max;e.dispatchEvent(new Event('input'))}")
        page.wait_for_function("sequenceSession?.index===sequenceSession.report.frames.length-1")
        page.locator('#seq_apply').click();ready()
        assert page.evaluate("model.features.find(f=>f.id==='X').joint.value")==2
        page.locator('#undo').click();ready()
        page.locator('#undo').click();ready()
        assert page.evaluate('JSON.stringify(model)')==original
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
