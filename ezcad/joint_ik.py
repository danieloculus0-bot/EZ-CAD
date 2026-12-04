"""Bounded position and orientation IK for independent joint coordinates."""
import math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from .modeling import pos
from .cylindrical_joint import KEYS


def frame_rotation(steps):
    r=Rotation.identity()
    for op,p,d,q in steps:
        if op=='rotate' and q:
            axis=np.asarray(d)-np.asarray(p)
            r=Rotation.from_rotvec(axis/np.linalg.norm(axis)*math.radians(q))*r
    return r


def solve(a,tip,point,target,joints,tolerance,point_world,orientation_deg=None,
          orientation_tolerance_deg=.1,orientation_weight_mm=10.,seed=None,target_rotation=None):
    from .motion import vector
    if getattr(a,'closure',None) is not None:raise ValueError('IK on closed-loop mechanisms is not supported yet')
    if tip not in a.parts or not isinstance(joints,list) or not 1<=len(joints)<=12 or any(not isinstance(j,str) for j in joints) or len(set(joints))!=len(joints):
        raise ValueError('Invalid IK tip or joints')
    p,t=vector(point),np.array(vector(target));tol=pos(tolerance)
    if orientation_deg is not None:
        if target_rotation is not None:raise ValueError('Specify one target orientation')
        target_rotation=Rotation.from_euler('xyz',vector(orientation_deg),degrees=True)
    angular_tol=math.radians(pos(orientation_tolerance_deg));weight=pos(orientation_weight_mm)
    if angular_tol>math.pi or weight>10000:raise ValueError('Invalid orientation tolerance or weight')
    if seed is not None:
        if not isinstance(seed,dict) or set(seed)!=set(joints):raise ValueError('IK seed must specify selected joints')
        a.frames(seed)
    # Propagate scalar affine limits backwards; cylinder coordinates cannot be
    # scalar coupling endpoints. Keep this independent of motion's tuple layout.
    limits={j:(part[6],part[7]) for j,part in a.parts.items() if part[2] in ('slider','revolute')}
    for driven in reversed(list(a.parts)):
        if driven not in a.couplings:continue
        source,factor,offset=a.couplings[driven];low,high=limits[driven]
        if factor==0:
            if not low<=offset<=high:raise ValueError('Infeasible constant coupling')
            continue
        x,y=sorted(((low-offset)/factor,(high-offset)/factor));lo,hi=limits[source]
        limits[source]=(max(lo,x),min(hi,y))
        if limits[source][0]>limits[source][1]:raise ValueError('Infeasible coupled travel limits')
    template={};spec=[];lo=[];hi=[];q=[]
    for j in joints:
        if j not in a.parts or j in a.couplings or a.parts[j][2] not in ('slider','revolute','cylindrical'):
            raise ValueError('IK requires independent movable joints')
        part=a.parts[j];kind=part[2]
        low,high=limits[j] if kind!='cylindrical' else (part[6],part[7]);value=part[5] if seed is None else seed[j]
        template[j]={} if kind=='cylindrical' else None
        for k in KEYS if kind=='cylindrical' else (None,):
            l,h,v=(low[k],high[k],value[k]) if k else (low,high,value)
            v=float(np.clip(v,l,h))
            if k:template[j][k]=v
            else:template[j]=v
            if h-l>1e-12:
                spec.append((j,k));lo.append(l);hi.append(h);q.append(v)
    if not spec:raise ValueError('IK joints have no independent travel')
    def unpack(x):
        values={j:dict(v) if isinstance(v,dict) else v for j,v in template.items()}
        for (j,k),v in zip(spec,x):
            if k:values[j][k]=float(v)
            else:values[j]=float(v)
        return values
    def res(x):
        frames,_=a.frames(unpack(x));steps=frames[tip]
        delta=point_world(p,steps)-t
        if target_rotation is None:return delta
        angular=(target_rotation*frame_rotation(steps).inv()).as_rotvec()
        return np.r_[delta,weight*angular]
    def accepted(x):
        e=res(x)
        return np.linalg.norm(e[:3])<=tol and (target_rotation is None or np.linalg.norm(e[3:])/weight<=angular_tol)
    # Scale each coordinate by its available travel, with a bounded scale to
    # avoid overwhelming the Jacobian when a slider has a huge default limit.
    scale=np.clip(np.asarray(hi)-np.asarray(lo),1e-3,360.)
    initial=np.asarray(q);err0=float(np.linalg.norm(res(initial)))
    if accepted(initial):
        x,converged=initial,True
    else:
        # A seed exactly on a bound can collapse the first trust region.
        margin=np.minimum((np.asarray(hi)-np.asarray(lo))*.01,1.)
        interior=np.clip(initial,np.asarray(lo)+margin,np.asarray(hi)-margin)
        fit=least_squares(res,interior,bounds=(lo,hi),x_scale=scale,max_nfev=500,ftol=1e-10,xtol=1e-10,gtol=1e-10)
        x,converged=(fit.x,bool(fit.success)) if np.linalg.norm(res(fit.x))<=err0 else (initial,False)
    # Bounded least squares can stop just inside an active limit. Check the
    # exact boundary explicitly, retaining a snap only if it improves error.
    x=np.array(x,copy=True);snapped=x.copy()
    for i,(l,h) in enumerate(zip(lo,hi)):
        margin=max(1e-6,(h-l)*1e-6)
        bound=l if x[i]-l<h-x[i] else h
        if abs(x[i]-bound)<=margin:snapped[i]=bound
    err=float(np.linalg.norm(res(x)));candidate_error=float(np.linalg.norm(res(snapped)))
    if candidate_error<err:x,err=snapped,candidate_error
    residual=res(x);position_error=float(np.linalg.norm(residual[:3]))
    result={'passed':bool(accepted(x)),'joint_values':unpack(x),'position_mm':(t+residual[:3]).tolist(),
            'error_mm':position_error,'local_solution_only':True,'coordinate_count':len(spec),'optimizer_converged':converged}
    if target_rotation is not None:
        frames,_=a.frames(result['joint_values'])
        result.update(orientation_xyzw=frame_rotation(frames[tip]).as_quat().tolist(),
                      orientation_error_deg=math.degrees(float(np.linalg.norm(residual[3:])/weight)))
    return result
