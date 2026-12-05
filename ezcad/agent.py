"""Headless CAD contract for BEAN and other local clients. JSON in, JSON out."""
import argparse
import hashlib
import itertools
import json
import math
import sys
from pathlib import Path
from .kernel import rebuild, export_model
from .motion import Assembly, collisions, scan
from .mechanisms import fourbar, inverse_kinematics, sequence, swept_envelope
from .gears import dimensions as gear_dimensions, pair as gear_pair

VERSION = 1
FORMATS = {'STEP':'step','STL':'stl','SHEET_SVG':'svg','FLAT_DXF':'dxf'}

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def describe(shape):
    b=shape.BoundingBox()
    return {'valid':bool(shape.isValid()),'volume_mm3':shape.Volume(),'area_mm2':shape.Area(),
            'bounds_mm':[b.xlen,b.ylen,b.zlen],'min_mm':[b.xmin,b.ymin,b.zmin],
            'max_mm':[b.xmax,b.ymax,b.zmax],'center_mm':list(shape.Center().toTuple()),
            'solid_count':len(shape.Solids()),'face_count':len(shape.Faces()),'edge_count':len(shape.Edges())}

def execute(req, output_dir=None):
    if req.get('version')!=VERSION: raise ValueError('Unsupported request version')
    op=req.get('operation','inspect')
    if op in ('spatial_status','spatial_inspect'):
        from .spatial_agent import status,read_capture
        allowed={'version','operation'}|({'parameters'} if op=='spatial_inspect' else set())
        if set(req)-allowed:raise ValueError('Unsupported spatial arguments')
        args=req.get('parameters',{})
        if op=='spatial_inspect' and (not isinstance(args,dict) or set(args)!={'capture_id'}):raise ValueError('Only an owner-staged capture ID is accepted')
        return {'version':VERSION,'operation':op,**(status() if op=='spatial_status' else read_capture(args['capture_id']))}

    if op=='mechdesign':
        # Natural-language mechanical design for BEAN and local clients: a list
        # of transactional commands, executed in order in a fresh session.
        from .mechdesign.commands import Session
        cmds=req.get('commands')
        if not isinstance(cmds,list) or not 1<=len(cmds)<=50 or set(req)-{'version','operation','commands'}:
            raise ValueError('mechdesign requires 1-50 commands')
        s=Session(); receipts=[]
        for c in cmds:
            if not isinstance(c,dict): raise ValueError('Each command must be an object')
            if c.get('operation')=='design.export':
                if output_dir is None: raise ValueError('design.export requires --output-dir')
                c={'operation':'design.export','parameters':{**c.get('parameters',{}),'output_dir':str(Path(output_dir)/'design-package')}}
            receipts.append(s.execute(c))
            if not receipts[-1]['ok']: break
        receipts=json.loads(json.dumps(receipts,default=str))
        return {'version':VERSION,'operation':op,'receipts':receipts,'passed':all(r['ok'] for r in receipts)}
    if op=='fourbar': return {'version':VERSION,'operation':op,**fourbar(**req['parameters'])}
    if op=='gear_dimensions': return {'version':VERSION,'operation':op,**gear_dimensions(req['gear'])}
    if op=='gear_pair': return {'version':VERSION,'operation':op,**gear_pair(req['gear'],req['mate'])}
    if op in ('loop_drive_info','loop_drive'):
        from .loop_drive import info,drive
        fn=info if op=='loop_drive_info' else drive
        return {'version':VERSION,'operation':op,**fn(req['model'],**req.get('parameters',{}))}
    if op in ('loop_save','loop_refresh','loop_remove'):
        from .closed_loop import solve_loop,refresh_loop,remove_loop
        if op=='loop_refresh':return {'version':VERSION,'operation':op,'model':refresh_loop(req['model'])}
        fn=solve_loop if op=='loop_save' else remove_loop
        return {'version':VERSION,'operation':op,**fn(req['model'],**req.get('parameters',{}))}
    if op in ('mate_save','mate_remove','mate_refresh'):
        from .persistent_mates import set_mates,remove_mates,refresh_mates
        if op=='mate_refresh':return {'version':VERSION,'operation':op,'model':refresh_mates(req['model'])}
        fn=set_mates if op=='mate_save' else remove_mates
        return {'version':VERSION,'operation':op,**fn(req['model'],**req['parameters'])}
    if op in ('mate_motion_info','mate_motion_move'):
        from .mate_motion import info,move
        fn=info if op=='mate_motion_info' else move
        return {'version':VERSION,'operation':op,**fn(req['model'],**req['parameters'])}
    if op=='mate_pick_geometry':
        from .assembly_mates import pick_geometry
        return {'version':VERSION,'operation':op,**pick_geometry(req['model'])}
    if op in ('mate_faces','mate_suggest','mate_solve'):
        from .assembly_mates import faces,suggest,solve
        fn={'mate_faces':faces,'mate_suggest':suggest,'mate_solve':solve}[op]
        params=req['parameters']
        if 'check_interference' in params:raise ValueError('Interference check cannot be disabled')
        return {'version':VERSION,'operation':op,**fn(req['model'],**params)}
    if op in ('radial_support_plan','radial_support_place'):
        from .radial_support import plan_radial,place_radial
        fn=plan_radial if op=='radial_support_plan' else place_radial
        return {'version':VERSION,'operation':op,**fn(req['model'],**req['parameters'])}
    if op=='gear_pair_place':
        from .gears import place_pair
        placement=place_pair(req['model'],req['gear'],req['mate'],**req['parameters'])
        shape=rebuild(placement['model'])
        if shape is None or not shape.isValid(): raise ValueError('Placed gear assembly is invalid')
        return {'version':VERSION,'operation':op,**placement,'properties':describe(shape)}
    if op in ('hardware_refresh','hardware_mate_detach'):
        from .hardware import refresh_hardware,detach_hardware
        model=refresh_hardware(req['model']) if op=='hardware_refresh' else detach_hardware(req['model'],**req['parameters'])
        return {'version':VERSION,'operation':op,'model':model}
    if op=='hardware_catalog':
        from .hardware import starter_catalog
        return {'version':VERSION,'operation':op,**starter_catalog()}
    if op in ('hardware_stack_plan','hardware_stack_place'):
        from .hardware import plan_hardware, place_hardware
        fn=plan_hardware if op=='hardware_stack_plan' else place_hardware
        return {'version':VERSION,'operation':op,**fn(req['model'],**req['parameters'])}
    if op in ('bolt_stack_plan','bolt_stack_place','bolt_pattern_place'):
        from .fasteners import plan_stack, place_bolt, place_bolt_pattern
        fn={'bolt_stack_plan':plan_stack,'bolt_stack_place':place_bolt,'bolt_pattern_place':place_bolt_pattern}[op]
        return {'version':VERSION,'operation':op,**fn(req['model'],**req['parameters'])}
    model=req['model']; shape=rebuild(model)
    if shape is None: raise ValueError('Model has no solid')
    props=describe(shape)
    result={'version':VERSION,'operation':op,'document_sha256':hashlib.sha256(canonical(model)).hexdigest(),'properties':props}
    if op=='sheet_inspect':
        from .sheetmetal import active, info
        if not active(model):raise ValueError('Native sheet metal Face required')
        sheet=info(model)
        result['sheet']={**sheet,'length_unit':'mm','area_unit':'mm2','bend_angle_unit':'radian'}
        checks=[]
        for key,spec in req.get('expect',{}).items():
            if key not in ('developed_length','bounds','area','thickness','width'):
                raise ValueError('Unknown sheet measurement '+key)
            actual=sheet[key];expected=spec['value'];tol=float(spec.get('tolerance',1e-6))
            if not math.isfinite(tol) or tol<0:raise ValueError('Invalid tolerance')
            a=actual if isinstance(actual,list) else [actual];e=expected if isinstance(expected,list) else [expected]
            if len(a)!=len(e) or any(not math.isfinite(float(v)) for v in e):raise ValueError('Invalid expected value')
            checks.append({'property':key,'actual':actual,'expected':expected,'tolerance':tol,'passed':all(abs(float(x)-float(y))<=tol for x,y in zip(a,e))})
        result.update(checks=checks,passed=all(c['passed'] for c in checks))
        return result
    if op=='inspect': return result
    if op=='verify':
        checks=[]
        for key,spec in req.get('expect',{}).items():
            if key not in ('volume_mm3','area_mm2','solid_count','bounds_mm'): raise ValueError('Unknown measurement '+key)
            actual=props[key]; expected=spec['value']; tol=float(spec.get('tolerance',1e-6))
            if not math.isfinite(tol) or tol<0: raise ValueError('Invalid tolerance')
            a=actual if isinstance(actual,list) else [actual]; e=expected if isinstance(expected,list) else [expected]
            if len(a)!=len(e) or any(not math.isfinite(float(v)) for v in e): raise ValueError('Invalid expected value')
            passed=all(abs(float(x)-float(y))<=tol for x,y in zip(a,e))
            checks.append({'property':key,'actual':actual,'expected':expected,'tolerance':tol,'passed':passed})
        if not checks: raise ValueError('No verification checks requested')
        result.update(checks=checks,passed=all(c['passed'] for c in checks));return result
    if op=='interference':
        parts=[f for f in model['features'] if f['type']=='component' and not f.get('suppressed')]
        if len(parts)<2 or len(parts)>30: raise ValueError('Interference requires 2–30 components')
        tol=float(req.get('volume_tolerance_mm3',1e-6))
        if not math.isfinite(tol) or tol<0: raise ValueError('Invalid volume tolerance')
        pairs=collisions(Assembly(model,rebuild).pose(),tol)
        result.update(interferences=pairs,checked_pairs=len(parts)*(len(parts)-1)//2,passed=not pairs);return result
    if op=='motion_scan':
        result.update(scan(Assembly(model,rebuild),req['driver'],req['start'],req['end'],req['samples'],req.get('volume_tolerance_mm3',1e-6)))
        return result
    if op=='closed_loop_scan':
        from .loop_closure import scan as loop_scan
        result.update(loop_scan(Assembly(model,rebuild),**req['parameters']));return result
    if op=='timed_trajectory':
        from .timed_trajectory import timed
        result.update(timed(Assembly(model,rebuild),**req['parameters']));return result
    if op=='trajectory_plan':
        from .trajectory_plan import plan
        result.update(plan(Assembly(model,rebuild),**req['parameters']));return result
    if op=='cartesian_path':
        from .cartesian_motion import follow
        result.update(follow(Assembly(model,rebuild),**req['parameters']));return result
    if op in ('inverse_kinematics','motion_sequence','swept_envelope'):
        a=Assembly(model,rebuild); args=req['parameters']
        fn={'inverse_kinematics':inverse_kinematics,'motion_sequence':sequence,'swept_envelope':swept_envelope}[op]
        result.update(fn(a,**args));return result
    if op=='export':
        fmt=req['format']
        if fmt not in FORMATS or output_dir is None: raise ValueError('Export requires an allowed format and explicit output directory')
        root=Path(output_dir);root.mkdir(parents=True,exist_ok=True)
        path=root/('model-'+result['document_sha256']+'.'+FORMATS[fmt]);export_model(model,path,fmt)
        result['artifact']={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size};return result
    raise ValueError('Unknown operation')

def main():
    p=argparse.ArgumentParser();p.add_argument('--output-dir');a=p.parse_args()
    try:
        raw=sys.stdin.buffer.read(4_000_001)
        if len(raw)>4_000_000: raise ValueError('Request exceeds 4 MB')
        result=execute(json.loads(raw),a.output_dir)
        print(json.dumps({'ok':True,**result},allow_nan=False));return 0 if result.get('passed',True) else 2
    except Exception as exc:
        print(json.dumps({'ok':False,'error':str(exc)}));return 1

if __name__=='__main__':sys.exit(main())
