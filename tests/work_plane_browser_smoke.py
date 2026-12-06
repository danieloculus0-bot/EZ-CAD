"""Real browser work plane creation from native solid faces."""
import math
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
server=subprocess.Popen([sys.executable,'-m','ezcad','--port','18769','--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    url='http://127.0.0.1:18769/'
    for _ in range(200):
        try:urllib.request.urlopen(url,timeout=.3).close();break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Server not ready')
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        page.locator('[data-cad-tab=all]').click()
        def ready():page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
        def apply():page.locator('#apply').click();ready()
        def click_world(point):
            box=page.locator('#canvas').bounding_box()
            q=page.evaluate('(p)=>project(p)',point)
            page.mouse.click(box['x']+q[0],box['y']+q[1])
        def live():
            page.wait_for_function("document.querySelector('#datum_graph_status')?.textContent==='Live work plane preview'",timeout=15000)
            assert page.locator('#apply').is_enabled()
        assert page.evaluate("model.units==='in'")
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('2');page.locator('#f_h').fill('1');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/2');apply()
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_face').click()
        page.locator('#f_offset').fill('1/4')
        page.locator('#datum_graph_pick').click();click_world([0,0,12.7]);live()
        assert page.evaluate("model.features.length===2")
        apply()
        offset_id=page.evaluate('selected')
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",offset_id)-19.05)<1e-7
        page.locator('#offset_datum').click();page.locator('#datum_graph_mid').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,12.7])
        page.locator('[data-view=bottom]').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,0]);live();apply()
        mid_id=page.evaluate('selected')
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",mid_id)-6.35)<1e-7
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('1');apply()
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",offset_id)-31.75)<1e-7
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",mid_id)-12.7)<1e-7
        # Three selected native endpoints define an inclined plane.
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_three').click()
        for point in [[-25.4,-12.7,25.4],[25.4,-12.7,25.4]]:
            page.locator('#datum_graph_pick').click();click_world(point)
        page.locator('[data-view=bottom]').click()
        page.locator('#datum_graph_pick').click();click_world([-25.4,12.7,0]);live();apply()
        three_id=page.evaluate('selected')
        frame=page.evaluate("(id)=>mesh.datums.find(d=>d.id===id)",three_id)
        assert abs(abs(frame['normal'][1])-math.sqrt(.5))<1e-6
        assert abs(abs(frame['normal'][2])-math.sqrt(.5))<1e-6
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_angle').click()
        page.locator('#datum_graph_angle_value').fill('30')
        page.locator('#datum_graph_pick').click();click_world([0,0,25.4])
        page.locator('#datum_graph_pick').click();click_world([0,-12.7,25.4]);live();apply()
        angle_id=page.evaluate('selected')
        frame=page.evaluate("(id)=>mesh.datums.find(d=>d.id===id)",angle_id)
        assert abs(frame['normal'][1]+.5)<1e-6
        assert abs(frame['normal'][2]-math.cos(math.pi/6))<1e-6
        # Parallel plane from an origin reference and an actual native endpoint.
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_parallel').click()
        page.locator('#datum_graph_plane_ref').select_option('origin:XY')
        page.locator('#datum_graph_pick').click();click_world([-25.4,-12.7,25.4]);live();apply()
        parallel_id=page.evaluate('selected')
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",parallel_id)-25.4)<1e-7
        page.locator('#offset_datum').click();page.locator('#datum_graph_plane').click()
        page.locator('#datum_graph_plane_ref').select_option('datum:'+parallel_id)
        page.locator('#f_offset').fill('1/4');live();apply()
        child_id=page.evaluate('selected')
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",child_id)-31.75)<1e-7
        # Two parallel native top edges create a persistent coplanar datum.
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_edges').click()
        for point in [[0,-12.7,25.4],[0,12.7,25.4]]:
            page.locator('#datum_graph_pick').click();click_world(point)
        live();apply()
        edges_id=page.evaluate('selected')
        assert page.evaluate("(id)=>model.features.find(f=>f.id===id).edge_sources.length===2",edges_id)
        frame=page.evaluate("(id)=>mesh.datums.find(d=>d.id===id)",edges_id)
        assert abs(frame['origin'][2]-25.4)<1e-7 and abs(abs(frame['normal'][2])-1)<1e-7
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('3/4');apply()
        assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",edges_id)-19.05)<1e-7
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('1');apply()
        angle_id=child_id
        name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',angle_id)
        page.locator('#tree').get_by_text(name,exact=True).click()
        # Visibility is a persistent display property, not suppression.
        page.locator('#datum_visibility').click();ready()
        assert page.evaluate("(id)=>model.features.find(f=>f.id===id).datum_visible===false",angle_id)
        assert page.locator('#datum_visibility').inner_text()=='Show work plane'
        page.locator('#datum_visibility').click();ready()
        assert page.evaluate("(id)=>model.features.find(f=>f.id===id).datum_visible===true",angle_id)
        assert page.evaluate("(id)=>mesh.datums.some(d=>d.id===id)",angle_id)
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'datum.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",mid_id)-12.7)<1e-7
            assert page.evaluate("(id)=>model.features.find(f=>f.id===id).datum_visible===true",angle_id)
            assert abs(page.evaluate("(id)=>mesh.datums.find(d=>d.id===id).origin[2]",edges_id)-25.4)<1e-7
        # Independent cylinder: create both curved work planes by viewport selection.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool=circle]').click()
        page.locator('#f_r').fill('1/2');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1/2');apply()
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_normal').click()
        page.locator('#datum_graph_pick').click();click_world([0,12.7,12.7])
        page.locator('#datum_graph_curve_value').fill('25');live();apply()
        normal_id=page.evaluate('selected')
        page.locator('[data-view=front]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_tangent').click()
        page.locator('#datum_graph_pick').click();click_world([0,-12.7,6.35])
        page.locator('[data-view=top]').click()
        page.locator('#datum_graph_pick').click();click_world([0,12.7,12.7])
        page.locator('#datum_graph_curve_value').fill('25');live();apply()
        tangent_id=page.evaluate('selected')
        def check_curved(radius,height):
            frames=page.evaluate('(ids)=>ids.map(id=>mesh.datums.find(d=>d.id===id))',[normal_id,tangent_id])
            for frame in frames:
                assert abs(math.hypot(*frame['origin'][:2])-radius)<1e-6
                assert abs(frame['origin'][2]-height)<1e-6
                assert abs(frame['normal'][2])<1e-6
            assert abs(sum(a*b for a,b in zip(frames[0]['normal'],frames[1]['normal'])))<1e-6
        check_curved(12.7,12.7)
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('1');apply();check_curved(12.7,25.4)
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'curved-datum.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready();check_curved(12.7,25.4)
        # True spatial distance and angle on an independent 3 x 4 x 12 in block.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('3');page.locator('#f_h').fill('4');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('12');apply()
        page.locator('[data-view=top]').click()
        page.locator('#fit').click()
        page.locator('#inspect_native_cmd').click()
        page.locator('#inspect_spatial_distance').click()
        click_world([38.1,50.8,304.8])
        page.locator('[data-view=bottom]').click()
        click_world([-38.1,-50.8,0])
        page.wait_for_function("document.querySelector('#spatial_result')?.textContent.startsWith('Distance: 13 in')")
        assert 'ΔZ -12 in' in page.locator('#spatial_result').inner_text()
        # Measurements stay in model space when the camera changes.
        page.locator('[data-view=iso]').click()
        assert 'Distance: 13 in' in page.locator('#spatial_result').inner_text()
        page.locator('#spatial_angle').click()
        page.locator('[data-view=top]').click()
        click_world([38.1,-50.8,304.8])
        click_world([-38.1,-50.8,304.8])
        page.locator('[data-view=bottom]').click()
        click_world([-38.1,-50.8,0])
        page.wait_for_function("document.querySelector('#spatial_result')?.textContent==='Angle: 90°'")
        page.locator('#spatial_back').click()
        assert page.locator('#native_inspection_result').count()==1
        # Native 3D sketch: snap opposite block corners, then draw on Front.
        page.locator('#back').click()
        page.locator('[data-feature=path]').click()
        page.locator('[data-view=top]').click()
        click_world([38.1,50.8,304.8])
        page.locator('[data-view=bottom]').click()
        click_world([-38.1,-50.8,0])
        page.wait_for_function("document.querySelector('#spatial_sketch_note')?.textContent.includes('13 in total length')")
        page.locator('#spatial_sketch_plane').select_option('origin:XZ')
        page.locator('#spatial_sketch_normal').click()
        click_world([76.2,0,0])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='3 vertices' && !document.querySelector('#apply')?.disabled")
        apply()
        path_id=page.evaluate('selected')
        def check_path(height):
            receipt=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',path_id)
            a,b,c=receipt['points']
            assert abs(a[2]-height)<1e-6 and abs(b[2])<1e-6
            assert abs(c[1])<1e-7 and abs(c[0]-76.2)<2
            refs=page.evaluate('(id)=>model.features.find(f=>f.id===id).path_sources',path_id)
            assert refs[0]['source']==refs[1]['source']
            assert refs[2]['origin_plane']=='XZ'
            assert [r['id'] for r in refs]==receipt['vertex_ids']
        check_path(304.8)
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('6');apply();check_path(152.4)
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'spatial-sketch.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready();check_path(152.4)
        # Project an actual top corner onto a moving midplane, then place an
        # exact free endpoint on the Front plane using fractional-inch input.
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_mid').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,152.4])
        page.locator('[data-view=bottom]').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,0]);live();apply()
        projection_plane=page.evaluate('selected')
        page.locator('[data-feature=path]').click()
        page.locator('#spatial_sketch_plane').select_option('datum:'+projection_plane)
        page.locator('#spatial_project').check()
        page.locator('[data-view=top]').click()
        click_world([38.1,50.8,152.4])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='1 vertices'")
        page.locator('#spatial_project').uncheck()
        page.locator('#spatial_sketch_plane').select_option('origin:XZ')
        page.locator('#spatial_sketch_normal').click()
        click_world([76.2,0,0])
        page.locator('#spatial_u').fill('3 1/4')
        page.locator('#spatial_v').fill('1/2')
        page.locator('#spatial_set_point').click()
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='2 vertices'&&!document.querySelector('#apply')?.disabled")
        apply()
        projected_id=page.evaluate('selected')
        def check_projected(height):
            p=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',projected_id)
            assert abs(p['points'][0][2]-height/2)<1e-6
            assert abs(p['points'][1][0]-82.55)<1e-6
            assert abs(p['points'][1][1])<1e-6
            assert abs(p['points'][1][2]-12.7)<1e-6
            rows=page.evaluate('(id)=>model.features.find(f=>f.id===id).path_sources',projected_id)
            assert rows[0]['project_plane']['datum_ref']==projection_plane
        check_projected(152.4)
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('8');apply();check_projected(203.2)
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'projected-sketch.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready();check_projected(203.2)
        # Reselect a work plane's source face after a later extrusion covers it.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('2');page.locator('#f_h').fill('1');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1');apply()
        base_id=page.evaluate('selected')
        page.locator('[data-view=bottom]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_face').click()
        page.locator('#f_offset').fill('1/4')
        page.locator('#datum_graph_pick').click();click_world([0,0,0]);live();apply()
        edited_id=page.evaluate('selected')
        name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',edited_id)
        assert abs(page.evaluate('(id)=>mesh.datums.find(d=>d.id===id).origin[2]',edited_id)+6.35)<1e-6
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('1');page.locator('#f_h').fill('1/2')
        page.locator('#f_offset').fill('1');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1');apply()
        committed=page.evaluate('JSON.stringify(model)')
        volume=page.evaluate('mesh.properties.volume')
        # Show history explicitly, then cancel with no document or mesh change.
        page.get_by_text(name,exact=True).dblclick()
        page.locator('#datum_history_input').click()
        page.wait_for_function("document.querySelector('#datum_history_note')?.textContent.startsWith('Showing geometry before')")
        assert page.evaluate('selectionGeometry()!==mesh')
        assert page.evaluate('selectionGeometry().projection_source')==base_id
        assert abs(page.evaluate('selectionGeometry().properties.bounds[2]')-25.4)<1e-6
        assert abs(page.evaluate('mesh.properties.bounds[2]')-50.8)<1e-6
        page.locator('#cancel').click()
        assert page.evaluate('selectionGeometry()===mesh')
        assert page.evaluate('JSON.stringify(model)')==committed
        # The pick button itself loads history, including the buried top face.
        page.get_by_text(name,exact=True).dblclick()
        page.locator('[data-view=top]').click()
        page.locator('#datum_graph_pick').click()
        page.wait_for_function("document.querySelector('#datum_history_note')?.textContent.startsWith('Showing geometry before')")
        click_world([0,0,25.4]);live()
        assert page.evaluate('draft.face_sources[0].source')==base_id
        assert page.evaluate('JSON.stringify(model)')==committed
        apply()
        assert page.evaluate('selectionGeometry()===mesh')
        assert abs(page.evaluate('mesh.properties.volume')-volume)<1e-6
        assert abs(page.evaluate('(id)=>mesh.datums.find(d=>d.id===id).origin[2]',edited_id)-31.75)<1e-6
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'reselected-datum.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            assert abs(page.evaluate('(id)=>mesh.datums.find(d=>d.id===id).origin[2]',edited_id)-31.75)<1e-6
        # Whole native line projection onto an associative work plane.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool=rectangle]').click()
        page.locator('#f_w').fill('2');page.locator('#f_h').fill('1');apply()
        page.locator('[data-feature=extrude]').click()
        page.locator('#f_distance').fill('1');apply()
        page.locator('[data-view=top]').click()
        page.locator('#offset_datum').click();page.locator('#datum_graph_mid').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,25.4])
        page.locator('[data-view=bottom]').click()
        page.locator('#datum_graph_pick').click();click_world([0,0,0]);live();apply()
        plane_id=page.evaluate('selected')
        page.locator('[data-feature=path]').click()
        page.locator('#spatial_sketch_plane').select_option('datum:'+plane_id)
        page.locator('#spatial_project_edge').click()
        page.locator('[data-view=top]').click()
        click_world([0,-12.7,25.4])
        page.wait_for_function("document.querySelector('#spatial_sketch_note')?.textContent.includes('1 projected reference edge')")
        apply()
        proj_id=page.evaluate('selected')
        def check_whole_projection(width,height):
            p=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',proj_id)
            assert p['points']==[]
            curve=p['projected'][0]
            assert curve['kind']=='line'
            for actual,expected in zip(curve['points'],[[-width/2,-12.7,height/2],[width/2,-12.7,height/2]]):
                assert max(abs(a-b) for a,b in zip(actual,expected))<1e-6
            return curve['vertex_ids']
        ids=check_whole_projection(50.8,25.4)
        page.get_by_text('Extrude 1',exact=True).dblclick()
        page.locator('#f_distance').fill('2');apply()
        assert check_whole_projection(50.8,50.8)==ids
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'whole-edge.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            assert check_whole_projection(50.8,50.8)==ids
        # Editing shows the earlier history rather than the completed path.
        name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',proj_id)
        page.get_by_text(name,exact=True).dblclick()
        page.wait_for_function("selectionGeometry()!==mesh")
        assert page.evaluate("(id)=>!(selectionGeometry().spatial_paths||[]).some(p=>p.id===id)",proj_id)
        page.locator('#cancel').click()
        assert page.evaluate('selectionGeometry()===mesh')
        # Project a whole native circular rim; retain analytic curve parameters.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-tool=circle]').click();page.locator('#f_r').fill('1');apply()
        page.locator('[data-feature=extrude]').click();page.locator('#f_distance').fill('1');apply()
        page.locator('[data-feature=path]').click();page.locator('#spatial_project_edge').click()
        page.locator('[data-view=top]').click();click_world([0,25.4,25.4])
        page.wait_for_function("document.querySelector('#spatial_sketch_note')?.textContent.includes('1 projected reference edge')")
        apply()
        circle=page.evaluate("mesh.spatial_paths.find(p=>p.id===selected).projected[0]")
        assert circle['kind']=='circle'
        assert abs(math.hypot(*circle['u'])-25.4)<1e-6
        assert abs(math.hypot(*circle['v'])-25.4)<1e-6
        # Select a projected circular reference at an interior curve parameter.
        projected_id=page.evaluate('selected')
        projected_curve_id=circle['id']
        page.locator('[data-feature=path]').click()
        page.locator('[data-view=bottom]').click()
        click_world([25.4*math.cos(.7),25.4*math.sin(.7),0])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='1 vertices'")
        row=page.evaluate('draft.path_sources[0]')
        assert row['path_ref']==projected_id and row['path_curve']==projected_curve_id
        t=row['fraction']
        assert 0<=t<=1
        click_world([0,0,0])
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        apply()
        dependent_id=page.evaluate('selected')
        def check_curve_snap():
            p=page.evaluate('([id,curve,t])=>{const c=mesh.spatial_paths.find(p=>p.id===id).projected.find(c=>c.id===curve);return ezcadProjectedCurvePoint(c,t)}',[projected_id,projected_curve_id,t])
            actual=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id).points[0]',dependent_id)
            assert max(abs(v-w) for v,w in zip(p,actual))<1e-6
        check_curve_snap()
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'projected-interior.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            check_curve_snap()
        # Driving 3D dimensions on two planes, without creating a solid.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('#offset_datum').click();page.locator('#datum_graph_plane').click()
        page.locator('#datum_graph_plane_ref').select_option('origin:XY')
        page.locator('#f_offset').fill('1 1/2');live();apply()
        upper_id=page.evaluate('selected')
        upper_name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',upper_id)
        page.locator('[data-feature=path]').click()
        page.locator('[data-view=top]').click()
        click_world([0,0,0])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='1 vertices'")
        page.locator('#spatial_u').fill('0');page.locator('#spatial_v').fill('0')
        page.locator('#spatial_set_point').click()
        page.locator('#spatial_sketch_plane').select_option('datum:'+upper_id)
        click_world([9.525,12.7,38.1])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='2 vertices'&&!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_u').fill('3/8');page.locator('#spatial_v').fill('1/2')
        page.locator('#spatial_set_point').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_segment_length').fill('1 5/8')
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert '1.625 in' in page.locator('#spatial_segment_readout').inner_text()
        apply()
        driven_id=page.evaluate('selected')
        driven_name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',driven_id)
        def driven_points():return page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id).points',driven_id)
        a,b=driven_points()
        assert abs(math.dist(a,b)-41.275)<1e-6
        page.get_by_text(upper_name,exact=True).dblclick()
        page.locator('#f_offset').fill('1');live();apply()
        a,b=driven_points()
        assert abs(b[2]-25.4)<1e-6 and abs(math.dist(a,b)-41.275)<1e-6
        committed=page.evaluate('JSON.stringify(model)')
        page.get_by_text(driven_name,exact=True).dblclick()
        page.wait_for_function("selectionGeometry()!==mesh&&!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_segment_direction').select_option('+X')
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("document.querySelector('#spatial_sketch_note')?.textContent.includes('conflict')")
        assert not page.locator('#apply').is_enabled()
        assert page.evaluate('JSON.stringify(model)')==committed
        page.locator('#spatial_segment_direction').select_option('+Z')
        page.locator('#spatial_segment_length').fill('1')
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        apply()
        a,b=driven_points()
        assert max(abs(v-w) for v,w in zip(b,[0,0,25.4]))<1e-6
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'driven-spatial.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            a,b=driven_points()
            assert max(abs(v-w) for v,w in zip(b,[0,0,25.4]))<1e-6
        # Graphical inline dimensions, named relations and visible DOF.
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#new').click();ready()
        page.locator('[data-feature=path]').click()
        page.locator('[data-view=top]').click()
        click_world([0,0,0])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='1 vertices'")
        page.locator('#spatial_u').fill('0');page.locator('#spatial_v').fill('0')
        page.locator('#spatial_set_point').click()
        click_world([25.4,0,0])
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_segment_name').fill('span')
        page.locator('#spatial_segment_direction').select_option('+X')
        page.locator('#spatial_segment_length').fill('1')
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        first_vertex=page.evaluate('draft.path_sources[1].id')
        first_label=page.locator('[data-spatial-dimension="'+first_vertex+'"]')
        first_label.dblclick()
        page.locator('#spatial_inline_dimension').fill('1 1/4')
        page.locator('#spatial_inline_dimension').press('Enter')
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'span = 1.25 in' in first_label.inner_text()
        page.locator('#spatial_sketch_pick').click()
        click_world([31.75,25.4,0])
        page.wait_for_function("document.querySelector('#spatial_sketch_count')?.textContent==='3 vertices'&&!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_segment_name').fill('leg')
        page.locator('#spatial_segment_length').fill('=span*2')
        page.locator('#spatial_segment_direction').select_option('perpendicular')
        page.locator('#spatial_segment_reference').select_option(first_vertex)
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'Local endpoint DOF: 2' in page.locator('#spatial_dof').inner_text()
        second_vertex=page.evaluate('draft.path_sources[2].id')
        assert '⊥' in page.locator('[data-spatial-dimension="'+second_vertex+'"]').inner_text()
        apply()
        equation_path_id=page.evaluate('selected')
        equation_path_name=page.evaluate('(id)=>model.features.find(f=>f.id===id).name',equation_path_id)
        def check_equation_path(span):
            p=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',equation_path_id)
            a,b,c=p['points']
            assert abs(math.dist(a,b)-span*25.4)<1e-6
            assert abs(math.dist(b,c)-span*50.8)<1e-6
            assert abs(b[0]-c[0])<1e-6 and c[1]>b[1]
            assert p['endpoint_dof']==[2,0,0]
        check_equation_path(1.25)
        page.get_by_text(equation_path_name,exact=True).dblclick()
        page.wait_for_function("selectionGeometry()!==mesh&&!document.querySelector('#apply')?.disabled")
        page.locator('[data-spatial-dimension="'+first_vertex+'"]').dblclick()
        page.locator('#spatial_inline_dimension').fill('1 1/2')
        page.locator('#spatial_inline_dimension').press('Enter')
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        apply()
        check_equation_path(1.5)
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'spatial-equations.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            check_equation_path(1.5)
        # Close the existing named 3D path and solve its length network together.
        page.get_by_text(equation_path_name,exact=True).dblclick()
        page.wait_for_function("selectionGeometry()!==mesh&&!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_close_path').check()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'Coupled numerical DOF: 2' in page.locator('#spatial_dof').inner_text()
        # Remove only the relation directly from its viewport glyph. Keep the
        # named driving dimension and equation, then drive the closing edge.
        page.locator('[data-spatial-dimension="'+second_vertex+'"]').click(button='right')
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert '⊥' not in page.locator('[data-spatial-dimension="'+second_vertex+'"]').inner_text()
        assert 'Coupled numerical DOF: 3' in page.locator('#spatial_dof').inner_text()
        page.locator('#spatial_closing_length').fill('4')
        page.locator('#spatial_set_closing').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'Coupled numerical DOF: 2' in page.locator('#spatial_dof').inner_text()
        assert 'Closing length: 4 in' in page.locator('#spatial_closing_actual').inner_text()
        apply()
        def check_closed():
            p=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',equation_path_id)
            a,b,c=p['points']
            assert p['closed'] and p['network_dof']==2
            assert abs(math.dist(a,b)-38.1)<1e-6
            assert abs(math.dist(b,c)-76.2)<1e-6
            assert abs(math.dist(c,a)-101.6)<1e-6
            assert page.evaluate("model.parameters.leg.expression")== '=span*2'
        check_closed()
        committed=page.evaluate('JSON.stringify(model)')
        page.get_by_text(equation_path_name,exact=True).dblclick()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_closing_length').fill('5')
        page.locator('#spatial_set_closing').click()
        page.wait_for_function("document.querySelector('#spatial_sketch_note')?.textContent.includes('conflict')")
        assert not page.locator('#apply').is_enabled()
        assert page.evaluate('JSON.stringify(model)')==committed
        page.locator('#cancel').click()
        check_closed()
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'closed-spatial.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            check_closed()
        # Direct closing-edge dimension edit, then reopen without losing the
        # coupled solver or named segment relationships.
        page.get_by_text(equation_path_name,exact=True).dblclick()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        closing_label=page.locator('[data-spatial-dimension="@closing"]')
        closing_label.dblclick()
        page.locator('#spatial_inline_dimension').fill('3 3/4')
        page.locator('#spatial_inline_dimension').press('Enter')
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'Close: 3.75 in' in closing_label.inner_text()
        apply()
        receipt=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',equation_path_id)
        a,b,c=receipt['points']
        assert abs(math.dist(a,c)-95.25)<1e-6
        seeds=page.evaluate('(id)=>model.features.find(f=>f.id===id).path_sources',equation_path_id)
        for row in seeds:
            assert max(abs(a-b) for a,b in zip(row['position'],receipt['seed_positions'][row['id']]))<1e-6
        page.get_by_text(equation_path_name,exact=True).dblclick()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        page.locator('#spatial_close_path').uncheck()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert page.locator('#spatial_coupled').is_checked()
        assert page.locator('#spatial_preserve_branch').is_checked()
        page.locator('#spatial_preserve_branch').uncheck()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert not closing_label.is_visible()
        page.locator('#spatial_segment').select_option(second_vertex)
        page.locator('#spatial_segment_length').fill('')
        page.locator('#spatial_segment_name').fill('')
        page.locator('#spatial_segment_direction').select_option('perpendicular')
        page.locator('#spatial_segment_reference').select_option(first_vertex)
        page.locator('#spatial_set_segment').click()
        page.wait_for_function("!document.querySelector('#apply')?.disabled")
        assert 'Coupled numerical DOF: 3' in page.locator('#spatial_dof').inner_text()
        apply()
        def check_open_network():
            p=page.evaluate('(id)=>mesh.spatial_paths.find(p=>p.id===id)',equation_path_id)
            assert not p['closed'] and p['network_dof']==3
            a,b,c=p['points']
            u=[q-r for q,r in zip(b,a)]
            v=[q-r for q,r in zip(c,b)]
            assert abs(math.dist(a,b)-38.1)<1e-6
            assert abs(sum(q*r for q,r in zip(u,v))/(math.hypot(*u)*math.hypot(*v)))<1e-7
            assert page.evaluate("(id)=>model.features.find(f=>f.id===id).path_solver",equation_path_id)=='coupled'
            assert page.evaluate("(id)=>!('closing_length' in model.features.find(f=>f.id===id))",equation_path_id)
        check_open_network()
        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as result:page.locator('#save').click()
            path=Path(tmp)/'open-coupled.ezcad';result.value.save_as(path)
            page.locator('#file').set_input_files(str(path));ready()
            check_open_network()
        assert not errors,errors
        browser.close()
    print('PASS: graphical face offset and midplane, exact preview, upstream regeneration and native reopen')
finally:
    server.terminate();server.wait(timeout=10)
