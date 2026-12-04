"""Convert verified grounded-pair mobility into native scalar joints."""
import copy
import math
import warnings
import numpy as np
from scipy.spatial.transform import Rotation


def candidate(receipt):
    if not receipt or len(receipt['grounded'])!=1 or len(receipt['solved_components'])!=1:return None
    m=next(m for m in receipt['component_mobility'] if m['component']==receipt['solved_components'][0])
    t,r=m['translation_directions'],m['rotation_axes']
    if m['local_dof']==1 and len(t)==1 and not r:kind,axis='slider',t[0]
    elif m['local_dof']==1 and not t and len(r)==1:kind,axis='revolute',r[0]
    elif m['local_dof']==2 and len(t)==len(r)==1 and abs(np.dot(t[0],r[0]))>1-1e-8:kind,axis='cylindrical',t[0]
    else:return None
    axis=np.asarray(axis,dtype=float);axis/=np.linalg.norm(axis)
    if axis[np.argmax(abs(axis))]<0:axis=-axis
    return {'kind':kind,'component':m['component'],'parent':receipt['grounded'][0],
            'axis_world':axis.tolist(),'convertible':kind!='cylindrical'}


def convert(model, request):
    from .mechanical_relationships import apply
    from .kernel import rebuild,preview
    from .motion import Assembly,collisions
    if not isinstance(model,dict) or model.get('parameters'):
        raise ValueError('Joint conversion requires direct assembly placements')
    rel=model.get('mechanical_relationships')
    if not isinstance(rel,dict) or rel.get('axes') or rel.get('dimensions') or rel.get('placements') or not rel.get('simultaneous'):
        raise ValueError('Joint conversion must not discard independent relationships')
    if not isinstance(request,dict) or set(request)!={'kind','min','max','samples'}:
        raise ValueError('Supply joint kind, explicit limits and sample count')
    kind,lo,hi,n=(request[k] for k in ('kind','min','max','samples'))
    if kind not in ('slider','revolute') or any(type(v) not in (float,int) or not math.isfinite(v) for v in (lo,hi)) or not lo<=0<=hi or hi-lo<=1e-6 or max(abs(lo),abs(hi))>(360 if kind=='revolute' else 10000) or type(n) is not int or not 3<=n<=21:
        raise ValueError('Invalid joint limits or sample count')
    solved,receipts=apply(model)
    c=candidate(next((r for r in receipts if r['kind']=='simultaneous_placement'),None))
    if not c or c['kind']!=kind:raise ValueError('Requested joint does not match local mobility')
    if len(model.get('features',[]))!=2 or any(f.get('suppressed') for f in model['features']):
        raise ValueError('Convert only an active grounded component pair')
    parent,child=c['parent'],c['component'];by_id={f['id']:f for f in solved['features']}
    def pose(f):
        return np.array([f.get(k,0) for k in ('tx','ty','tz')],float),Rotation.from_euler('xyz',[f.get(k,0) for k in ('rx','ry','rz')],degrees=True)
    def write(f,t,r):
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Gimbal lock detected.*',category=UserWarning)
            e=r.as_euler('xyz',degrees=True)
        for k,v in zip(('tx','ty','tz','rx','ry','rz'),[*t,*e]):f[k]=float(v)
    pt,pr=pose(by_id[parent]);ct,cr=pose(by_id[child]);axis=np.array(c['axis_world'])
    local_t=pr.inv().apply(ct-pt);local_r=pr.inv()*cr;local_axis=pr.inv().apply(axis)
    result=copy.deepcopy(model);result.pop('mechanical_relationships')
    by_id={f['id']:f for f in result['features']};a,b=by_id[parent],by_id[child]
    write(a,pt,pr);write(b,local_t,local_r)
    b['parent']=parent;b['joint']={'kind':kind,'axis':local_axis.tolist(),'pivot':local_t.tolist(),'value':0.,'min':lo,'max':hi}
    result['features']=[a,b]
    assembly=Assembly(result,rebuild)
    seed=copy.deepcopy(model);sb=next(f for f in seed['features'] if f['id']==child)
    frames=[];max_position=0.;max_angle=0.
    def frame_pose(steps):
        t=np.zeros(3);r=Rotation.identity()
        for op,p,d,q in steps:
            if op=='translate':t+=np.asarray(p)
            elif q:
                p=np.array(p);v=np.asarray(d)-p;delta=Rotation.from_rotvec(v/np.linalg.norm(v)*math.radians(q));t=p+delta.apply(t-p);r=delta*r
        return t,r
    values=sorted(set([float(q) for q in np.linspace(lo,hi,n)]+[0.]))
    for q in values:
        t=ct+axis*q if kind=='slider' else ct
        r=Rotation.from_rotvec(axis*math.radians(q))*cr if kind=='revolute' else cr
        write(sb,t,r);verified,_=apply(seed);actual=next(f for f in verified['features'] if f['id']==child);vt,vr=pose(actual)
        native,_=assembly.frames({child:q});nt,nr=frame_pose(native[child])
        position=float(max(np.linalg.norm(vt-t),np.linalg.norm(nt-t)));angle=float(max((vr*r.inv()).magnitude(),(nr*r.inv()).magnitude()))
        max_position=max(max_position,position);max_angle=max(max_angle,angle)
        # The free-coordinate optimizer may drift slightly along its null space.
        if position>1e-6 or angle>1e-6:
            raise ValueError('Native joint differs from constrained motion at a sampled pose')
        frames.append({'value':q,'interferences':collisions(assembly.pose({child:q}))})
    return {'model':result,'mesh':preview(result),'conversion':{**c,'axis_parent':local_axis.tolist(),'limits':[lo,hi],
            'frames':frames,'sampled_only':True,'interfering_samples':sum(bool(f['interferences']) for f in frames),
            'replaces_constraints':True,'max_position_difference_mm':max_position,'max_orientation_difference_rad':max_angle}}
