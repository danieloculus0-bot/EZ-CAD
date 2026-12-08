"""Benchmark B: machined component through the GUI; modify early features, verify downstream."""
import math, sys, tempfile
from pathlib import Path
import cadquery as cq
import os
sys.path.insert(0, os.path.dirname(__file__))
from gui_harness import app
IN=25.4
SHOTS=Path(tempfile.gettempdir())/'ezcad-benchmark-b';SHOTS.mkdir(exist_ok=True)
def analytic(W,T):
    v=W*3*T                          # base block (in^3)
    v-=2*1*.375                       # pocket, sketched on the top face
    r,R,h=.266/2,.4375/2,.25          # counterbore x2 through
    v-=2*(math.pi*r*r*T+math.pi*(R*R-r*r)*h)
    v-=4*math.pi*.075**2*T            # 4-hole bolt circle through
    return v*IN**3
with app(port=18812,width=1440,height=900) as page:
    box=page.locator('#canvas').bounding_box()
    def ready(): page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
    def vol(): return page.evaluate('mesh.properties.volume')
    def cs(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
    def cm(p): x,y=page.evaluate('(p)=>project(p)',p)[:2]; page.mouse.click(box['x']+x,box['y']+y)
    def rect(w,h,x=0,y=0):
        page.locator('[data-profile="rectangle"]').click(); cs([-10,-10]); cs([10,10])
        for k,v in (('w',w),('h',h),('x',x),('y',y)): page.locator('#f_'+k).fill(str(v))
        page.locator('#f_w').dispatch_event('input')
    # 1 Base block 4 x 3 x 1 in
    page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); rect(4,3)
    page.locator('#finish_sketch').click(); ready()
    page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill('1'); page.locator('#apply').click(); ready()
    # 2 Pocket sketched on the picked top face, cut 3/8 deep
    page.evaluate("setView('iso');fit()")
    page.locator('#new_sketch').click(); page.get_by_role('button',name='Select planar face in viewport').click()
    cm([0,-.8*IN,1*IN]); page.wait_for_timeout(600)
    rect(2,1,0,.5)
    page.locator('#finish_sketch').click(); ready()
    page.locator('[data-feature="extrude"]').click(); page.locator('#f_operation').select_option('cut'); page.locator('#f_distance').fill('-3/8')
    page.locator('#apply').click(); ready()
    # 3 Counterbored through hole + rectangular pattern
    page.locator('[data-work="hole"]').click(); page.locator('#f_hole_kind').select_option('counterbore')
    page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('through_all')
    for k,v in (('x','-1.5'),('y','-1'),('diameter','0.266'),('head_diameter','7/16'),('head_depth','1/4')): page.locator('#f_'+k).fill(v)
    page.locator('#apply').click(); ready()
    cb=page.evaluate("model.features.at(-1).id")
    page.locator('[data-work="linear_pattern"]').click(); page.locator('#f_source').select_option(cb); page.locator('#f_axis').select_option('X')
    page.locator('#f_count').fill('2'); page.locator('#f_spacing').fill('3'); page.locator('#apply').click(); ready()
    # 4 Bolt circle off the origin: hole + circular pattern about (0,-1)
    page.locator('[data-work="hole"]').click(); page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('through_all')
    for k,v in (('x','0.5'),('y','-0.75'),('diameter','0.15')): page.locator('#f_'+k).fill(v)
    page.locator('#apply').click(); ready(); bh=page.evaluate("model.features.at(-1).id")
    page.locator('[data-work="circular_pattern"]').click(); page.locator('#f_source').select_option(bh)
    page.locator('#f_axis').select_option('Z'); page.locator('#f_count').fill('4'); page.locator('#f_angle').fill('360')
    page.locator('#f_center_x').fill('0'); page.locator('#f_center_y').fill('-0.75'); page.locator('#f_center_z').fill('0')
    page.locator('#apply').click(); ready()
    v1=vol(); a1=analytic(4,1); print('after features',v1,a1)
    assert abs(v1-a1)<1e-3,(v1,a1)
    page.screenshot(path=str(SHOTS/'1_machined.png'))
    # 5 Modify early features: base width 4->5 and thickness 1->1.25
    page.get_by_text('Sketch 1',exact=True).first.dblclick(); page.locator('#f_w').fill('5'); page.locator('#f_w').dispatch_event('input')
    page.locator('#finish_sketch').click(); ready()
    page.get_by_text('Extrude 1',exact=True).first.dblclick(); page.locator('#f_distance').fill('1 1/4'); page.locator('#apply').click(); ready()
    v2=vol(); a2=analytic(5,1.25); print('after edits',v2,a2)
    page.screenshot(path=str(SHOTS/'2_regenerated.png'))
    assert abs(v2-a2)<1e-3,(v2,a2)
    # The pocket follows the top face: material above z=1.25-3/8 at pocket center is gone.
    with page.expect_download() as d:
        page.locator('[data-cad-tab="output"]').click(); page.locator('#export').click(); page.locator('[data-out="STEP"]').click()
    step=Path(tempfile.mkdtemp())/'b.step'; d.value.save_as(step); s=cq.importers.importStep(str(step)).val()
    assert not s.isInside(cq.Vector(0,.5*IN,1.1*IN)) and s.isInside(cq.Vector(0,.5*IN,.7*IN))
    for x,y in ((.5,-.75),(0,-.25),(-.5,-.75),(0,-1.25),(-1.5,-1),(1.5,-1)):
        assert not s.isInside(cq.Vector(x*IN,y*IN,.3*IN)),(x,y)
    assert not page.errors, page.errors
    print('PASS: Benchmark B machined part through GUI; early edits regenerate pocket, counterbores, bolt circle exactly')
