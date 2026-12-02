"""Integrated manufacturing workspaces; all models remain local."""
import base64
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

def digest(raw):return hashlib.sha256(raw).hexdigest()
def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def optional_fair(req):
    exe=os.environ.get('EZCAD_FAIR_PYTHON')
    if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():
        raise ValueError('Full PDF extraction needs the existing EZ FAIR Python environment (EZCAD_FAIR_PYTHON)')
    run=subprocess.run([exe,'-I',str(Path(__file__).with_name('workspace_worker.py')),'fair'],input=canonical(req),capture_output=True,timeout=180)
    if len(run.stdout)>40_000_000:raise ValueError('FAIR response too large')
    try:result=json.loads(run.stdout)
    except Exception:raise ValueError('EZ FAIR worker failed to return a report')
    if run.returncode:raise ValueError(result.get('error','EZ FAIR failed'))
    return result

def fair_report(req):
    from .bundled_fair.default_fai_template import create_neutral_fai_template
    from .bundled_fair.fai_template_writer import fill_fai_template_pages
    rows=req.get('rows')
    if req.get('reviewed') is not True or not isinstance(rows,list) or not 1<=len(rows)<=1000:
        raise ValueError('Confirm the reviewed inspection requirements before exporting')
    chars=[]
    for i,r in enumerate(rows,1):
        if not isinstance(r,dict):raise ValueError('Invalid characteristic')
        def text(k):
            v=str(r.get(k,''))
            if len(v)>2000 or v.lstrip().startswith(('=','@','+')):raise ValueError('Invalid characteristic text')
            return v
        def number(k):
            v=r.get(k)
            if v is None or v=='':return None
            v=float(v)
            if not math.isfinite(v):raise ValueError('Nonfinite requirement')
            return v
        nominal=number('nominal');lsl=number('lsl');usl=number('usl')
        if lsl is not None and usl is not None and (lsl>usl or nominal is not None and not lsl<=nominal<=usl):raise ValueError('Invalid limits')
        if (lsl is not None or usl is not None) and r.get('limits_confirmed') is not True:raise ValueError('Confirm limits before export')
        chars.append(SimpleNamespace(char_number=i,reference_location=text('reference_location'),nominal=nominal,lsl=lsl,usl=usl,type=text('type'),raw_text=text('raw_text'),tooling=text('tooling'),comments=text('comments'),actual='',metadata={'tolerance_status':'explicit' if lsl is not None and usl is not None else 'unknown','tolerance_source':'operator_confirmed' if r.get('limits_confirmed') else 'unknown','review_required':False,'drawing_name':str(req.get('drawing_name',''))[:120]}))
    with tempfile.TemporaryDirectory(prefix='ezcad-fair-') as td:
        p=Path(td);template=p/'master.xlsx'
        if req.get('template'):
            raw=base64.b64decode(req['template'],validate=True)
            if len(raw)>8_000_000:raise ValueError('Template too large')
            template.write_bytes(raw)
        else:create_neutral_fai_template(template)
        paths=fill_fai_template_pages(template,chars,p/'inspection.xlsx')
        if len(paths)!=1:raise ValueError('Expected one workbook')
        raw=paths[0].read_bytes()
        if len(raw)>25_000_000:raise ValueError('Workbook too large')
        return {'xlsx':base64.b64encode(raw).decode(),'sha256':digest(raw),'count':len(chars),'actuals_entered':False,'template_sha256':digest(template.read_bytes())}

def cam(req):
    from .bundled_cam.core import Setup,Tool,plan_facing
    from .bundled_cam.stock_sim import simulate_facing
    from .bundled_cam.post import export_plan_json
    from dataclasses import asdict
    from .kernel import rebuild
    model=req['model']
    if any(x.get('type') in ('component','component_pattern','mesh_body') and not x.get('suppressed') for x in model['features']):raise ValueError('Facing preview requires one native solid')
    shape=rebuild(model)
    if shape is None or len(shape.Solids())!=1 or not shape.isValid():raise ValueError('Facing preview requires one valid solid')
    b=shape.BoundingBox();sha=digest(canonical(model))
    if not any(f.geomType()=='PLANE' and f.normalAt().z>.999 and abs(f.Center().z-b.zmax)<1e-5 for f in shape.Faces()):raise ValueError('Facing preview requires a horizontal upper face')
    setup=Setup(**req['setup']);tool=Tool(**req['tool'])
    if setup.width_mm+1e-6<b.xlen or setup.height_mm+1e-6<b.ylen:raise ValueError('Stock must contain part XY bounds')
    plan=plan_facing(setup,tool,sha)
    pitch=max(setup.width_mm,setup.height_mm)/100
    if len(plan.moves)>20000 or len(plan.moves)*math.ceil(setup.width_mm/pitch)*math.ceil(setup.height_mm/pitch)>20_000_000:raise ValueError('Reduce operation complexity')
    stock=simulate_facing(plan,cell_mm=pitch,max_cells=11000)
    return {'plan':json.loads(export_plan_json(plan)),'stock':asdict(stock),'bounds_mm':[b.xlen,b.ylen,b.zlen],'source_sha256':sha,'machine_verified':False}

def execute(req):
    op=req.get('operation')
    if op=='status':
        return {'fair_report':True,'cam_facing':True,'fair_pdf_configured':bool(os.environ.get('EZCAD_FAIR_PYTHON'))}
    if op=='fair_report':return fair_report(req)
    if op in ('fair_extract','fair_pdf_report'):
        return optional_fair({**req,'operation':'extract' if op=='fair_extract' else 'report'})
    if op=='cam_face':return cam(req)
    raise ValueError('Unknown manufacturing workspace operation')
