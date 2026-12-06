"""Benchmark E: invalid input, failed features, cancellation and undo through the GUI."""
import json, math, sys
import os
sys.path.insert(0, os.path.dirname(__file__))
from gui_harness import app
IN=25.4
results=[]
def check(name,cond,detail=''):
    results.append((name,bool(cond),detail));print(('PASS ' if cond else 'FAIL ')+name,detail)
with app(port=18811,width=1440,height=900) as page:
    box=page.locator('#canvas').bounding_box()
    st=lambda: page.locator('#status').inner_text()
    def ready(): page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
    def settle(): page.wait_for_timeout(1200)
    def click_sketch(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
    snap=lambda: page.evaluate('JSON.stringify(model)')
    # Base part
    page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); page.locator('[data-profile="rectangle"]').click()
    click_sketch([-30,-15]); click_sketch([30,15]); page.locator('#f_w').fill('3'); page.locator('#f_h').fill('1.5'); page.locator('#f_w').dispatch_event('input')
    page.locator('#finish_sketch').click(); ready()
    page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill('0.5'); page.locator('#apply').click(); ready()
    base_vol=page.evaluate('mesh.properties.volume'); base=snap(); hist=page.evaluate('history.length')
    # E1 self-intersecting polyline sketch
    page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); page.locator('[data-profile="polygon"]').click()
    for p in ([0,0],[20,20],[20,0],[0,20]): click_sketch(p)
    page.keyboard.press('Enter'); page.locator('#finish_sketch').click(); settle()
    msg=st(); check('E1 self-intersecting profile rejected with explanation','crosses itself' in msg and ' in' in msg,msg)
    page.keyboard.press('Escape'); settle()
    check('E1 document unchanged after Escape',snap()==base)
    check('E1 Escape leaves no active tool',page.evaluate('draft===null && mode==="model"'))
    # E2 oversized fillet
    page.locator('[data-feature="fillet"]').click(); page.locator('#f_size').fill('2')
    page.locator('#apply').click(); settle(); msg=st()
    check('E2 oversized fillet explained','fillet' in msg.lower() and ('reduce' in msg.lower() or 'larger' in msg.lower()),msg)
    check('E2 model unchanged after failed fillet',page.evaluate('JSON.stringify(model)')==base and abs(page.evaluate('mesh.properties.volume')-base_vol)<1e-9)
    page.keyboard.press('Escape'); settle()
    # E3 hole then upstream edit moving the part away from the hole
    page.locator('[data-work="hole"]').click(); page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('through_all')
    page.locator('#f_x').fill('1'); page.locator('#f_y').fill('0'); page.locator('#f_diameter').fill('1/4'); page.locator('#apply').click(); ready()
    good=snap(); gv=page.evaluate('mesh.properties.volume')
    name=page.evaluate("model.features.find(f=>f.type==='sketch').name")
    page.get_by_text(name,exact=True).first.dblclick(); page.locator('#f_w').fill('1'); page.locator('#f_w').dispatch_event('input')
    page.locator('#finish_sketch').click(); settle(); msg=st()
    check('E3 broken downstream hole localized',('hole' in msg.lower() or 'feature 3' in msg.lower()),msg)
    check('E3 last valid model kept',snap()==good and abs(page.evaluate('mesh.properties.volume')-gv)<1e-9)
    page.keyboard.press('Escape'); settle()
    check('E3 Escape after failed edit restores',snap()==good and page.evaluate('draft===null'))
    # E4 cancel a feature dialog
    page.locator('[data-feature="chamfer"]').click(); page.locator('#f_size').fill('0.05'); page.locator('#cancel').click(); settle()
    check('E4 Cancel adds nothing',snap()==good)
    # E5 undo/redo chain across create, edit, delete
    n0=page.evaluate('model.features.length')
    page.locator('[data-feature="chamfer"]').click(); page.locator('#f_size').fill('0.03'); page.locator('#apply').click(); ready()
    with_ch=snap(); n1=page.evaluate('model.features.length')
    page.keyboard.press('Control+z'); ready(); a=snap()
    page.keyboard.press('Control+y'); ready(); b=snap()
    page.keyboard.press('Control+z'); ready(); c=snap()
    check('E5 undo removes created feature',a==good and n1==n0+1)
    check('E5 redo (Ctrl+Y) restores it',b==with_ch)
    check('E5 undo again consistent',c==good)
    # E6 numeric garbage in a field
    page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill('abc'); page.locator('#apply').click(); settle(); msg=st()
    check('E6 invalid number rejected',snap()==good,msg)
    check('E6 message names the field','distance' in msg.lower() and 'float()' not in msg,msg)
    page.keyboard.press('Escape'); settle()
    check('E7 no JS errors',not page.errors,str(page.errors))
fails=[r for r in results if not r[1]]
print(f'{len(results)-len(fails)}/{len(results)} passed')
sys.exit(1 if fails else 0)
