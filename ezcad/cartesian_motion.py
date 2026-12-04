"""Sampled Cartesian path following from the current native joint pose."""
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from .modeling import val,pos
from .joint_ik import solve,frame_rotation
from .mechanisms import point_world
from .motion import vector,collisions


def follow(a,tip,point,joints,waypoints,samples_per_segment=5,tolerance=.01,
           orientation_tolerance_deg=.1,orientation_weight_mm=10.,volume_tolerance_mm3=1e-6):
    if tip not in a.parts or not isinstance(joints,list) or not 1<=len(joints)<=12 or any(not isinstance(j,str) or j not in a.parts for j in joints) or len(set(joints))!=len(joints):
        raise ValueError('Invalid Cartesian tip or joints')
    if not isinstance(waypoints,list) or not 1<=len(waypoints)<=20 or type(samples_per_segment) is not int or not 2<=samples_per_segment<=21:
        raise ValueError('Invalid Cartesian waypoint or sample count')
    total=1+len(waypoints)*(samples_per_segment-1);n=len(a.parts)
    if total>101 or n>30 or total*n*(n-1)//2>10000:raise ValueError('Cartesian path exceeds sample budget')
    tol=pos(tolerance);volume_tol=val(volume_tolerance_mm3)
    if volume_tol<0:raise ValueError('Negative interference tolerance')
    goals=[];last=0.;oriented=None
    for w in waypoints:
        if not isinstance(w,dict) or set(w) not in ({'time','position_mm'},{'time','position_mm','orientation_deg'}):raise ValueError('Invalid Cartesian waypoint')
        time=val(w['time']);p=np.array(vector(w['position_mm']));has_orientation='orientation_deg' in w
        if time<=last or (oriented is not None and has_orientation!=oriented):raise ValueError('Waypoints need increasing positive times and consistent orientation targets')
        r=Rotation.from_euler('xyz',vector(w['orientation_deg']),degrees=True) if has_orientation else None
        goals.append((time,p,r));last=time;oriented=has_orientation
    local=vector(point);steps,values=a.frames();start=point_world(local,steps[tip]);rotation=frame_rotation(steps[tip]) if oriented else None
    seed={j:values[j] for j in joints};frames=[]
    def sample(time,p,r):
        nonlocal seed
        fit=solve(a,tip,local,p.tolist(),joints,tol,point_world,
                  orientation_tolerance_deg=orientation_tolerance_deg,orientation_weight_mm=orientation_weight_mm,
                  seed=seed,target_rotation=r)
        hits=collisions(a.pose(fit['joint_values']),volume_tol) if fit['passed'] else []
        frame={'time':time,'target_mm':p.tolist(),'joints':fit['joint_values'],'position_mm':fit['position_mm'],
               'error_mm':fit['error_mm'],'ik_passed':fit['passed'],'interferences':hits,'accepted':fit['passed'] and not hits}
        if r is not None:frame.update(target_orientation_xyzw=r.as_quat().tolist(),orientation_xyzw=fit['orientation_xyzw'],orientation_error_deg=fit['orientation_error_deg'])
        frames.append(frame)
        if frame['accepted']:seed=fit['joint_values']
        return frame['accepted']
    def result():
        failed=next((f for f in frames if not f['accepted']),None)
        return {'passed':failed is None and len(frames)==total,'frames':frames,'requested_samples':total,
                'accepted_samples':sum(f['accepted'] for f in frames),'sampled_only':True,
                'failure_reason':('interference' if failed['ik_passed'] else 'unreachable_or_unresolved_pose') if failed else None}
    if not sample(0.,start,rotation):return result()
    left_time,left_p,left_r=0.,start,rotation
    for time,p,r in goals:
        slerp=Slerp([0.,1.],Rotation.concatenate([left_r,r])) if oriented else None
        for i in range(1,samples_per_segment):
            u=i/(samples_per_segment-1);q=left_p*(1-u)+p*u
            if not sample(left_time+(time-left_time)*u,q,slerp(u) if oriented else None):return result()
        left_time,left_p,left_r=time,p,r
    return result()
