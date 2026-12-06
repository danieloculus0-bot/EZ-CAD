"""Benchmark A: mechanical bracket through ordinary GUI interaction (imperial defaults)."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import json, math, sys, tempfile
from pathlib import Path
import cadquery as cq
from gui_harness import app
SHOTS=Path(tempfile.gettempdir())/'ezcad-benchmark-a';SHOTS.mkdir(exist_ok=True)
IN=25.4
def run():
    with app(port=18810,width=1440,height=900) as page:
        box=page.locator('#canvas').bounding_box()
        def ready(): page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
        def vol(): return page.evaluate('mesh.properties.volume')
        def click_model(p): x,y=page.evaluate('(p)=>project(p)',p)[:2]; page.mouse.click(box['x']+x,box['y']+y)
        def click_sketch(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
        assert page.evaluate('model.units')=='in'
        # 1. Sketch on XY, rectangle drawn with two clicks, then exact dimensions as expressions.
        page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click()
        page.locator('[data-profile="rectangle"]').click()
        click_sketch([-40,-20]); click_sketch([40,20])
        page.locator('#f_w').fill('3 in + 1'); page.locator('#f_h').fill('2'); page.locator('#f_x').fill('0'); page.locator('#f_y').fill('0')
        page.locator('#f_w').dispatch_event('input');page.locator('#f_h').dispatch_event('input')
        page.screenshot(path=str(SHOTS/'1_sketch.png'))
        page.locator('#finish_sketch').click(); ready()
        sk=page.evaluate("model.features.find(f=>f.type==='sketch')")
        assert abs(sk['w']-4*IN)<1e-9 and abs(sk['h']-2*IN)<1e-9, sk
        # 2. Extrude 1/2 in.
        page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill('1/2'); page.locator('#apply').click(); ready()
        assert abs(vol()-4*2*.5*IN**3)<1e-3, vol()
        # 3. Through hole from the part surface, then a rectangular pattern.
        page.locator('[data-work="hole"]').click()
        page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('through_all')
        page.locator('#f_x').fill('-1.5'); page.locator('#f_y').fill('0'); page.locator('#f_diameter').fill('0.257')
        page.locator('#apply').click(); ready()
        r=.257/2*IN; hole=math.pi*r*r*.5*IN
        assert abs(vol()-(4*2*.5*IN**3-hole))<1e-3
        page.locator('[data-work="linear_pattern"]').click()
        page.locator('#f_source').select_option(page.evaluate("model.features.find(f=>f.type==='hole').id"))
        page.locator('#f_axis').select_option('X'); page.locator('#f_count').fill('2'); page.locator('#f_spacing').fill('3')
        page.locator('#apply').click(); ready()
        assert abs(vol()-(4*2*.5*IN**3-2*hole))<1e-3
        # 4. Fillet: pick the four vertical corner edges in the viewport.
        page.evaluate("setView('iso');fit()")
        page.locator('[data-feature="fillet"]').click(); page.locator('#f_size').fill('1/4')
        corners=[[sx*2*IN,sy*IN,.25*IN] for sx in (-1,1) for sy in (-1,1)]
        visible=[c for c in corners if not (c[0]>0 and c[1]>0)]  # back corner is hidden in iso
        for c in visible: click_model(c)
        page.screenshot(path=str(SHOTS/'2_fillet_pick.png'))
        picked=page.evaluate('(draft.edge_refs||[]).length')
        page.locator('#apply').click(); ready()
        fr=.25*IN; corner=(fr*fr-math.pi*fr*fr/4)*.5*IN
        expected=4*2*.5*IN**3-2*hole-picked*corner
        assert abs(vol()-expected)<1e-3,(vol(),expected,picked)
        page.screenshot(path=str(SHOTS/'3_bracket.png'))
        # 5. Return to the first sketch, widen to 5 in, regenerate everything downstream.
        page.get_by_text(sk['name'],exact=True).first.dblclick()
        page.locator('#f_w').fill('5'); page.locator('#f_w').dispatch_event('input')
        page.locator('#finish_sketch').click(); ready()
        expected5=5*2*.5*IN**3-2*hole-picked*corner
        assert abs(vol()-expected5)<1e-3,(vol(),expected5)
        page.screenshot(path=str(SHOTS/'4_edited.png'))
        # 6. Save, start new, reopen.
        page.once('dialog',lambda x:x.accept('bracket'))  # first save asks for a name
        with page.expect_download() as d: page.locator('#save').click()
        assert d.value.suggested_filename=='bracket.ezpt',d.value.suggested_filename
        saved=Path(tempfile.mkdtemp())/d.value.suggested_filename; d.value.save_as(saved)
        before=page.evaluate('JSON.stringify(model)')
        page.once('dialog',lambda x:x.accept()); page.locator('#new').click(); page.wait_for_timeout(800)
        page.locator('#file').set_input_files(str(saved)); ready()
        assert page.evaluate('JSON.stringify(model)')==before
        assert abs(vol()-expected5)<1e-3
        # 7. STEP export and independent re-measurement.
        page.locator('[data-cad-tab="output"]').click(); page.locator('#export').click()
        with page.expect_download() as d: page.locator('[data-out="STEP"]').click()
        step=Path(tempfile.mkdtemp())/'bracket.step'; d.value.save_as(step)
        solid=cq.importers.importStep(str(step)).val()
        bb=solid.BoundingBox()
        assert solid.isValid() and abs(solid.Volume()-expected5)<1e-3,(solid.Volume(),expected5)
        assert abs(bb.xlen-5*IN)<1e-6 and abs(bb.ylen-2*IN)<1e-6 and abs(bb.zlen-.5*IN)<1e-6
        assert not page.errors, page.errors
        return page, saved, round(expected5,6), picked, round(solid.Volume(),6)
if __name__=='__main__':
    try:
        print(run()[2:], 'PASS: GUI bracket benchmark (sketch expressions, extrude, surface/through hole, pattern, viewport fillet picks, early edit, save/reopen, STEP re-measure)')
    except AssertionError as e:
        print('FAIL',e); sys.exit(1)
