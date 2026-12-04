"""Reviewed component-local face references and rigid assembly mate placement."""
import math
import warnings
from copy import deepcopy
import numpy as np
from scipy.spatial.transform import Rotation
from OCP.BRepAdaptor import BRepAdaptor_Surface
from .modeling import val
from .motion import Assembly
from .parameters import resolve
from .topology import prism_context,persistent_reference,resolve_persistent
from .mate_solver import fit_pose,transform

def _xyz(p):
    return np.array([p.X(),p.Y(),p.Z()],dtype=float)

def _geometry(face):
    surface=BRepAdaptor_Surface(face.wrapped)
    if face.geomType()=='PLANE':
        return {'kind':'plane','point':np.array(face.Center().toTuple()),
                'axis':np.array(face.normalAt().toTuple())}
    if face.geomType()=='CYLINDER':
        c=surface.Cylinder()
        return {'kind':'cylinder','point':_xyz(c.Location()),
                'axis':_xyz(c.Axis().Direction()),'radius':float(c.Radius())}
    raise ValueError('Select a planar or cylindrical face')

def _context(model):
    from .kernel import rebuild
    if len(model.get('features',[]))>30:raise ValueError('Mate solver supports up to 30 components')
    if model.get('hardware_mates'):
        from .hardware import refresh_hardware
        model=refresh_hardware(model)
    resolved,_=resolve(model)
    assembly=Assembly(resolved,rebuild)
    return model,resolved,assembly

def _part(a,resolved,ident):
    if ident not in a.parts:raise ValueError('Select an active component')
    f=next(f for f in resolved['features'] if f['id']==ident)
    doc,_=resolve(f['document']);shape=a.parts[ident][0]
    return shape,prism_context(doc['features'],shape)

def _face(a,resolved,ident,ref):
    shape,ctx=_part(a,resolved,ident)
    return _geometry(resolve_persistent(shape.Faces(),ref,ctx))

def _world(a,ident):
    frames,_=a.frames()
    R=Rotation.identity();t=np.zeros(3)
    for kind,p,q,c in frames[ident]:
        if kind=='rotate':
            axis=np.array(q)-np.array(p)
            rr=Rotation.from_rotvec(axis/np.linalg.norm(axis)*math.radians(c))
            t=rr.apply(t-np.array(p))+p;R=rr*R
        else:t=t+p
    return R,t

def faces(model,component_id):
    _,resolved,a=_context(model)
    shape,ctx=_part(a,resolved,component_id)
    rows=[]
    for face in shape.Faces():
        if face.geomType() not in ('PLANE','CYLINDER'):continue
        g=_geometry(face)
        rows.append({'reference':persistent_reference(face,ctx),
                     'geometry':{k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in g.items()}})
    return {'component_id':component_id,'faces':rows}

def _types(a,b):
    kinds=['parallel','perpendicular','angle']
    if a['kind']==b['kind']=='plane':kinds+=['coincident','flush','offset']
    if a['kind']==b['kind']=='cylinder':kinds+=['concentric','coaxial','tangent']
    if a['kind']!=b['kind']:kinds+=['tangent']
    return kinds

def suggest(model,moving_id,moving_ref,fixed_id,fixed_ref):
    _,resolved,a=_context(model)
    if moving_id==fixed_id:raise ValueError('Select faces on distinct components')
    g,h=_face(a,resolved,moving_id,moving_ref),_face(a,resolved,fixed_id,fixed_ref)
    return {'suggestions':_types(g,h),'moving_kind':g['kind'],'fixed_kind':h['kind'],
            'automatic_selection':False}

def solve(model,moving_id,mates,tolerance_mm=1e-5,accept_underconstrained=False,*,check_interference=True):
    if model.get('closed_loop') is not None:raise ValueError('Use loop_save to edit a simultaneous mate graph')
    if model.get('assembly_mates'):
        raise ValueError('Use mate_save to edit a document with saved mates')
    if not isinstance(mates,list) or not 1<=len(mates)<=12:
        raise ValueError('Select 1–12 mates')
    if type(accept_underconstrained) is not bool:raise ValueError('Invalid acceptance selection')
    tolerance=val(tolerance_mm)
    if not 1e-7<=tolerance<=.01:raise ValueError('Invalid mate tolerance')
    original,resolved,a=_context(model)
    by_id={f['id']:f for f in resolved['features']}
    f=by_id.get(moving_id)
    if moving_id not in a.parts or f.get('parent') or (f.get('joint') or {}).get('kind','fixed')!='fixed':
        raise ValueError('Moving component must be a free root occurrence')
    if any(x.get('parent')==moving_id for x in by_id.values()):
        raise ValueError('Moving component cannot have child joints in this solver')
    if any(moving_id in r.get('ids',{}).values() or any(s[0]==moving_id for s in r.get('sources',[]))
           for r in original.get('hardware_mates',[])):
        raise ValueError('Detach dependent hardware before moving this occurrence')
    if any(row.get('feature')==moving_id for row in original.get('parameters',{}).values()):
        raise ValueError('Remove driven placement equations before solving mates')
    pairs=[]
    for s in mates:
        if not isinstance(s,dict) or set(s)-{'kind','moving_ref','fixed_id','fixed_ref','opposed','offset_mm','angle_deg','side'}:
            raise ValueError('Invalid mate definition')
        fixed=s['fixed_id']
        if fixed==moving_id:raise ValueError('A component cannot mate to itself')
        if fixed not in a.parts:raise ValueError('Unknown fixed component')
        ancestor=fixed
        while ancestor is not None:
            item=a.parts[ancestor]
            if item[2]!='fixed':raise ValueError('Target must be fixed through its parent chain')
            ancestor=item[1]
        g,h=_face(a,resolved,moving_id,s['moving_ref']),_face(a,resolved,fixed,s['fixed_ref'])
        if s.get('kind') not in _types(g,h):raise ValueError('Incompatible mate and face types')
        kind=s['kind']
        if 'opposed' in s and type(s['opposed']) is not bool:raise ValueError('Invalid mate orientation')
        if 'offset_mm' in s and kind!='offset':raise ValueError('Offset only applies to offset mates')
        if kind=='offset':val(s['offset_mm'])
        if kind=='angle' and not 0<=val(s['angle_deg'])<=180:raise ValueError('Angle must be 0–180 degrees')
        if 'side' in s and (kind!='tangent' or g['kind']==h['kind'] or s['side'] not in (-1,1)):raise ValueError('Tangent side only applies to a plane and cylinder')
        pairs.append((g,transform(h,*_world(a,fixed)),s))
    R0,t0=_world(a,moving_id)
    bb=a.parts[moving_id][0].BoundingBox()
    scale=max(1.,bb.xlen,bb.ylen,bb.zlen)
    R,t,receipt=fit_pose(pairs,R0,t0,scale,tolerance)
    receipt.update(moving_id=moving_id,placement_only=True,persistent_mate=False,
                   geometry_basis='analytic_support_surfaces_not_trimmed_contact',
                   fully_constrained=receipt['remaining_dof']==0,model=None,
                   conflicting_or_unsolved=not receipt['passed'])
    if not receipt['passed']:return receipt
    if receipt['remaining_dof'] and not accept_underconstrained:
        receipt['requires_underconstrained_acceptance']=True;return receipt
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        rx,ry,rz=R.as_euler('xyz',degrees=True)
    candidate=deepcopy(original)
    target=next(x for x in candidate['features'] if x['id']==moving_id)
    target.update(dict(zip(('rx','ry','rz','tx','ty','tz'),map(val,[rx,ry,rz,*t]))))
    if not check_interference:
        receipt.update(model=candidate,collision_verified=False)
        return receipt
    from .kernel import rebuild
    evaluated,_=resolve(candidate)
    posed=Assembly(evaluated,rebuild).pose()
    overlap=[]
    for ident,shape in posed.items():
        if ident==moving_id:continue
        volume=posed[moving_id].intersect(shape).Volume()
        if volume>1e-6:overlap.append({'component_id':ident,'volume_mm3':volume})
    receipt.update(interferences=overlap,collision_verified=not overlap,
                   model=candidate if not overlap else None)
    return receipt


def pick_geometry(model):
    """Occurrence-aware world tessellation, with part-local face references.

    Unsupported surfaces participate in depth picking as occluders but cannot
    be selected as mate references. Never use compound face enumeration IDs.
    """
    from .persistent_mates import refresh_mates
    if model.get('closed_loop') is not None:
        from .closed_loop import refresh_loop
        model=refresh_loop(model)
    if model.get('assembly_mates'):
        model=refresh_mates(model)
    _,resolved,a=_context(model)
    rows=[];total=0
    for ident in a.parts:
        shape,ctx=_part(a,resolved,ident)
        R,t=_world(a,ident)
        for face in shape.Faces():
            vertices,triangles=face.tessellate(.12,.15)
            total+=len(triangles)
            if total>200000 or len(rows)>=5000:
                raise ValueError('Assembly face-picking geometry exceeds budget; use face lists')
            eligible=face.geomType() in ('PLANE','CYLINDER')
            rows.append({'component_id':ident,
                         'ref':persistent_reference(face,ctx) if eligible else None,
                         'vertices':(R.apply([v.toTuple() for v in vertices])+t).tolist() if vertices else [],
                         'triangles':[list(x) for x in triangles]})
    return {'face_meshes':rows,'triangle_count':total}
