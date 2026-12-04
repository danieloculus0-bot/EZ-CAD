"""Synchronized rest-to-rest quintic trajectories with analytic coordinate limits."""
import math
from .cylindrical_joint import KEYS,coordinates
from .motion import collisions
from .motion_clearance import validate,measure

VMAX=15/8
AMAX=10/math.sqrt(3)


def timed(a,waypoints,velocity_limits,acceleration_limits,resolution,max_dt_s=.1,
          minimum_clearance_mm=0.,clearance_pairs=None,trace_component=None,
          clearance_refine_mm=0.,max_samples=1000,volume_tolerance_mm3=1e-6):
    if a.closure is not None or a.couplings:
        raise ValueError('Timed trajectories require independent open-chain joints')
    def number(v,positive=False):
        if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 or positive and v<=0:
            raise ValueError('Invalid trajectory coordinate or limit')
        return float(v)
    dt=number(max_dt_s,True);refine=number(clearance_refine_mm);tol=number(volume_tolerance_mm3)
    n=len(a.parts)
    if refine<0 or tol<0 or type(max_samples) is not int or not 2<=max_samples<=5000 or n>30 or max_samples*n*(n-1)//2>100000:
        raise ValueError('Invalid timed trajectory budget')
    minimum,pairs=validate(a,minimum_clearance_mm,clearance_pairs,trace_component)
    if not isinstance(waypoints,list) or not 2<=len(waypoints)<=101 or not isinstance(waypoints[0],dict) or not waypoints[0]:
        raise ValueError('Supply two to 101 joint waypoints')
    ids=set(waypoints[0]);tables=[*waypoints,velocity_limits,acceleration_limits,resolution]
    if any(not isinstance(row,dict) or set(row)!=ids for row in tables):raise ValueError('All trajectory tables must cover the same joints')
    _,current=a.frames();channels=[]
    for j in sorted(ids):
        if j not in a.parts or a.parts[j][2] not in ('slider','revolute','cylindrical'):raise ValueError('Select independent moving joints')
        channels.extend((j,k) for k in (KEYS if a.parts[j][2]=='cylindrical' else (None,)))
    if len(channels)>24:raise ValueError('Timed trajectory supports up to 24 coordinates')
    def flatten(row,positive=False):
        for j in ids:
            if a.parts[j][2]=='cylindrical':coordinates(row[j])
        return tuple(number(row[j][k] if k else row[j],positive) for j,k in channels)
    def unpack(x):
        out={}
        for (j,k),v in zip(channels,x):
            if k:out.setdefault(j,{})[k]=v
            else:out[j]=v
        return out
    points=[flatten(q) for q in waypoints];vmax,amax,step=(flatten(q,True) for q in (velocity_limits,acceleration_limits,resolution))
    if points[0]!=flatten(current):raise ValueError('First waypoint must equal current joint pose')
    for q in waypoints:a.frames(q)
    segments=[];elapsed=0.
    for x,y in zip(points,points[1:]):
        delta=tuple(b-a for a,b in zip(x,y))
        if not any(delta):continue
        duration=max(max(VMAX*abs(d)/v,math.sqrt(AMAX*abs(d)/acc)) for d,v,acc in zip(delta,vmax,amax))
        if not math.isfinite(duration) or duration<=0 or elapsed+duration>1e6:raise ValueError('Invalid trajectory duration')
        segments.append({'start_s':elapsed,'duration_s':duration,'start':unpack(x),'end':unpack(y),
                         'peak_velocity':unpack(tuple(VMAX*abs(d)/duration for d in delta)),
                         'peak_acceleration':unpack(tuple(AMAX*abs(d)/duration**2 for d in delta))})
        elapsed+=duration
    if not segments:raise ValueError('Trajectory contains no movement')
    frames=[];checks=0;failure=None;refinements=0
    def evaluate(seg,u):
        nonlocal checks
        if checks>=max_samples:raise RuntimeError('sample_budget_exhausted')
        x,y=flatten(seg['start']),flatten(seg['end']);T=seg['duration_s'];d=tuple(b-a for a,b in zip(x,y))
        s=u**3*(10+u*(-15+6*u));ds=30*u*u*(1-u)**2;dds=60*u*(1-u)*(1-2*u)
        q=unpack(tuple(a+b*s for a,b in zip(x,d)));shapes=a.pose(q);checks+=1
        row={'time_s':seg['start_s']+T*u,'joints':q,'velocity':unpack(tuple(b*ds/T for b in d)),
             'acceleration':unpack(tuple(b*dds/T**2 for b in d)),
             'interferences':collisions(shapes,tol),**measure(shapes,minimum,pairs)}
        if trace_component is not None:row['trace_mm']=list(shapes[trace_component].Center().toTuple())
        return row
    def good(f):return not f['interferences'] and not f['clearance_violations']
    def divide(seg,l,r,left,right,depth=0):
        nonlocal refinements
        distance=max(abs(b-a)/d for a,b,d in zip(flatten(left['joints']),flatten(right['joints']),step))
        near=refine>0 and any(f['minimum_clearance_mm'] is not None and f['minimum_clearance_mm']<minimum+refine for f in (left,right))
        factor=.25 if near else 1.
        if distance<=factor+1e-12 and (r-l)*seg['duration_s']<=dt*factor+1e-12:
            frames.append(right);return good(right)
        if depth>=40:raise RuntimeError('sample_budget_exhausted')
        refinements+=1;mid=(l+r)/2;middle=evaluate(seg,mid)
        return divide(seg,l,mid,left,middle,depth+1) and divide(seg,mid,r,middle,right,depth+1)
    try:
        for seg in segments:
            left=frames[-1] if frames else evaluate(seg,0.)
            if not frames:frames.append(left)
            if not good(left):failure='interference_or_clearance';break
            right=evaluate(seg,1.)
            if not divide(seg,0.,1.,left,right):failure='interference_or_clearance';break
    except RuntimeError as exc:
        if str(exc)!='sample_budget_exhausted':raise
        failure=str(exc)
    return {'passed':failure is None,'failure_reason':failure,'duration_s':elapsed,'sampled_only':True,
            'profile':'quintic_rest_to_rest','stops_at_waypoints':True,'segments':segments if failure is None else [],
            'frames':frames,'pose_checks':checks,'adaptive_refinements':refinements,
            'required_clearance_mm':minimum,'clearance_pairs':[list(p) for p in pairs],
            'coordinate_units':'mm or degrees; derivatives per second and per second squared'}
