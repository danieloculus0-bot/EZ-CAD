"""Transactional motion of a saved, underconstrained assembly occurrence."""
from copy import deepcopy
import math
import warnings
import numpy as np
from .modeling import val
from .assembly_mates import _context,_face,_world
from .mate_solver import transform
from .mate_motion_math import advance,infer
from .persistent_mates import refresh_mates

def _analyze(model,moving_id):
    diagnostics=[]
    base=refresh_mates(model,diagnostics=diagnostics)
    rows=[r for r in base.get('assembly_mates',[]) if r['moving_id']==moving_id]
    if len(rows)!=1:raise ValueError('Select a component with saved assembly mates')
    row=rows[0]
    d=next(x for x in diagnostics if x['moving_id']==moving_id)
    _,resolved,a=_context(base)
    R,t=_world(a,moving_id)
    pairs=[]
    for s in row['mates']:
        fixed=s['fixed_id']
        pairs.append((_face(a,resolved,moving_id,s['moving_ref']),
                      transform(_face(a,resolved,fixed,s['fixed_ref']),*_world(a,fixed)),s))
    bb=a.parts[moving_id][0].BoundingBox()
    L=max(1.,bb.xlen,bb.ylen,bb.zlen)
    suggestion=infer(pairs,R,t,L,d['local_nullspace_scaled'],row['tolerance_mm'])
    suggestion.update(moving_id=moving_id,reference_ids=sorted({s['fixed_id'] for s in row['mates']}),
                      pose_origin_mm=t.tolist(),travel_limits_known=False)
    return base,R,t,suggestion

def info(model,moving_id):
    return _analyze(model,moving_id)[3]

def move(model,moving_id,mode,amount):
    base,R,t,s=_analyze(model,moving_id)
    if mode not in s['modes']:raise ValueError('Requested motion is not supported by the saved mates')
    amount=val(amount)
    if abs(amount)>(360 if mode=='rotate' else 1000):raise ValueError('Constrained motion step exceeds limit')
    rr,tt=advance(R,t,mode,s['axis'],s['pivot_mm'],amount)
    candidate=deepcopy(base)
    f=next(x for x in candidate['features'] if x['id']==moving_id)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        angles=rr.as_euler('xyz',degrees=True)
    f.update(dict(zip(('rx','ry','rz','tx','ty','tz'),map(val,[*angles,*tt]))))
    # Re-solve dependent components and check all affected final intersections.
    result=refresh_mates(candidate)
    _,_,a=_context(result)
    actual_R,actual_t=_world(a,moving_id)
    if (np.linalg.norm(actual_t-tt)>1e-5 or (actual_R*rr.inv()).magnitude()>1e-6):
        raise ValueError('Requested position could not be retained by the saved mates')
    return {**s,'model':result,'mode':mode,'amount':amount,
            'amount_unit':'deg' if mode=='rotate' else 'mm',
            'endpoint_collision_verified':True,'continuous_path_verified':False,'atomic':True}
