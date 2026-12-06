"""Benchmark D: parametric enclosure (shell, bosses with holes, side opening, rib, lid) driven by named parameters."""
import math, sys, tempfile
from pathlib import Path
import cadquery as cq
import os
sys.path.insert(0, os.path.dirname(__file__))
from gui_harness import app
IN=25.4
with app(port=18815,width=1440,height=900) as page:
    box=page.locator('#canvas').bounding_box()
    page.on('dialog',lambda d:d.accept(d.default_value) if d.type=='prompt' else d.accept())
    def ready():
        try: page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
        except Exception:
            None; raise SystemExit('STALL status='+page.locator('#status').inner_text())
    def cs(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
    def cm(p): x,y=page.evaluate('(p)=>project(p)',p)[:2]; page.mouse.click(box['x']+x,box['y']+y)
    def profile(kind,**dims):
        page.locator(f'[data-profile="{kind}"]').click(); cs([-5,-5]); cs([5,5])
        for k,v in dims.items(): page.locator('#f_'+k).fill(str(v))
        page.locator('#f_'+next(iter(dims))).dispatch_event('input')
    def extrude(dist,op='join'):
        page.locator('[data-feature="extrude"]').click(); page.locator('#f_operation').select_option(op); page.locator('#f_distance').fill(str(dist)); page.locator('#apply').click(); ready()
    def face_sketch(point):
        page.evaluate("setView('iso');fit()"); page.locator('#new_sketch').click()
        page.get_by_role('button',name='Select planar face in viewport').click(); cm(point); page.wait_for_timeout(600)
    # Body 4 x 3 x 2 in, shelled open at the top, wall 0.1 in
    page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); profile('rectangle',w=4,h=3,x=0,y=0)
    page.locator('#finish_sketch').click(); ready(); extrude(2)
    page.locator('[data-feature="shell"]').click(); page.locator('#f_size').fill('0.1'); page.locator('#apply').click(); ready()
    # Mounting boss on the picked inner floor, patterned; blind pilot hole in each boss
    face_sketch([0,.9*IN,.1*IN]); profile('circle',r=.15,x=-1.5,y=-1)
    page.locator('#finish_sketch').click(); ready(); extrude(.75)
    boss=page.evaluate("model.features.at(-1).id")
    page.locator('[data-work="linear_pattern"]').click(); page.locator('#f_source').select_option(boss); page.locator('#f_axis').select_option('X')
    page.locator('#f_count').fill('2'); page.locator('#f_spacing').fill('3'); page.locator('#apply').click(); ready()
    page.locator('[data-work="hole"]').click(); page.locator('#f_start').select_option('surface'); page.locator('#f_extent').select_option('distance')
    for k,v in (('x','-1.5'),('y','-1'),('diameter','0.089'),('depth','0.5')): page.locator('#f_'+k).fill(v)
    page.locator('#apply').click(); ready(); pilot=page.evaluate("model.features.at(-1).id")
    page.locator('[data-work="linear_pattern"]').click(); page.locator('#f_source').select_option(pilot); page.locator('#f_axis').select_option('X')
    page.locator('#f_count').fill('2'); page.locator('#f_spacing').fill('3'); page.locator('#apply').click(); ready()
    # Connector opening sketched on the picked front wall face, cut 0.2 in inward
    face_sketch([0,-1.5*IN,1*IN]); profile('rectangle',w=1,h=.5,x=0,y=0)
    page.locator('#finish_sketch').click(); ready(); extrude(-.2,'cut')
    # Stiffening rib across the floor
    page.locator('#native_rib').click()
    page.locator('#f_offset').fill('0.1'); page.locator('#f_thickness').fill('0.08'); page.locator('#f_distance').fill('0.4')
    page.locator('#reinforce_segments').fill('[[["-1.95","0.5"],["1.95","0.5"]]]'); page.locator('#apply').click(); ready()
    # Lid as an independent body above the opening
    page.locator('#new_sketch').click(); page.locator('#new_plane_offset').fill('2'); page.locator('[data-plane="XY"]').click()
    profile('rectangle',w=4,h=3,x=0,y=0); page.locator('#finish_sketch').click(); ready(); extrude(.1,'new_body')
    assert page.evaluate('mesh.properties.solids')==2
    # Parameters: name the drivers, link lid to body, then edit them
    page.locator('#wb_parameters').click()
    dlg=page.locator('#ez_workbench_dialog')
    def name(what,new): dlg.get_by_label('Parameter name for '+what,exact=True).fill(new)
    def eq(what,v): dlg.get_by_label('Equation for '+what,exact=True).fill(v)
    sk=page.evaluate("model.features.filter(f=>f.type==='sketch').map(f=>f.name)")
    ex=page.evaluate("model.features.filter(f=>f.type==='extrude').map(f=>f.name)")
    name(f'{sk[0]} / w','length'); name(f'{sk[0]} / h','width'); name('Shell 1 / size','wall')
    eq(f'{sk[-1]} / w','=length'); eq(f'{sk[-1]} / h','=width')       # lid follows body
    eq(f'{sk[-1]} / offset','=height'); name(f'{ex[0]} / distance','height')
    eq(f'{ex[-1]} / distance','=wall')                                    # lid thickness = wall
    dlg.get_by_role('button',name='Apply equations and rebuild').click(); ready()
    dlg.get_by_label('Equation for '+f'{sk[0]} / w',exact=True).fill('5')
    dlg.get_by_label('Equation for '+f'{sk[0]} / h',exact=True).fill('3 1/2')
    dlg.get_by_label('Equation for Shell 1 / size',exact=True).fill('1/8')
    dlg.get_by_label('Equation for '+f'{ex[0]} / distance',exact=True).fill('2.5')
    dlg.get_by_role('button',name='Apply equations and rebuild').click()
    page.wait_for_function("mesh.properties && Math.abs(mesh.properties.bounds[0]-127)<1e-6",timeout=60000)
    params=page.evaluate('model.parameters')
    page.keyboard.press('Escape')
    with page.expect_download() as d:
        page.locator('[data-cad-tab="output"]').click(); page.locator('#export').click(); page.locator('[data-out="STEP"]').click()
    step=Path(tempfile.mkdtemp())/'d.step'; d.value.save_as(step)
    solids=cq.importers.importStep(str(step)).vals()[0].Solids()
    body=max(solids,key=lambda s:s.BoundingBox().zlen); lid=[s for s in solids if s is not body][0]
    bb,lb=body.BoundingBox(),lid.BoundingBox()
    print('BB body',[round(v/IN,4) for v in (bb.xlen,bb.ylen,bb.zlen)],'lid',[round(v/IN,4) for v in (lb.xlen,lb.ylen,lb.zlen,lb.zmin)]);print('PARAMS',{k:v.get('expression') for k,v in params.items()})
    chk=lambda c,m: (print(('ok   ' if c else 'FAIL ')+m), c)[1]
    results=[chk(abs(bb.xlen-5*IN)<1e-6 and abs(bb.ylen-3.5*IN)<1e-6 and abs(bb.zlen-2.5*IN)<1e-6,'body 5 x 3.5 x 2.5 in'),
      chk(abs(lb.xlen-5*IN)<1e-6 and abs(lb.ylen-3.5*IN)<1e-6 and abs(lb.zlen-.125*IN)<1e-6 and abs(lb.zmin-2.5*IN)<1e-6,'lid follows length/width/height, thickness = wall 1/8'),
      chk(body.isInside(cq.Vector(IN,-.5*IN,.11*IN)) and not body.isInside(cq.Vector(IN,-.5*IN,.14*IN)),'floor is now 1/8 thick'),
      chk(body.isInside(cq.Vector(-1.5*IN+.12*IN,-1*IN,.5*IN)) and body.isInside(cq.Vector(1.5*IN+.12*IN,-1*IN,.5*IN)),'both bosses stand on the floor'),
      chk(not body.isInside(cq.Vector(-1.5*IN,-1*IN,.75*IN)) and not body.isInside(cq.Vector(1.5*IN,-1*IN,.75*IN)),'pilot holes remain in both bosses'),
      chk(not body.isInside(cq.Vector(0,-1.75*IN+.06*IN,1.25*IN)) and body.isInside(cq.Vector(1.5*IN,-1.75*IN+.06*IN,1.25*IN)),'connector opening cuts through the front wall'),
      chk(body.isInside(cq.Vector(0,.5*IN,.3*IN)),'rib present'),
      chk(set(['length','width','wall','height'])<=set(params),'named parameters stored'),
      chk(not page.errors,'no JS errors')]
    print('PASS' if all(results) else 'FAIL','Benchmark D parametric enclosure',sum(results),'/',len(results))
    sys.exit(0 if all(results) else 1)
