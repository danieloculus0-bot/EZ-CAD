"""Browser smoke test against the real local server."""
import subprocess, sys, time, urllib.request, math, json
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
        browser=p.chromium.launch(args=['--enable-unsafe-swiftshader','--use-angle=swiftshader'])
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True,locale='en-US')
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        assert page.locator('#document_units').input_value()=='in'
        assert abs(page.evaluate("parseLength('1 1/8 in')")-28.575)<1e-9
        assert abs(page.evaluate("parseLength('25.4 mm')")-25.4)<1e-9
        page.locator('#document_units').select_option('mm')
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
        page.locator('#new').click();ready();assert page.locator('#document_units').input_value()=='in';page.locator('#document_units').select_option('mm')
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
        assert d.value.suggested_filename.lower().endswith('.ezpt')
        saved=json.loads(d.value.path().read_text(encoding='utf-8'))
        assert saved['format']=='EZ-CAD/part' and saved['units']=='mm'
        assert saved['version']==1 and len(saved['features'])==2
        page.locator('#file').set_input_files(str(d.value.path()));ready()
        assert abs(volume()-math.pi*4*50)<0.02
        page.locator('#new').click();ready();assert page.locator('#document_units').input_value()=='in';page.locator('#document_units').select_option('mm')
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('10');page.locator('#apply').click();ready()
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('5');page.locator('#f_offset').fill('30');page.locator('#apply').click();ready()
        page.locator('[data-feature="loft"]').click();page.locator('#apply').click();ready()
        assert abs(volume()-math.pi*10*(100+50+25))<.02
        page.locator('#new').click();ready();assert page.locator('#document_units').input_value()=='in';page.locator('#document_units').select_option('mm')
        page.locator('[data-tool="circle"]').click()
        page.locator('#f_r').fill('2');page.locator('#apply').click();ready()
        page.locator('[data-feature="path"]').click()
        page.locator('#f_path').fill('[[0,0,0],[0,0,20],[15,0,40],[30,0,45]]')
        page.locator('#f_curve').select_option('spline');page.locator('#apply').click();ready()
        page.locator('[data-feature="sweep"]').click()
        page.locator('#f_path_id').select_option(label='Path 1')
        page.locator('#apply').click();ready()
        assert 770 < volume() < 774
        # Re-open a native assembly with an embedded part and verify its save type.
        assembly={'version':1,'format':'EZ-CAD/assembly','units':'mm','features':[
            {'id':'component_1','type':'component','name':'Imported part','document':saved,
             'tx':0,'ty':0,'tz':0,'rx':0,'ry':0,'rz':0}]}
        page.locator('#file').set_input_files({'name':'test.EZasm','mimeType':'application/json','buffer':json.dumps(assembly).encode()})
        page.wait_for_function("model.features.length===1 && model.features[0].type==='component'")
        with page.expect_download() as d:page.locator('#save').click()
        assert d.value.suggested_filename=='test.EZasm'
        assert json.loads(d.value.path().read_text(encoding='utf-8'))=={**assembly,'display_units':'mm'}
        # Exercise all six physical axes against the real viewport, without
        # touching the CAD document or requiring a connected USB device.
        page.locator('#spacemouse').click()
        assert page.locator('#spacemouse_settings').is_visible()
        assert not page.locator('#space_enable').is_checked()
        page.locator('#space_close').click()
        result=page.evaluate("""()=>{
            const before=JSON.stringify(model);
            const cfg={...spaceSettings,neutral:[0,0,0,0,0,0]};
            setView('front');
            const initial=basis().map(x=>x.slice()), start=[view.px,view.py,view.zoom];
            spaceMouseStep([200,-200,200,200,200,200],.04,cfg,false);
            const moved=view.px!==start[0]&&view.py!==start[1]&&view.zoom!==start[2];
            const turned=JSON.stringify(initial)!==JSON.stringify(basis());
            setView('front');
            const rollBefore=basis().map(x=>x.slice());
            spaceMouseStep([0,0,0,0,300,0],.04,cfg,false);
            const rolled=Math.abs(dot(rollBefore[0],basis()[0]))<.99999&&dot(rollBefore[2],basis()[2])>.99999;
            for(let i=0;i<1000;i++)spaceMouseStep([0,0,0,130,-90,170],.03,cfg,false);
            const b=basis(),orthogonal=b.every((v,i)=>Math.abs(dot(v,v)-1)<1e-10&&b.every((u,j)=>i===j||Math.abs(dot(u,v))<1e-10));
            const handed=dot(cross(b[0],b[1]),b[2])>.999999;
            const old=JSON.stringify(basis());
            spaceMouseStep([0,0,0,300,300,300],.04,cfg,true);
            const sketchLocked=old===JSON.stringify(basis());
            const neutral=!spaceMouseStep([1,1,1,1,1,1],.04,cfg,false);
            setView('top');
            return {moved,turned,rolled,orthogonal,handed,sketchLocked,neutral,reset:!view.ndofBasis,unchanged:JSON.stringify(model)===before};
        }""")
        assert all(result.values()),result
        # Display controls are presentation only; the same part is preserved.
        page.locator('#viewport_display').click()
        assert page.locator('#view_style').input_value()=='edges'
        assert page.locator('#view_quality').input_value()=='light'
        before=page.evaluate('JSON.stringify(model)')
        for style in ('shaded','wire','hlr','hlv','hiddenedges','technical','meshwire','edges'):
            page.locator('#view_style').select_option(style)
            assert page.evaluate('viewportPrefs.style')==style
        page.locator('#view_navigation').select_option('solidworks')
        assert page.evaluate("cadDragMode({shiftKey:false,ctrlKey:false})")=='orbit'
        page.locator('#view_navigation').select_option('inventor')
        assert page.evaluate("cadDragMode({shiftKey:true,ctrlKey:false})")=='orbit'
        page.locator('#view_quality').select_option('gpu')
        assert not page.evaluate('viewportGPUFailed'), 'WebGL renderer failed with explicit software GL'
        assert page.evaluate('Boolean(viewportGPU && viewportGPU.surfaceCount>0)')
        page.locator('#view_quality').select_option('light')
        page.locator('#view_close').click()
        page.locator('#viewport_home').click()
        page.locator('#render_workspace').click()
        page.locator('#render_background').uncheck()
        page.locator('#render_quick').click()
        page.wait_for_function("document.querySelector('#render_status').textContent.startsWith('Complete')",timeout=60000)
        pixels=page.evaluate("""()=>{
            const c=document.querySelector('#render_canvas'),p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
            let opaque=0,transparent=0;for(let i=3;i<p.length;i+=4){if(p[i]===255)opaque++;if(p[i]===0)transparent++}
            return {opaque,transparent,width:c.width,height:c.height};
        }""")
        assert pixels['opaque']>100 and pixels['transparent']>100,pixels
        assert pixels['width']==960 and pixels['height']==640
        with page.expect_download() as d:page.locator('#render_save').click()
        assert d.value.suggested_filename=='EZ-CAD-render.png'
        assert d.value.path().read_bytes()[:8]==b'\x89PNG\r\n\x1a\n'
        page.locator('#render_shadows').check()
        page.locator('#render_background').check()
        page.locator('#render_full').click()
        page.wait_for_function("document.querySelector('#render_status').textContent.startsWith('Complete') && document.querySelector('#render_status').textContent.includes('16 samples')",timeout=120000)
        assert page.evaluate("document.querySelector('#render_canvas').width")==1280
        # Local 2:1 equirectangular fixture; use opaque pixels outside the model.
        import io
        from PIL import Image
        panorama=Image.new('RGB',(128,64),(20,160,200))
        stream=io.BytesIO();panorama.save(stream,format='PNG')
        page.locator('#render_bg_type').select_option('panorama')
        page.locator('#render_bg_file').set_input_files({'name':'environment.png','mimeType':'image/png','buffer':stream.getvalue()})
        page.wait_for_function("document.querySelector('#render_status').textContent==='Background loaded locally'")
        page.locator('#render_shadows').uncheck()
        page.locator('#render_quick').click()
        page.wait_for_function("document.querySelector('#render_status').textContent.startsWith('Complete')",timeout=60000)
        assert page.evaluate("Array.from(document.querySelector('#render_canvas').getContext('2d').getImageData(0,0,1,1).data)")==[20,160,200,255]
        page.locator('#render_close').click()
        assert page.evaluate('JSON.stringify(model)')==before
        # Project an earlier exact profile into a parallel sketch, then extrude.
        fixture={'version':1,'features':[
            {'id':'source','name':'Master profile','type':'sketch','kind':'rectangle','plane':'XY','offset':0,'x':0,'y':0,'w':20,'h':30},
            {'id':'base','name':'Base','type':'extrude','sketch':'source','distance':10}]}
        page.locator('#file').set_input_files({'name':'reference.EZpt','mimeType':'application/json','buffer':json.dumps(fixture).encode()})
        page.wait_for_function("model.features[0]?.id==='source'")
        page.locator('[data-cad-tab=all]').click()
        page.locator('#new_sketch').click()
        page.locator('#new_plane_offset').fill('10')
        page.locator('[data-plane=XY]').click()
        page.locator('#construction_line').click()
        page.evaluate("""()=>{
            const p=sketchProject([0,0]),q=sketchProject([5,5]),r=c.getBoundingClientRect();
            for(const a of [p,q])c.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0,clientX:r.left+a[0],clientY:r.top+a[1]}))
        }""")
        assert page.evaluate('draft.construction.length')==1
        page.locator('#ref_done').click()
        page.locator('#project_geometry').click()
        page.locator('#ref_link_profile').wait_for(timeout=30000)
        page.locator('#ref_link_profile').click()
        page.wait_for_function("draft?.profile_source?.id==='source'")
        page.locator('#finish_sketch').click()
        page.wait_for_function("model.features.length===3 && !draft")
        page.locator('#canvas').focus()
        page.keyboard.press('e')
        page.locator('#f_distance').fill('5')
        page.locator('#apply').click()
        page.wait_for_function("model.features.length===4 && !draft")
        assert abs(volume()-9000)<.01
        page.get_by_text('Master profile',exact=True).dblclick()
        page.locator('#f_w').fill('40')
        page.locator('#finish_sketch').click()
        page.wait_for_function("model.features[0].w===40 && !draft")
        assert abs(volume()-18000)<.01
        # Assembly pattern ribbon and context-specific PC alias.
        fixture_assembly={'version':1,'features':[{'id':'seed','name':'Seed','type':'component','document':fixture,'tx':0,'ty':0,'tz':0}]}
        page.locator('#file').set_input_files({'name':'pattern.EZasm','mimeType':'application/json','buffer':json.dumps(fixture_assembly).encode()})
        page.wait_for_function("model.features[0]?.id==='seed'")
        page.locator('#canvas').focus()
        page.keyboard.press('p')
        page.keyboard.press('c')
        page.locator('#pc_count').fill('3')
        page.locator('#pc_spacing').fill('40')
        page.locator('#apply').click()
        page.wait_for_function("model.features.length===2 && model.features[1].type==='component_pattern'")
        assert abs(volume()-18000)<.01
        assert not errors,errors
        browser.close()
        print('PASS: sketch edits, sample, sweep creation/edit/undo, native save, STEP export, no JS errors')
finally:
    server.terminate();server.wait(timeout=10)
