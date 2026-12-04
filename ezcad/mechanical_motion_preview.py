"""Finite sampled motion along a verified single mobility direction."""
import copy
import math
import numpy as np
from scipy.spatial.transform import Rotation
import warnings


def motion_preview(model, request):
    from .mechanical_relationships import apply
    from .mechanical_assembly_preview import inspect
    from .kernel import rebuild
    from .motion import Assembly, collisions
    if not isinstance(model,dict) or model.get('parameters'):
        raise ValueError('Motion preview requires direct assembly placement dimensions')
    if not isinstance(request,dict) or set(request)!={'component','kind','amount','samples'}:
        raise ValueError('Invalid assembly motion request')
    component,kind,amount,samples=(request[k] for k in ('component','kind','amount','samples'))
    if kind not in ('translation','rotation') or type(amount) not in (float,int) or not math.isfinite(amount) or abs(amount)>(360 if kind=='rotation' else 10000) or type(samples) is not int or not 2<=samples<=21:
        raise ValueError('Invalid motion amount or sample count')
    base,receipts=apply(model)
    receipt=next((r for r in receipts if r['kind']=='simultaneous_placement'),None)
    if not receipt or len(receipt['grounded'])!=1 or receipt['solved_components']!=[component]:
        raise ValueError('Motion preview requires one grounded and one constrained movable component')
    fs=[f for f in base['features'] if not f.get('suppressed')]
    if len(fs)>12:raise ValueError('Motion preview supports up to twelve components')
    mobility=next(m for m in receipt['component_mobility'] if m['component']==component)
    directions=mobility['translation_directions' if kind=='translation' else 'rotation_axes']
    if len(directions)!=1:raise ValueError('Select a unique local motion direction')
    direction=np.array(directions[0]); direction/=np.linalg.norm(direction)
    if direction[np.argmax(abs(direction))]<0:direction=-direction
    def pose(f):
        return np.array([f.get(k,0) for k in ('tx','ty','tz')],float),Rotation.from_euler('xyz',[f.get(k,0) for k in ('rx','ry','rz')],degrees=True)
    moving=next(f for f in fs if f['id']==component); start_t,start_r=pose(moving)
    # Retain original child documents, including shared dimension expressions.
    seed=copy.deepcopy(model)
    target=next(f for f in seed['features'] if f['id']==component)
    frames=[];final=None
    for i in range(samples):
        q=amount*i/(samples-1)
        t=start_t+q*direction if kind=='translation' else start_t.copy()
        r=Rotation.from_rotvec(direction*math.radians(q))*start_r if kind=='rotation' else start_r
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Gimbal lock detected.*',category=UserWarning)
            e=r.as_euler('xyz',degrees=True)
        for key,v in zip(('tx','ty','tz','rx','ry','rz'),[*t,*e]):target[key]=float(v)
        solved,_=apply(seed)
        actual=next(f for f in solved['features'] if f['id']==component);at,ar=pose(actual)
        if np.linalg.norm(at-t)>1e-6 or (ar*r.inv()).magnitude()>1e-8:
            raise ValueError('Requested finite motion violates assembly constraints')
        solved.pop('mechanical_relationships',None)
        shapes=Assembly(solved,rebuild).pose()
        frames.append({'amount':q,'interferences':collisions(shapes)})
        final=copy.deepcopy(seed)
    preview=inspect(final)
    return {**preview,'model':final,'motion':{'component':component,'kind':kind,'direction':direction.tolist(),'amount':amount,'frames':frames,'sampled_only':True,'interfering_samples':sum(bool(f['interferences']) for f in frames)}}
