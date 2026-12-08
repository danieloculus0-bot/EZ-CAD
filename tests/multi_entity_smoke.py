"""Exercise continuous Line + tangent drag on the native browser canvas."""
import subprocess, sys, time, urllib.request, math
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18769','--no-browser'],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18769/'
    for _ in range(200):
        try: urllib.request.urlopen(url,timeout=.3).close();break
        except OSError: time.sleep(.1)
    else: raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch(args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':900})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        page.evaluate("model.units='mm'")
        page.locator('[data-cad-tab=all]').click()
        page.locator('#new_sketch').click()
        page.locator('[data-plane="XY"]').click()
        page.locator('#multi_entity_start').click()
        def screen(pt):
            box=page.locator('#canvas').bounding_box()
            x,y=page.evaluate('(p)=>sketchProject(p)',pt)
            return box['x']+x,box['y']+y
        page.mouse.click(*screen([0,0]))
        page.mouse.click(*screen([20,0]))
        page.mouse.move(*screen([20,0]));page.mouse.down()
        page.mouse.move(*screen([30,10]),steps=10);page.mouse.up()
        page.mouse.click(*screen([0,10]))
        page.mouse.click(*screen([0,0]))
        entities=page.evaluate('draft.region_entities')
        assert len(entities)==4,entities
        assert 'arc' in entities[1],entities
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===1",timeout=20000)
        page.locator('[data-feature="extrude"]').click()
        # Single closed region: no second selection click.
        assert page.locator('#extrude_region_summary').inner_text()=='1 of 1 profiles selected'
        assert page.evaluate('draft.region_ids.length')==1
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        assert page.evaluate('mesh.properties.volume')>0

        # Independent Imperial two-region spacer; fixture sets up only the sketch.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'spacer',name:'Spacer profiles',type:'sketch',kind:'regions',plane:'XY',offset:0,
             regions:[{id:'left',outer:[[0,0],[25.4,0],[25.4,25.4],[0,25.4]],holes:[]},
                      {id:'right',outer:[[50.8,0],[76.2,0],[76.2,25.4],[50.8,25.4]],holes:[]}]}
        ]},'spacer')""")
        page.wait_for_function("!draft && model.features.length===1 && model.features[0].id==='spacer'")
        page.locator('[data-feature="extrude"]').click()
        summary=page.locator('#extrude_region_summary')
        assert summary.inner_text()=='0 of 2 profiles selected'
        left=page.locator('[data-region-id="left"]')
        right=page.locator('[data-region-id="right"]')
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        def model_screen(point):
            box=page.locator('#canvas').bounding_box()
            x,y=page.evaluate('(p)=>project(p).slice(0,2)',point)
            return box['x']+x,box['y']+y
        # Actual model viewport selection, not the Properties SVG.
        page.mouse.move(*model_screen([12.7,12.7,0]))
        page.mouse.click(*model_screen([12.7,12.7,0]))
        assert summary.inner_text()=='1 of 2 profiles selected'
        assert page.evaluate('draft.region_ids')==['left']
        assert page.locator('#form input[type=checkbox][value=left]').is_checked()
        checkbox=page.locator('#form input[type=checkbox][value=right]')
        checkbox.focus();checkbox.press('Space')
        assert summary.inner_text()=='2 of 2 profiles selected'
        page.mouse.click(*model_screen([63.5,12.7,0]))
        assert page.evaluate('draft.region_ids')==['left']
        left.click()
        assert summary.inner_text()=='0 of 2 profiles selected'
        # Empty viewport space must not select anything.
        page.mouse.click(*model_screen([38.1,12.7,0]))
        assert summary.inner_text()=='0 of 2 profiles selected'
        page.locator('#apply').click()
        assert page.evaluate('!!draft && model.features.length===1')
        left.click();right.click()
        page.locator('#f_distance').fill('0.5')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        assert page.evaluate('model.features[1].region_ids')==['left','right']
        assert abs(page.evaluate('mesh.properties.volume')/25.4**3-1)<1e-6

        # A ring with a hole and a separate island inside it: the hole is
        # empty space, and clicking the island does not toggle the ring.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'ring',name:'Ring and island',type:'sketch',kind:'regions',plane:'XY',offset:0,
             regions:[{id:'ring',outer:{circle:[0,0,25.4]},holes:[{circle:[0,0,15.24]}]},
                      {id:'island',outer:{circle:[0,0,5.08]},holes:[]}]}
        ]},'ring')""")
        page.wait_for_function("!draft && model.features.length===1 && model.features[0].id==='ring'")
        page.locator('[data-feature="extrude"]').click()
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        page.mouse.click(*model_screen([10,0,0]))
        assert page.evaluate('draft.region_ids')==[]
        page.mouse.click(*model_screen([0,0,0]))
        assert page.evaluate('draft.region_ids')==['island']
        page.mouse.click(*model_screen([20,0,0]))
        assert page.evaluate('draft.region_ids')==['ring','island']
        page.locator('[data-view=front]').click()
        page.mouse.click(*model_screen([20,0,0]))
        assert page.evaluate('draft.region_ids')==['ring','island']
        page.locator('#cancel').click()
        assert page.evaluate('!draft && model.features.length===1')
        assert not errors,errors
        # Actual Through All and To Face controls and mouse picks on
        # independently specified fixture geometry. No injected feature result.
        for extent in ('through_all','to_face'):
            page.evaluate("""async()=>await commit({version:1,units:'in',features:[
                {id:'plate-sk',name:'Plate profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:101.6,h:50.8,offset:0},
                {id:'plate-ex',name:'Plate thickness',type:'extrude',sketch:'plate-sk',distance:12.7},
                {id:'cut-sk',name:'Cut profiles',type:'sketch',kind:'regions',plane:'XY',offset:0,
                 regions:[{id:'left',outer:[[-30,-6],[-18,-6],[-18,6],[-30,6]],holes:[]},
                          {id:'right',outer:[[18,-6],[30,-6],[30,6],[18,6]],holes:[]}]}
            ]},'cut-sk')""")
            page.wait_for_function("!draft && model.features.length===3 && model.features[2].id==='cut-sk'")
            page.locator('[data-feature="extrude"]').click()
            page.locator('[data-view=top]').click()
            page.locator('#fit').click()
            page.locator('#f_operation').select_option('cut')
            page.locator('#f_extent').select_option(extent)
            if extent=='to_face':
                page.locator('#extent_pick_face').click()
                page.mouse.click(*model_screen([0,0,12.7]))
                assert page.locator('#termination_note').inner_text()=='Termination face selected'
                reference=page.evaluate('JSON.stringify(draft.termination_face)')
            page.mouse.click(*model_screen([-24,0,0]))
            page.mouse.click(*model_screen([24,0,0]))
            assert page.evaluate('draft.region_ids')==['left','right']
            if extent=='to_face':
                assert page.evaluate('JSON.stringify(draft.termination_face)')==reference
            page.locator('#apply').click()
            page.wait_for_function("!draft && model.features.length===4",timeout=20000)
            area=101.6*50.8-288
            assert abs(page.evaluate('mesh.properties.volume')-area*12.7)<.02
            page.get_by_text('Plate thickness',exact=True).dblclick()
            page.locator('#f_distance').fill('0.75')
            page.locator('#apply').click()
            page.wait_for_function("!draft && Math.abs(model.features[1].distance-19.05)<1e-8",timeout=20000)
            assert abs(page.evaluate('mesh.properties.volume')-area*19.05)<.02
        # Intersect from the normal Extrude command, with prebuilt unrelated sketches.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Base profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:100,h:80},
            {id:'base-ex',name:'Base extrusion',type:'extrude',sketch:'base',distance:10},
            {id:'clip-sk',name:'Clip profile',type:'sketch',kind:'rectangle',plane:'XY',x:40,y:0,w:40,h:20}
        ]},'clip-sk')""")
        page.locator('[data-feature="extrude"]').click()
        page.locator('#f_operation').select_option('intersect')
        page.locator('#f_distance').fill('5 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===4",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-3000)<.02
        # Choose multiple source features through ordinary controls, then
        # exercise both pattern directions and circular pattern independently.
        for kind in ('linear_pattern','circular_pattern'):
            page.evaluate("""async()=>await commit({version:1,units:'in',features:[
                {id:'base',name:'Base profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:100,h:80},
                {id:'base-ex',name:'Base extrusion',type:'extrude',sketch:'base',distance:10},
                {id:'boss-sk',name:'Boss profile',type:'sketch',kind:'rectangle',plane:'XY',offset:10,x:15,y:0,w:8,h:8},
                {id:'boss',name:'Boss extrusion',type:'extrude',sketch:'boss-sk',distance:4},
                {id:'bore-sk',name:'Bore profile',type:'sketch',kind:'circle',plane:'XY',offset:14,x:15,y:0,r:2},
                {id:'bore',name:'Bore cut',type:'extrude',sketch:'bore-sk',distance:-4,operation:'cut'}
            ]},'bore')""")
            page.locator('[data-work="'+kind+'"]').click()
            page.locator('#f_source').select_option('bore')
            page.locator('#pattern_additional_sources input[value=boss]').check()
            assert page.locator('#pattern_source_count').inner_text().startswith('2 source')
            if kind=='linear_pattern':
                page.locator('#f_axis').select_option('X')
                page.locator('#f_count').fill('2')
                page.locator('#f_spacing').fill('20 mm')
                page.locator('#pattern_second_direction').check()
                page.locator('#pattern_second_axis').select_option('Y')
                page.locator('#pattern_second_count').fill('2')
                page.locator('#pattern_second_spacing').fill('20 mm')
            else:
                page.locator('#f_axis').select_option('Z')
                page.locator('#f_count').fill('4')
                page.locator('#f_angle').fill('360')
            page.locator('#apply').click()
            page.wait_for_function("!draft && model.features.length===7",timeout=20000)
            assert page.evaluate('model.features.at(-1).additional_sources')==['boss']
            assert abs(page.evaluate('mesh.properties.volume')-(80000+4*(256-16*math.pi)))<.02
        # Pick a native offset rotation axis graphically, then regenerate
        # from its edited construction axis without replacing the pattern reference.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Pattern profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:100,h:80},
            {id:'plate',name:'Pattern plate',type:'extrude',sketch:'base',distance:10},
            {id:'hole',name:'Pattern hole',type:'hole',plane:'XY',x:10,y:0,offset:10,diameter:6,depth:10,hole_kind:'plain',start:'plane',extent:'distance'},
            {id:'ax',name:'Offset rotation axis',type:'datum_axis',start:[5,0,0],end:[5,0,20]}
        ]},'hole')""")
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        page.locator('[data-work=circular_pattern]').click()
        page.locator('#f_source').select_option('hole')
        page.locator('#f_count').fill('4');page.locator('#f_angle').fill('360')
        page.locator('#pattern_pick_axis').click()
        page.mouse.move(*model_screen([5,0,10]));page.mouse.click(*model_screen([5,0,10]))
        assert page.locator('#pattern_axis_ref').input_value()=='ax'
        assert page.locator('#f_axis').is_disabled()
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===5",timeout=20000)
        assert page.evaluate("model.features.at(-1).axis_ref")=='ax'
        assert abs(page.evaluate('mesh.properties.volume')-(80000-360*math.pi))<.02
        page.locator('#tree').get_by_text('Offset rotation axis',exact=True).dblclick()
        page.locator('#f_start0').fill('0')
        page.locator('#f_end0').fill('0')
        page.locator('#apply').click()
        page.wait_for_function('!draft',timeout=20000)
        assert page.evaluate('model.features.at(-1).axis_ref')=='ax'
        assert abs(page.evaluate('mesh.properties.volume')-(80000-360*math.pi))<.02
        # Direct solid geometry selection, without intermediate construction geometry.
        for cylindrical in (False,True):
            profile={'kind':'circle','x':5,'y':0,'r':40} if cylindrical else {'kind':'rectangle','x':0,'y':0,'w':100,'h':80}
            page.evaluate("""async(profile)=>await commit({version:1,units:'in',features:[
                {id:'base',name:'Solid axis profile',type:'sketch',plane:'XY',...profile},
                {id:'plate',name:'Solid axis plate',type:'extrude',sketch:'base',distance:10},
                {id:'hole',name:'Solid axis hole',type:'hole',plane:'XY',x:15,y:0,offset:10,diameter:6,depth:10,hole_kind:'plain',start:'plane',extent:'distance'}
            ]},'hole')""",profile)
            kind='circular_pattern' if cylindrical else 'linear_pattern'
            page.locator('[data-view='+('front' if cylindrical else 'top')+']').click()
            page.locator('#fit').click()
            page.locator('[data-work='+kind+']').click()
            page.locator('#f_source').select_option('hole')
            page.locator('#f_count').fill('4' if cylindrical else '3')
            if cylindrical:
                page.locator('#f_angle').fill('360')
                page.locator('#pattern_pick_axis_cylinder').click()
                page.mouse.move(*model_screen([5,0,5]));page.mouse.click(*model_screen([5,0,5]))
            else:
                page.locator('#f_spacing').fill('10 mm')
                page.locator('#pattern_pick_axis_edge').click()
                page.mouse.move(*model_screen([0,-40,10]));page.mouse.click(*model_screen([0,-40,10]))
            assert page.locator('#f_axis').is_disabled()
            assert page.evaluate('draft.axis_geometry.kind')==('face' if cylindrical else 'edge')
            page.locator('#apply').click()
            page.wait_for_function('!draft && model.features.length===4',timeout=20000)
            expected=(1600-36)*10*math.pi if cylindrical else 80000-270*math.pi
            assert abs(page.evaluate('mesh.properties.volume')-expected)<.02
            name=page.evaluate('model.features.at(-1).name')
            page.locator('#tree').get_by_text(name,exact=True).dblclick()
            page.locator('#pattern_pick_axis_'+('cylinder' if cylindrical else 'edge')).click()
            page.wait_for_function('hasSelectionInput()',timeout=20000)
            page.locator('#cancel').click()
            assert not page.evaluate('!!draft')
            assert abs(page.evaluate('mesh.properties.volume')-expected)<.02
        # Direction reversal preserves the reference and only changes the signed amount.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Reverse profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:100,h:80},
            {id:'plate',name:'Reverse plate',type:'extrude',sketch:'base',distance:10},
            {id:'hole',name:'Reverse hole',type:'hole',plane:'XY',x:10,y:0,offset:10,diameter:6,depth:10,hole_kind:'plain',start:'plane',extent:'distance'}
        ]},'hole')""")
        page.locator('[data-work=linear_pattern]').click()
        page.locator('#f_source').select_option('hole')
        page.locator('#f_count').fill('3')
        page.locator('#f_spacing').fill('10 mm')
        page.locator('#pattern_reverse_axis').click()
        assert page.evaluate("parseLength(document.querySelector('#f_spacing').value)")==-10
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        handle=page.locator('#native_extent_pattern_primary_handle');handle.wait_for(state='visible')
        axis=page.evaluate('nativeSignedAxis(mesh.properties.center,[1,0,0])')
        box=handle.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x-2*axis['dx'],y-2*axis['dy'],steps=8);page.mouse.up()
        assert abs(page.evaluate("parseLength(document.querySelector('#f_spacing').value)")+12)<.5
        page.locator('#f_spacing').fill('-10 mm')
        page.locator('#pattern_second_direction').check()
        page.locator('#pattern_second_spacing').fill('1/2 in')
        page.locator('#pattern_reverse_second_axis').click()
        assert abs(page.evaluate("parseLength(document.querySelector('#pattern_second_spacing').value)")+12.7)<1e-9
        page.locator('#pattern_second_direction').uncheck()
        page.wait_for_function("nativePreview && Math.abs(nativePreview.data.properties.volume-(80000-270*Math.PI))<.02",timeout=20000)
        assert page.evaluate('nativePreview.elapsedMs>=0')
        # Shaded preview must never become the source for persistent picking.
        assert page.evaluate("""()=>{
            const input=committedGeometry(),before=mesh;
            draw();
            return mesh===before&&committedGeometry()===input&&selectionGeometry()===input&&nativePreview.data!==input;
        }""")
        page.locator('#live_native_preview').uncheck()
        assert page.evaluate('nativePreview===null')
        page.locator('#live_native_preview').check()
        page.wait_for_function("nativePreview && Math.abs(nativePreview.data.properties.volume-(80000-270*Math.PI))<.02",timeout=20000)
        assert 'ms rebuild' in page.locator('#native_preview_note').inner_text()
        assert page.evaluate('model.features.length')==3
        page.locator('#apply').click()
        page.wait_for_function('!draft && model.features.length===4',timeout=20000)
        assert page.evaluate('model.features.at(-1).spacing')==-10
        assert abs(page.evaluate('mesh.properties.volume')-(80000-270*math.pi))<.02
        # Real mouse drag of both independent extrusion handles.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Extent profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20}
        ]},'base')""")
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_extent').select_option('two_sided')
        page.locator('#f_distance').fill('10 mm')
        page.locator('#f_back_distance').fill('6 mm')
        axis=page.evaluate("nativeSignedAxis([0,0,0],[0,0,1])")
        for key,sign,field,expected in [('forward',1,'f_distance',12),('reverse',-1,'f_back_distance',8)]:
            handle=page.locator('#native_extent_'+key+'_handle')
            handle.wait_for(state='visible')
            box=handle.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
            page.mouse.move(x,y);page.mouse.down()
            page.mouse.move(x+2*sign*axis['dx'],y+2*sign*axis['dy'],steps=8)
            page.mouse.up()
            assert abs(page.evaluate("parseLength(document.getElementById("+repr(field)+").value)")-expected)<.5
        page.locator('#f_distance').fill('12 mm')
        page.locator('#f_back_distance').fill('8 mm')
        page.locator('#f_back_distance').press('Enter')
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-16000)<.02",timeout=20000)
        page.locator('#tree').get_by_text(page.evaluate('model.features.at(-1).name'),exact=True).dblclick()
        page.locator('#f_extent').select_option('symmetric')
        page.locator('#f_distance').fill('20 mm')
        handle=page.locator('#native_extent_forward_handle')
        handle.wait_for(state='visible')
        box=handle.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x+2*axis['dx'],y+2*axis['dy'],steps=8);page.mouse.up()
        assert abs(page.evaluate("parseLength(document.querySelector('#f_distance').value)")-24)<1
        page.locator('#f_distance').fill('1 in')
        page.locator('#f_distance').press('Enter')
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-20320)<.02",timeout=20000)
        # Revolve a rectangle off the default local Y axis; move the angle
        # handle on its projected circular track and enter the exact angle.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Revolve profile',type:'sketch',kind:'rectangle',plane:'XY',x:10,y:0,w:4,h:8}
        ]},'base')""")
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        page.locator('[data-feature=revolve]').click()
        page.locator('#f_angle').fill('90')
        handle=page.locator('#native_extent_angle_handle')
        handle.wait_for(state='visible')
        box=handle.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        target=page.evaluate("""()=>{
            const r=55/Math.max(.02,view.zoom),a=135*Math.PI/180;
            return project([r*Math.cos(a),0,-r*Math.sin(a)]);
        }""")
        rect=page.locator('#canvas').bounding_box()
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(rect['x']+target[0],rect['y']+target[1],steps=12);page.mouse.up()
        assert abs(float(page.locator('#f_angle').input_value())-135)<5
        page.locator('#f_angle').fill('135')
        page.locator('#f_angle').press('Enter')
        page.wait_for_function('!draft && model.features.length===2',timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-240*math.pi)<.02
        # Select two native loft section outlines directly, without entering IDs.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'lower',name:'Lower profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:20,h:10,offset:0},
            {id:'upper',name:'Upper profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:10,h:5,offset:30}
        ]},'lower')""")
        page.locator('[data-feature=loft]').click()
        page.locator('#f_section_b').select_option('')
        page.locator('#f_section_a').select_option('lower')
        page.locator('[data-view=front]').click();page.locator('#fit').click()
        page.locator('#native_pick_f_section_b').click()
        page.mouse.click(*model_screen([0,0,30]))
        assert page.locator('#f_section_b').input_value()=='upper'
        page.locator('#f_ruled').select_option('yes')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert page.evaluate('model.features.at(-1).sections')==['lower','upper']
        assert abs(page.evaluate('mesh.properties.volume')-3500)<.02
        # Graphical resize stages a source sketch edit without mutating the part.
        loft_name=page.evaluate('model.features.at(-1).name')
        original=page.evaluate('JSON.stringify(model)')
        page.locator('#tree').get_by_text(loft_name,exact=True).dblclick()
        page.locator('#loft_resize_section').select_option('upper')
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        knob=page.locator('#native_loft_resize_w');knob.wait_for(state='visible')
        a=page.evaluate('nativeSignedAxis([0,0,30],[1,0,0])')
        box=knob.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+5*a['dx'],y+5*a['dy'],steps=10);page.mouse.up()
        assert abs(page.evaluate('draft._loft_section_edits.upper.w')-20)<.5
        page.locator('#loft_resize_w').fill('20 mm')
        page.wait_for_function("nativePreview && Math.abs(nativePreview.data.properties.volume-4500)<.02",timeout=20000)
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#cancel').click()
        assert page.evaluate('JSON.stringify(model)')==original
        page.locator('#tree').get_by_text(loft_name,exact=True).dblclick()
        page.locator('#loft_resize_section').select_option('upper')
        page.locator('#loft_resize_w').fill('20 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-4500)<.02",timeout=20000)
        assert page.evaluate("model.features.find(f=>f.id==='upper').w")==20
        assert page.evaluate("!('_loft_section_edits' in model.features.at(-1))")
        # Native point loft from one section and a real construction point.
        for kind,area in [('rectangle',200),('circle',25*math.pi)]:
            page.evaluate("""async(kind)=>await commit({version:1,units:'in',features:[
                {id:'profile',name:'Loft profile',type:'sketch',kind,plane:'XY',x:0,y:0,w:20,h:10,r:5,offset:0},
                {id:'apex',name:'Apex point',type:'datum_point',position:[0,0,12]}
            ]},'profile')""",kind)
            page.locator('[data-feature="loft"]').click()
            page.locator('#f_loft_point').select_option('')
            page.locator('#f_ruled').select_option('yes')
            page.locator('[data-view=iso]').click()
            page.locator('#fit').click()
            page.locator('#loft_pick_point').click()
            page.mouse.click(*model_screen([0,0,12]))
            assert page.locator('#f_loft_point').input_value()=='apex'
            page.locator('#apply').click()
            page.wait_for_function("!draft && model.features.length===3",timeout=20000)
            assert abs(page.evaluate('mesh.properties.volume')-area*12/3)<.02
            assert page.evaluate('model.features.at(-1).point_ref')=='apex'
        # Taper control on two selected disconnected closed profiles.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'draft-sk',name:'Draft profiles',type:'sketch',kind:'regions',plane:'XY',offset:0,
             regions:[{id:'a',outer:[[-35,-10],[-15,-10],[-15,10],[-35,10]]},
                      {id:'b',outer:[[15,-10],[35,-10],[35,10],[15,10]]}]}
        ]},'draft-sk')""")
        page.locator('[data-feature="extrude"]').click()
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.mouse.click(*model_screen([-25,0,0]));page.mouse.click(*model_screen([25,0,0]))
        assert page.evaluate('draft.region_ids')==['a','b']
        page.locator('#f_distance').fill('10 mm')
        page.locator('#extrude_taper').fill('5')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===2",timeout=20000)
        end=20-20*math.tan(math.radians(5))
        assert abs(page.evaluate('mesh.properties.volume')-20*(400+20*end+end**2)/3)<.02
        # Draw an open rib sketch through the normal sketch command.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Plate profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Plate',type:'extrude',sketch:'base',distance:5}
        ]},'plate')""")
        page.locator('#new_sketch').click()
        page.locator('#new_plane_offset').fill('5 mm')
        page.locator('[data-plane=XY]').click()
        page.locator('[data-profile=open_line]').click()
        page.mouse.click(*screen([-10,0]));page.mouse.click(*screen([10,0]))
        assert page.evaluate('draft.points.length')==2
        page.locator('#finish_sketch').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        guide=page.evaluate('model.features.at(-1).id')
        guide_name=page.evaluate('model.features.at(-1).name')
        page.locator('#native_rib').click()
        assert page.locator('#reinforce_sketch').input_value()==guide
        page.locator('#f_thickness').fill('2 mm')
        page.locator('#f_distance').fill('8 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===4",timeout=20000)
        # Mouse placement may round a fraction of a mm; use actual saved length.
        length=page.evaluate('Math.hypot(...model.features[2].points[1].map((v,i)=>v-model.features[2].points[0][i]))')
        assert abs(page.evaluate('mesh.properties.volume')-(4000+length*16))<.05
        page.locator('#tree').get_by_text(guide_name,exact=True).dblclick()
        page.locator('#open_line_ax').fill('-10 mm');page.locator('#open_line_ax').press('Tab')
        page.locator('#open_line_ay').fill('0 mm');page.locator('#open_line_ay').press('Tab')
        page.locator('#open_line_bx').fill('20 mm');page.locator('#open_line_bx').press('Tab')
        page.locator('#open_line_by').fill('0 mm');page.locator('#open_line_by').press('Tab')
        page.locator('#finish_sketch').click()
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-4480)<.05",timeout=20000)
        # Curved profile selection: a rotated slot is selected on its round end.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'prof',name:'Slot profile',type:'sketch',kind:'slot',plane:'XY',x:0,y:0,w:20,h:8,rotation:90},
            {id:'guide',name:'Slot guide',type:'path',path:[[0,0,0],[0,0,12]],curve:'polyline'}
        ]},'prof')""")
        page.locator('[data-feature=sweep]').click()
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('#native_pick_f_sketch').click()
        page.mouse.click(*model_screen([0,10,0]))
        assert page.locator('#f_sketch').input_value()=='prof'
        page.locator('#f_path_id').select_option('guide')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-(96+16*math.pi)*12)<.02
        # Pick a visible reusable path, transformed to the offset circle center.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'prof',name:'Sweep profile',type:'sketch',kind:'circle',plane:'XY',x:7,y:3,r:2,offset:0},
            {id:'path',name:'Sweep guide',type:'path',path:[[0,0,0],[0,0,20]],curve:'polyline'}
        ]},'prof')""")
        page.locator('[data-feature=sweep]').click()
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('#native_pick_f_sketch').click()
        page.mouse.click(*model_screen([9,3,0]))
        assert page.locator('#f_sketch').input_value()=='prof'
        page.locator('[data-view=front]').click();page.locator('#fit').click()
        page.locator('#sweep_pick_path').click()
        page.mouse.click(*model_screen([7,3,10]))
        assert page.locator('#f_path_id').input_value()=='path'
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-80*math.pi)<.02
        # Edit a linked path using its local Z handle; regenerate the sweep.
        name=page.evaluate('model.features.at(-1).name')
        page.locator('#tree').get_by_text(name,exact=True).click()
        page.locator('[data-native-source-edit=path]').click()
        assert page.evaluate("draft.type==='path' && draft.id==='path'")
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        handle=page.locator('#native_path_axis_2');handle.wait_for(state='visible')
        assert not page.locator('#native_path_axis_0').is_visible()
        axis=page.evaluate('nativeSignedAxis([0,0,20],[0,0,1])')
        box=handle.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x+5*axis['dx'],y+5*axis['dy'],steps=10);page.mouse.up()
        assert abs(page.evaluate('draft.path[1][2]')-25)<.5
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert page.evaluate("model.features.at(-1).path_id==='path'")
        assert abs(page.evaluate('mesh.properties.volume')-4*math.pi*page.evaluate('model.features[1].path[1][2]'))<.02
        # A hidden bottom edge and visible top edge project onto the same
        # screen line. Select the hidden edge without changing camera view.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Block profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        original_view=page.evaluate('JSON.stringify(view)')
        page.locator('[data-feature=fillet]').click()
        # Exercise the same temporary mesh swap used by the shared preview
        # renderer. Neither selection nor the shared hit service may use it.
        assert page.evaluate("""()=>{
            const original=mesh,source=selectionGeometry();
            try{
                mesh={vertices:[],triangles:[],edges:[],edge_refs:[],face_meshes:[],properties:null};
                const p=project([0,-10,0]);
                const hits=window.ezcadNativePickIndex.edges(p);
                return selectionGeometry()===source&&hits.some(h=>h.hidden&&Math.abs(h.ref.center[2])<1e-6);
            }finally{mesh=original}
        }""")
        assert page.locator('#edge_select_through').is_checked()
        point=model_screen([0,-10,0])
        page.mouse.move(*point);page.mouse.click(*point)
        other=page.locator('#edge_select_other')
        other.wait_for()
        hidden=other.get_by_role('button',name='Hidden edge',exact=False)
        assert hidden.count()==1
        hidden.hover();hidden.click()
        assert page.evaluate('draft.edge_refs.length')==1
        assert abs(page.evaluate('draft.edge_refs[0].center[2]'))<1e-6
        assert page.evaluate('JSON.stringify(view)')==original_view
        page.locator('#f_size').fill('1 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-(8000-40*(1-math.pi/4)))<.02
        # Chamfer uses the same through picker and kernel adjacency receipt.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Block profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('[data-feature=chamfer]').click()
        page.locator('#chamfer_mode').select_option('two_distance')
        page.mouse.click(*model_screen([0,-10,0]))
        page.locator('#edge_select_other').get_by_role('button',name='Hidden edge',exact=False).click()
        faces=page.locator('#chamfer_adjacent_faces button')
        assert faces.count()==2
        faces.first.hover();faces.first.click()
        assert page.evaluate('!!draft.chamfer_face')
        page.locator('#f_size').fill('1 mm');page.locator('#f_second_size').fill('2 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-7960)<.02
        # Edit an existing chamfer against its original input, not the
        # finished chamfer or any temporary exact-preview mesh.
        chamfer_name=page.evaluate('model.features.at(-1).name')
        original_document=page.evaluate('JSON.stringify(model)')
        page.locator('#tree').get_by_text(chamfer_name,exact=True).dblclick()
        page.locator('#reselect_input').click()
        page.wait_for_function('hasSelectionInput()')
        assert page.locator('#chamfer_adjacent_faces button').count()==2
        assert page.evaluate("""()=>{
            const saved=mesh,source=selectionGeometry();
            const transient={vertices:[],triangles:[],edges:[],edge_refs:[],face_meshes:[],properties:null};
            try{
                if(featureDisplayGeometry(saved)!==source)return false;
                mesh=transient;
                return featureDisplayGeometry(mesh)===transient&&selectionGeometry()===source
                    &&window.ezcadNativePickIndex.edges(project([0,-10,0])).some(h=>h.hidden);
            }finally{mesh=saved}
        }""")
        page.locator('#f_second_size').fill('3 mm')
        page.locator('#cancel').click()
        assert page.evaluate('JSON.stringify(model)')==original_document
        assert page.evaluate('!hasSelectionInput()')
        assert abs(page.evaluate('mesh.properties.volume')-7960)<.02
        page.locator('#tree').get_by_text(chamfer_name,exact=True).dblclick()
        page.locator('#reselect_input').click()
        page.wait_for_function('hasSelectionInput()')
        faces=page.locator('#chamfer_adjacent_faces button')
        assert faces.count()==2
        page.locator('#chamfer_adjacent_faces button[aria-pressed=false]').click()
        page.locator('#f_size').fill('1 mm')
        page.locator('#f_second_size').fill('3 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-7940)<.02",timeout=20000)
        assert page.evaluate('!hasSelectionInput()')
        page.evaluate('async()=>await undo()')
        assert abs(page.evaluate('mesh.properties.volume')-7960)<.02
        page.evaluate('async()=>await redo()')
        assert abs(page.evaluate('mesh.properties.volume')-7940)<.02
        # An invalid per-edge radius must remain invalid after another pick.
        # Actual mouse selection and keyboard input, no direct draft mutation.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Block profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('[data-feature=fillet]').click()
        page.locator('#fillet_mode').select_option('individual')
        page.mouse.click(*model_screen([0,-10,0]))
        page.locator('#edge_select_other').get_by_role('button',name='Hidden edge',exact=False).click()
        page.locator('#individual_radius_0').fill('invalid')
        assert page.locator('#individual_radius_0').get_attribute('aria-invalid')=='true'
        page.mouse.click(*model_screen([0,10,0]))
        page.locator('#edge_select_other').get_by_role('button',name='Hidden edge',exact=False).click()
        assert page.locator('#individual_radius_0').input_value()==''
        assert page.locator('#individual_radius_0').get_attribute('aria-invalid')=='true'
        page.locator('#apply').click()
        assert page.evaluate('!!draft && model.features.length===2 && draft.edge_radii[0]===null')
        page.locator('#individual_radius_0').fill('1 mm')
        page.locator('#individual_radius_1').fill('2 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert page.evaluate('model.features.at(-1).edge_radii')==[1,2]
        assert abs(page.evaluate('mesh.properties.volume')-(8000-40*5*(1-math.pi/4)))<.02
        # Select the native tangent contour on a rounded prism.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Chain profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Chain block',type:'extrude',sketch:'base',distance:10},
            {id:'round',name:'Round corners',type:'fillet',size:3,edges:'vertical'}
        ]},'round')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('[data-feature=fillet]').click()
        page.locator('#edge_select_through').uncheck()
        page.locator('#edge_tangent_chain').check()
        page.mouse.click(*model_screen([0,-10,10]))
        assert page.evaluate('draft.edge_refs.length')>=8
        assert page.evaluate('draft.edge_refs.length===draft.edge_radii.length')
        page.mouse.click(*model_screen([0,-10,10]))
        assert page.evaluate('draft.edge_refs.length')==0
        page.locator('#cancel').click()
        # A variable radius station is editable and rejects invalid positions.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Station profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Station block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('[data-feature=fillet]').click()
        page.locator('#edge_select_through').uncheck()
        page.locator('#fillet_mode').select_option('variable')
        assert page.locator('#edge_tangent_chain').is_disabled()
        page.mouse.click(*model_screen([0,-10,10]))
        page.locator('#f_size').fill('1 mm')
        page.locator('#f_end_radius').fill('1 mm')
        page.locator('#fillet_add_station').click()
        page.locator('#fillet_station_position_0').fill('100')
        page.locator('#apply').click()
        assert page.evaluate('!!draft')
        page.locator('#fillet_station_position_0').fill('50')
        page.locator('#fillet_station_radius_0').fill('2 mm')
        marker=page.locator('#native_fillet_station_0')
        marker.wait_for(state='visible')
        axis=page.evaluate("""()=>{
            const data=selectionGeometry(),i=data.edge_refs.findIndex(r=>same(r,draft.edge_refs[0]));
            const [a,b]=data.fillet_station_axes[i].map(p=>project(p));
            return [b[0]-a[0],b[1]-a[1]];
        }""")
        box=marker.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x+.15*axis[0],y+.15*axis[1],steps=8);page.mouse.up()
        assert abs(float(page.locator('#fillet_station_position_0').input_value())-65)<1
        assert page.evaluate('draft.radius_stations[0].radius')==2
        radius=page.locator('#native_fillet_radius_0');radius.wait_for(state='visible')
        zoom=page.evaluate('view.zoom');length=math.hypot(*axis)
        box=radius.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x-zoom*axis[1]/length,y+zoom*axis[0]/length,steps=8);page.mouse.up()
        assert abs(page.evaluate('draft.radius_stations[0].radius')-3)<.2
        page.locator('#fillet_station_radius_0').fill('2 mm')
        page.locator('#fillet_station_position_0').fill('50')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert page.evaluate('model.features.at(-1).radius_stations')==[{'position':.5,'radius':2}]
        assert page.evaluate('mesh.properties.volume')<8000-40*(1-math.pi/4)
        # Open two opposite walls using ordinary face clicks and view controls.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Block profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-feature=shell]').click()
        for v in ('front','back'):
            page.locator('[data-view='+v+']').click();page.locator('#fit').click()
            point=model_screen([0,0,5])
            page.mouse.move(*point);page.mouse.click(*point)
        assert page.evaluate('draft.face_refs.length')==2
        page.locator('#f_size').fill('1 mm')
        page.locator('#apply').click()
        page.wait_for_function("!draft && model.features.length===3",timeout=20000)
        assert abs(page.evaluate('mesh.properties.volume')-(400-38*8)*20)<.02
        # Cross-track selection adapters must preserve feature-specific state.
        page.locator('[data-feature=fillet]').click()
        page.locator('#fillet_mode').select_option('individual')
        assert page.evaluate('window.ezcadOwnsFeatureEdgePick()')
        assert page.evaluate("""()=>{
            const data=selectionGeometry();
            return window.ezcadToggleFeatureEdge(data,0)&&window.ezcadToggleFeatureEdge(data,1)
        }""")
        page.locator('#individual_radius_0').fill('1 mm')
        page.locator('#individual_radius_1').fill('2 mm')
        assert page.evaluate("""()=>{
            const data=selectionGeometry();
            return !window.ezcadToggleFeatureEdge({...data},0)&&window.ezcadToggleFeatureEdge(data,0)
        }""")
        assert page.evaluate('draft.edge_refs.length===1 && draft.edge_radii.length===1 && draft.edge_radii[0]===2')
        page.locator('#cancel').click()
        assert page.evaluate('!window.ezcadOwnsFeatureEdgePick()')
        # Physical mass, independent appearance, and native undo/redo.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Material profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:50.8,h:25.4},
            {id:'plate',name:'Material block',type:'extrude',sketch:'base',distance:12.7}
        ]},'plate')""")
        assert page.evaluate('mesh.part_properties.mass_kg===null')
        page.locator('#part_material_edit').click()
        page.locator('#part_material_preset').select_option('steel')
        page.locator('#part_appearance_enabled').check()
        page.locator('#part_appearance_color').fill('#336699')
        page.locator('#part_material_apply').click()
        page.locator('#part_material_dialog').wait_for(state='detached')
        expected=25.4**3*7850/1e9
        assert abs(page.evaluate('mesh.part_properties.mass_kg')-expected)<1e-8
        assert page.evaluate('model.appearance.color')==[51,102,153]
        assert 'lb' in page.locator('#part_material_summary').inner_text()
        page.locator('#part_material_edit').click()
        page.locator('#part_appearance_color').fill('#996633')
        page.locator('#part_material_apply').click()
        page.locator('#part_material_dialog').wait_for(state='detached')
        assert abs(page.evaluate('mesh.part_properties.mass_kg')-expected)<1e-8
        assert page.evaluate('model.appearance.color')==[153,102,51]
        page.evaluate("async()=>await undo()")
        assert page.evaluate('model.appearance.color')==[51,102,153]
        page.evaluate("async()=>await redo()")
        assert page.evaluate('model.appearance.color')==[153,102,51]
        page.locator('#tree').get_by_text('Material block',exact=True).dblclick()
        page.locator('#f_distance').fill('1')
        page.locator('#apply').click()
        page.wait_for_function("!draft && Math.abs(model.features[1].distance-25.4)<1e-6",timeout=20000)
        assert abs(page.evaluate('mesh.part_properties.mass_kg')-2*expected)<1e-8
        # Preview-ready draft values are updated before Apply, including
        # mode defaults and controls previously read only by the Apply handler.
        page.locator('[data-feature=fillet]').click()
        page.locator('#fillet_mode').select_option('variable')
        page.locator('#f_end_radius').fill('3/32 in')
        page.locator('#flip_radius').check()
        assert page.evaluate("draft.fillet_mode==='variable' && draft.flip_radius && Math.abs(draft.end_radius-2.38125)<1e-9")
        page.locator('#f_end_radius').press('Escape')
        assert page.evaluate('!draft')
        page.locator('[data-feature=chamfer]').click()
        page.locator('#chamfer_mode').select_option('two_distance')
        assert page.evaluate("draft.chamfer_mode==='two_distance' && Number.isFinite(draft.second_size)")
        page.locator('#f_second_size').fill('2 mm')
        assert page.evaluate('draft.second_size')==2
        page.locator('#f_second_size').press('Escape')
        assert page.evaluate('!draft')
        page.locator('[data-feature=shell]').click()
        page.locator('#shell_direction').select_option('outward')
        page.locator('#shell_join').select_option('intersection')
        assert page.evaluate("draft.shell_direction==='outward' && draft.shell_join==='intersection'")
        page.locator('#f_size').press('Escape')
        assert page.evaluate('!draft')
        # Manipulate a selected planar face from an oblique view. The
        # same signed distance must feed the exact preview and final solid.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Drag profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Drag block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.locator('#press_pull_cmd').click()
        page.mouse.click(*model_screen([0,0,10]))
        # A face-on normal has no screen direction; do not offer a misleading handle.
        assert not page.locator('#native_face_distance_handle').is_visible()
        page.locator('[data-view=iso]').click();page.locator('#fit').click()
        field=page.locator('#f_distance')
        field.fill('5 mm')
        handle=page.locator('#native_face_distance_handle')
        handle.wait_for(state='visible')
        axis=page.evaluate("nativeSignedAxis([0,0,10],[0,0,1])")
        box=handle.bounding_box()
        x,y=box['x']+box['width']/2,box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x+2*axis['dx'],y+2*axis['dy'],steps=8)
        page.mouse.up()
        page.wait_for_function("Math.abs(parseLength(document.querySelector('#f_distance').value)-7)<.4")
        page.wait_for_function("nativePreview && Math.abs(nativePreview.data.properties.volume-(10+parseLength(document.querySelector('#f_distance').value))*800)<.02",timeout=20000)
        box=handle.bounding_box()
        x,y=box['x']+box['width']/2,box['y']+box['height']/2
        start=page.evaluate("parseLength(document.querySelector('#f_distance').value)")
        page.mouse.move(x,y);page.mouse.down()
        page.mouse.move(x+(-2-start)*axis['dx'],y+(-2-start)*axis['dy'],steps=12)
        page.mouse.up()
        page.wait_for_function("Math.abs(parseLength(document.querySelector('#f_distance').value)+2)<.4")
        field.fill('-1/8 in')
        page.wait_for_function("nativePreview && Math.abs(nativePreview.data.properties.volume-5460)<.02",timeout=20000)
        field.press('Enter')
        page.wait_for_function("!draft && Math.abs(mesh.properties.volume-5460)<.02",timeout=20000)
        assert abs(page.evaluate('model.features.at(-1).distance')+3.175)<1e-8
        # Hold real kernel receipts while typing rapidly. The shared queue must
        # drop superseded requests and never display a stale success or error.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Preview profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:40,h:20},
            {id:'plate',name:'Preview block',type:'extrude',sketch:'base',distance:10}
        ]},'plate')""")
        preview_base=page.evaluate('JSON.stringify(model)')
        preview_history=page.evaluate('[history.length,future.length]')
        page.locator('[data-view=top]').click();page.locator('#fit').click()
        page.evaluate("""()=>{
            window.faceBuild=build;window.faceResults=[];
            build=async next=>{
                const f=next.features.at(-1);
                if(f.type!=='press_pull'||pendingDocumentCommit)return window.faceBuild(next);
                const entry={distance:f.distance,released:false};window.faceResults.push(entry);
                const gate=new Promise(resolve=>entry.release=()=>{entry.released=true;resolve()});
                try{const data=await window.faceBuild(next);entry.ready=true;await gate;return data}
                catch(e){entry.failed=true;entry.ready=true;await gate;throw e}
            };
        }""")
        page.locator('#press_pull_cmd').click()
        page.mouse.click(*model_screen([0,0,10]))
        page.locator('#f_distance').fill('5 mm')
        page.wait_for_function('window.faceResults.some(x=>x.distance===5&&x.ready)',timeout=20000)
        page.locator('#f_distance').fill('1 mm')
        page.wait_for_function('nativePreviewWaiting!==null')
        page.locator('#f_distance').fill('-2 mm')
        page.wait_for_function('nativePreviewWaiting!==null')
        assert not page.evaluate('window.faceResults.some(x=>x.distance===1||x.distance===-2)')
        page.evaluate('window.faceResults.find(x=>x.distance===5&&x.ready).release()')
        page.wait_for_function('window.faceResults.some(x=>x.distance===-2&&x.ready)',timeout=20000)
        assert not page.evaluate('window.faceResults.some(x=>x.distance===1)')
        assert page.evaluate('nativePreview===null')
        page.evaluate('window.faceResults.find(x=>x.distance===-2&&x.ready).release()')
        page.wait_for_function('nativePreview && Math.abs(nativePreview.data.properties.volume-6400)<.02',timeout=20000)
        assert page.evaluate('nativePreview.totalMs>=nativePreview.elapsedMs&&nativePreview.elapsedMs>=0')
        assert abs(page.evaluate('nativePreview.data.properties.volume')-6400)<.02
        assert page.evaluate('JSON.stringify(model)')==preview_base
        assert page.evaluate('[history.length,future.length]')==preview_history
        page.locator('#f_distance').fill('-20 mm')
        page.wait_for_function('window.faceResults.some(x=>x.distance===-20&&x.ready)',timeout=20000)
        assert page.evaluate('window.faceResults.find(x=>x.distance===-20).failed===true')
        page.locator('#f_distance').fill('3 mm')
        page.wait_for_function('nativePreviewWaiting!==null')
        assert not page.evaluate('window.faceResults.some(x=>x.distance===3)')
        page.evaluate('window.faceResults.find(x=>x.distance===-20&&x.ready).release()')
        page.wait_for_function('window.faceResults.some(x=>x.distance===3&&x.ready)',timeout=20000)
        assert page.evaluate('nativePreview===null')
        page.evaluate('window.faceResults.find(x=>x.distance===3&&x.ready).release()')
        page.wait_for_function('nativePreview && Math.abs(nativePreview.data.properties.volume-10400)<.02',timeout=20000)
        assert abs(page.evaluate('nativePreview.data.properties.volume')-10400)<.02
        assert page.locator('#native_preview_note').inner_text().startswith('Preview:')
        page.locator('#f_distance').fill('4 mm')
        page.wait_for_function('window.faceResults.some(x=>x.distance===4&&x.ready)',timeout=20000)
        page.locator('#f_distance').fill('6 mm')
        page.wait_for_function('nativePreviewWaiting!==null')
        page.locator('#f_distance').press('Escape')
        page.evaluate('window.faceResults.filter(x=>x.ready&&!x.released).forEach(x=>x.release())')
        page.wait_for_function('!nativePreviewBusy')
        assert not page.evaluate('window.faceResults.some(x=>x.distance===6)')
        assert page.evaluate('!draft && !nativePreview')
        assert page.evaluate('JSON.stringify(model)')==preview_base
        assert page.evaluate('[history.length,future.length]')==preview_history
        page.evaluate('build=window.faceBuild')
        # A real delayed Apply must not commit after Cancel or duplicate history.
        page.evaluate("""async()=>await commit({version:1,units:'in',features:[
            {id:'base',name:'Transaction profile',type:'sketch',kind:'rectangle',plane:'XY',x:0,y:0,w:50.8,h:25.4},
            {id:'plate',name:'Transaction block',type:'extrude',sketch:'base',distance:12.7}
        ]},'plate')""")
        baseline=page.evaluate('JSON.stringify(model)')
        counts=page.evaluate('[history.length,future.length]')
        page.locator('#tree').get_by_text('Transaction block',exact=True).dblclick()
        page.locator('#f_distance').fill('1')
        # Defer only the real rebuild response; keep UI click and cancel real.
        page.evaluate("""()=>{
            window.transactionBuild=build;
            window.transactionWaiters=[];
            build=async next=>{
                // Only delay a submitted document transaction. On the
                // integrated branch, non-committing preview builds must
                // remain free to finish independently.
                const submitted=!!pendingDocumentCommit;
                const receipt=await window.transactionBuild(next);
                if(submitted)await new Promise(resolve=>window.transactionWaiters.push(resolve));
                return receipt;
            };
        }""")
        page.locator('#f_distance').press('Enter')
        page.wait_for_function('window.transactionWaiters.length===1',timeout=20000)
        page.locator('#f_distance').press('Escape')
        page.evaluate('window.transactionWaiters.shift()()')
        page.wait_for_function('pendingDocumentCommit===null')
        assert page.evaluate('JSON.stringify(model)')==baseline
        assert page.evaluate('[history.length,future.length]')==counts
        page.evaluate('build=window.transactionBuild')
        page.locator('#tree').get_by_text('Transaction block',exact=True).dblclick()
        page.locator('#f_distance').fill('1')
        page.locator('#f_distance').press('Enter')
        page.wait_for_function("!draft && Math.abs(model.features[1].distance-25.4)<1e-6")
        assert page.evaluate('history.length')==counts[0]+1
        page.locator('#undo').click()
        page.wait_for_function('pendingDocumentCommit===null')
        assert page.evaluate('JSON.stringify(model)')==baseline
        page.locator('#redo').click()
        page.wait_for_function('pendingDocumentCommit===null')
        assert abs(page.evaluate('model.features[1].distance')-25.4)<1e-6
        print('PASS graphical line, tangent drag, closed region and extrusion')
finally:
    server.terminate();server.wait(timeout=10)
