"""Benchmark C: native parts -> assembly -> revolute joint -> part edit via Open Part / Update Assembly."""
import json, math, sys, tempfile
from pathlib import Path
import numpy as np
import os
sys.path.insert(0, os.path.dirname(__file__))
from gui_harness import app
IN=25.4; TMP=Path(tempfile.mkdtemp())
with app(port=18813,width=1440,height=900) as page:
    box=page.locator('#canvas').bounding_box()
    names={'next':None}
    page.on('dialog',lambda d:d.accept(names['next']) if d.type=='prompt' else d.accept())
    def ready(): page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
    def cs(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
    def part(w,h,t,hx,name):
        page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); page.locator('[data-profile="rectangle"]').click()
        cs([-10,-10]); cs([10,10]); page.locator('#f_w').fill(str(w)); page.locator('#f_h').fill(str(h)); page.locator('#f_w').dispatch_event('input')
        page.locator('#finish_sketch').click(); ready()
        page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill(str(t)); page.locator('#apply').click(); ready()
        page.locator('[data-work="hole"]').click(); page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('through_all')
        page.locator('#f_x').fill(str(hx)); page.locator('#f_y').fill('0'); page.locator('#f_diameter').fill('1/2'); page.locator('#apply').click(); ready()
        names['next']=name.rsplit('.',1)[0]
        with page.expect_download() as d: page.locator('#save').click()
        assert d.value.suggested_filename==name,d.value.suggested_filename
        path=TMP/name; d.value.save_as(path); return path
    base=part(3,3,.5,0,'base.ezpt')
    page.locator('#new').click(); page.wait_for_timeout(800)
    arm=part(4,1,.25,-1.5,'arm.ezpt')
    page.locator('#new').click(); page.wait_for_timeout(800)
    # Assembly: place base (grounded) and arm on top with a revolute joint about the hole axis.
    page.locator('[data-cad-tab="assembly"]').click()
    with page.expect_file_chooser() as fc: page.locator('#add_component').click()
    fc.value.set_files(str(base)); page.locator('#apply').click(); ready()
    with page.expect_file_chooser() as fc: page.locator('#add_component').click()
    fc.value.set_files(str(arm))
    page.locator('#f_tx').fill('1.5'); page.locator('#f_tz').fill('0.5')
    page.locator('#joint_parent').select_option(label='base.ezpt'); page.locator('#joint_kind').select_option('revolute')
    page.locator('#joint_axis').fill('[0,0,1]'); page.locator('#joint_pivot').fill('[0,0,0]')
    page.locator('#apply').click(); ready()
    n=page.evaluate('model.features.length'); assert n==2,n
    bb0=page.evaluate('mesh.properties.bounds')
    # Drive the joint to 90 degrees through the motion panel.
    page.locator('#drive_joint').click(); page.locator('#motion_value').evaluate("el=>{el.value=90;el.dispatchEvent(new Event('input'))}")
    page.wait_for_function("document.querySelector('#status').textContent.includes('Motion preview')")
    page.locator('#motion_apply').click(); ready()
    arm_id=page.evaluate("model.features[1].id"); assert page.evaluate("model.features[1].joint.value")==90
    bb90=page.evaluate('mesh.properties.bounds')
    # Arm (4 in long, pivot 1.5 in from its center) swings from +X to +Y: overall X shrinks to the 3 in base.
    assert abs(bb0[0]-(1.5+2+1.5)*IN)<1e-3 and abs(bb90[0]-3*IN)<1e-3 and abs(bb90[1]-(1.5+2+1.5)*IN)<1e-3,(bb0,bb90)
    page.screenshot(path=str(TMP/'assembly.png'))
    # Edit the base part in context: Open Part -> thicken -> Update Assembly.
    page.locator('#tree').get_by_text('base.ezpt',exact=True).click(); page.locator('#component_open').click(); page.locator('#component_update').wait_for()
    assert page.locator('#component_update').count()==1
    page.get_by_text('Extrude 1',exact=True).first.dblclick(); page.locator('#f_distance').fill('3/4'); page.locator('#apply').click(); ready()
    page.locator('#component_update').click(); page.wait_for_function("document.querySelector('#status').textContent.startsWith('Assembly')",timeout=30000); print('STATUS',page.locator('#status').inner_text())
    feats=page.evaluate('model.features')
    assert len(feats)==2 and feats[1]['id']==arm_id and feats[1]['joint']['value']==90, feats[1].get('joint')
    base_doc=feats[0]['document']; ext=next(f for f in base_doc['features'] if f['type']=='extrude')
    assert abs(ext['distance']-.75*IN)<1e-9
    vol=page.evaluate('mesh.properties.volume')
    expected=(3*3*.75-math.pi*.25**2*.75 + 4*1*.25-math.pi*.25**2*.25)*IN**3
    assert abs(vol-expected)<1e-2,(vol,expected)
    assert not page.errors,page.errors
    print('PASS: Benchmark C parts->assembly->revolute 90 deg->Open Part edit->Update Assembly keeps joint',round(vol,3))
