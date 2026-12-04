"""Deterministic mechanism calculations, mm and degrees. No force/dynamics solver."""
import math
import numpy as np
from scipy.optimize import least_squares
from .modeling import val, pos

def coupling_factor(c,source_kind,target_kind):
    kind=c['kind']; sign=val(c.get('sign',1))
    if sign not in (-1,1): raise ValueError('Coupling sign must be ±1')
    if source_kind!='revolute': raise ValueError('Coupling source must be revolute')
    if kind=='gear' and target_kind=='revolute': return -sign*pos(c['driver_teeth'])/pos(c['driven_teeth'])
    if kind=='rack' and target_kind=='slider': return sign*math.pi*pos(c['pitch_radius'])/180
    if kind=='screw' and target_kind=='slider': return sign*pos(c['lead'])/360
    if kind=='ratio' and target_kind=='revolute': return sign*val(c['ratio'])
    raise ValueError('Incompatible coupling and joint types')

def fourbar(ground,crank,coupler,rocker,angle,branch=1):
    g,a,b,c=map(pos,(ground,crank,coupler,rocker)); t=math.radians(val(angle))
    if branch not in (-1,1): raise ValueError('Branch must be ±1')
    A=np.array([a*math.cos(t),a*math.sin(t)]); D=np.array([g,0.]); v=D-A; d=float(np.linalg.norm(v))
    if d<1e-9 or d>b+c+1e-9 or d<abs(b-c)-1e-9: return {'passed':False,'reason':'No unique closure at this input angle'}
    u=v/d; x=(b*b-c*c+d*d)/(2*d); h=math.sqrt(max(0,b*b-x*x)); B=A+x*u+branch*h*np.array([-u[1],u[0]])
    return {'passed':True,'joints_mm':[[0.,0.],A.tolist(),B.tolist(),D.tolist()], 'coupler_deg':math.degrees(math.atan2(*(B-A)[::-1])), 'rocker_deg':math.degrees(math.atan2(*(B-D)[::-1])), 'singular':h<1e-8,'branch':branch}

def point_world(point,steps):
    p=np.asarray(point,dtype=float)
    for kind,a,b,c in steps:
        if kind=='translate': p=p+np.array(a)
        elif c:
            origin=np.array(a); n=np.array(b)-origin; n=n/np.linalg.norm(n); r=p-origin; q=math.radians(c)
            p=origin+r*math.cos(q)+np.cross(n,r)*math.sin(q)+n*np.dot(n,r)*(1-math.cos(q))
    return p

def inverse_kinematics(a,tip,point,target,joints,tolerance=.01):
    from .motion import vector
    if tip not in a.parts or not 1<=len(joints)<=12 or len(set(joints))!=len(joints): raise ValueError('Invalid IK tip or joints')
    p,t=vector(point),np.array(vector(target)); tol=pos(tolerance)
    lo=[];hi=[];q=[]
    for j in joints:
        if j not in a.parts or j in a.couplings or a.parts[j][2] not in ('slider','revolute'): raise ValueError('IK requires independent scalar movable joints')
        item=a.parts[j];lo.append(item[6]);hi.append(item[7]);q.append(item[5])
        if lo[-1]>=hi[-1]:raise ValueError('IK joint has no travel')
    def res(x):
        frames,_=a.frames(dict(zip(joints,x)));return point_world(p,frames[tip])-t
    fit=least_squares(res,q,bounds=(lo,hi),max_nfev=300,ftol=1e-10,xtol=1e-10,gtol=1e-10)
    err=float(np.linalg.norm(res(fit.x)))
    return {'passed':err<=tol,'joint_values':dict(zip(joints,map(float,fit.x))),'position_mm':(t+res(fit.x)).tolist(),'error_mm':err,'local_solution_only':True}

def sequence(a,keyframes,samples_per_segment=10,tolerance=1e-6):
    from .motion import collisions
    from .cylindrical_joint import interpolate
    if not isinstance(keyframes,list) or not 2<=len(keyframes)<=20 or type(samples_per_segment) is not int or not 2<=samples_per_segment<=101: raise ValueError('Invalid keyframe count or sample count')
    total=(len(keyframes)-1)*(samples_per_segment-1)+1;n=len(a.parts)
    if total>201 or n>30 or total*n*(n-1)//2>10000:raise ValueError('Sequence exceeds motion budget')
    keys=set(keyframes[0]['joints']); times=[val(k['time']) for k in keyframes]
    if not keys or any(set(k['joints'])!=keys for k in keyframes) or any(b<=a for a,b in zip(times,times[1:])):raise ValueError('Keyframes need identical joint IDs and increasing times')
    for k in keyframes:a.frames(k['joints'])
    frames=[]
    for i in range(len(keyframes)-1):
        left,right=keyframes[i:i+2]
        for k in range(samples_per_segment if i==len(keyframes)-2 else samples_per_segment-1):
            u=k/(samples_per_segment-1);q={j:interpolate(left['joints'][j],right['joints'][j],u) if a.parts[j][2]=='cylindrical' else val(left['joints'][j])*(1-u)+val(right['joints'][j])*u for j in keys};shapes=a.pose(q)
            frames.append({'time':times[i]*(1-u)+times[i+1]*u,'joints':q,'interferences':collisions(shapes,tolerance)})
    return {'frames':frames,'passed':not any(f['interferences'] for f in frames),'sampled_only':True}

def swept_envelope(a,component,poses,obstacles=(),tolerance=1e-6):
    if component not in a.parts or not 2<=len(poses)<=25 or len(obstacles)>20 or component in obstacles:raise ValueError('Invalid sweep component, sample count or obstacles')
    tol=val(tolerance)
    if tol<0:raise ValueError('Negative tolerance')
    frames0,_=a.frames(poses[0]);shapes=a.pose(poses[0]);envelope=shapes[component]; fixed={o:shapes[o] for o in obstacles}
    for q in poses[1:]:
        frames,_=a.frames(q)
        if any(frames[o]!=frames0[o] for o in obstacles):raise ValueError('Envelope obstacles must remain stationary')
        envelope=envelope.fuse(a.pose(q)[component]).clean()
        if not envelope.isValid():raise ValueError('Sampled envelope union invalid')
    hits=[]
    for o,s in fixed.items():
        v=envelope.intersect(s).Volume()
        if v>tol:hits.append({'component':o,'volume_mm3':v})
    b=envelope.BoundingBox()
    return {'volume_mm3':envelope.Volume(),'bounds_mm':[b.xlen,b.ylen,b.zlen],'interferences':hits,'passed':not hits,'sampled_only':True,'sample_count':len(poses)}
