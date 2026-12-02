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


def document_digest(model):
    return hashlib.sha256(canonical(model)).hexdigest()

def edit_document(req):
    """Pure, bounded, atomic candidate editing; caller owns persistence."""
    import copy
    from .parameters import resolve_document
    source=req['model']
    before=document_digest(source)
    if req.get('expected_sha256')!=before:
        raise ValueError('Document revision mismatch')
    changes=req.get('changes')
    if not isinstance(changes,list) or not 1<=len(changes)<=32:
        raise ValueError('Provide 1-32 typed changes')
    doc=copy.deepcopy(source)
    for change in changes:
        op=change.get('command')
        if op=='set_parameter' and set(change)=={'command','name','equation'}:
            p=doc.get('parameters',{}).get(change['name'])
            if p is None:raise ValueError('Unknown parameter')
            p['equation']=change['equation']
        elif op=='suppress_feature' and set(change)=={'command','id','suppressed'}:
            feature=next((x for x in doc['features'] if x['id']==change['id']),None)
            if feature is None or type(change['suppressed']) is not bool:raise ValueError('Invalid feature suppression')
            feature['suppressed']=change['suppressed']
        elif op=='append_feature' and set(change)=={'command','feature'}:
            feature=change['feature']
            if not isinstance(feature,dict) or not isinstance(feature.get('id'),str) or not feature['id']:raise ValueError('Feature ID required')
            if any(x['id']==feature['id'] for x in doc['features']):raise ValueError('Duplicate feature ID')
            if feature.get('type') not in ('sketch','extrude','revolve','sweep','fillet','chamfer','shell','hole','linear_pattern','circular_pattern','mirror','component','component_pattern','path','loft','mold'):
                raise ValueError('Unsupported terminal feature type')
            doc['features'].append(copy.deepcopy(feature))
        else:raise ValueError('Unsupported typed edit command')
    resolved,values=resolve_document(doc)
    from .kernel import preview
    data=preview(resolved)
    if not data.get('properties'):raise ValueError('Candidate contains no solid')
    return {'version':VERSION,'operation':'edit_model','input_sha256':before,
            'document_sha256':document_digest(resolved),'model':resolved,
            'parameters':values,'properties':data['properties'],'committed':False}

def execute(req, output_dir=None):
    if req.get('version')!=VERSION: raise ValueError('Unsupported request version')
    op=req.get('operation','inspect')
    if op=='capabilities':
        return {'version':VERSION,'operation':op,'input':'JSON stdin','output':'JSON stdout',
                'geometry_units':'mm','angle_units':'deg','operations':['capabilities','inspect','verify','parameters','edit_model','interference','motion_scan','motion_sequence','inverse_kinematics','swept_envelope','fourbar','gear_dimensions','gear_pair','sheet_inspect','spatial_status','spatial_inspect','export'],
                'edit_commands':['set_parameter','suppress_feature','append_feature'],'edits_are_candidates':True}
    if op=='edit_model':return edit_document(req)
    if op=='parameters':
        from .parameters import resolve_document
        doc,values=resolve_document(req['model'])
        return {'version':VERSION,'operation':op,'document_sha256':document_digest(req['model']),
                'parameters':doc.get('parameters',{}),'values':values}

    if op in ('spatial_status','spatial_inspect'):
        from .spatial_agent import status,read_capture
        allowed={'version','operation'}|({'parameters'} if op=='spatial_inspect' else set())
        if set(req)-allowed:raise ValueError('Unsupported spatial arguments')
        args=req.get('parameters',{})
        if op=='spatial_inspect' and (not isinstance(args,dict) or set(args)!={'capture_id'}):raise ValueError('Only an owner-staged capture ID is accepted')
        return {'version':VERSION,'operation':op,**(status() if op=='spatial_status' else read_capture(args['capture_id']))}

    if op=='fourbar': return {'version':VERSION,'operation':op,**fourbar(**req['parameters'])}
    if op=='gear_dimensions': return {'version':VERSION,'operation':op,**gear_dimensions(req['gear'])}
    if op=='gear_pair': return {'version':VERSION,'operation':op,**gear_pair(req['gear'],req['mate'])}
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
