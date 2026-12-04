"""Rigid segment normalization for articulated captures, without mesh skinning."""
import numpy as np


def _xyz(points, key):
    p=np.asarray(points[key],float)
    if p.shape!=(3,) or not np.isfinite(p).all():raise ValueError('Invalid joint/marker coordinate')
    return p


def _frame(a,b,c):
    axis=b-a;length=float(np.linalg.norm(axis))
    if length<=1e-8:raise ValueError('Degenerate segment')
    x=axis/length
    offset=c-a;radial=offset-x*float(offset@x)
    radius=float(np.linalg.norm(radial))
    if radius<.08*length:raise ValueError('Axial twist is unobservable')
    y=radial/radius;z=np.cross(x,y)
    return np.column_stack((x,y,z)),length,radius


def fit_segment(canonical,posed,endpoints,orientation,holdout,relative_tolerance=.03):
    """Map a posed rigid segment to canonical coordinates, without scaling.

    The orientation and validation markers must be independently observed on
    that same rigid segment, not an adjacent joint that bends independently.
    """
    if not isinstance(endpoints,(tuple,list)) or len(endpoints)!=2:
        raise ValueError('Supply two segment endpoints')
    keys=[*endpoints,orientation,holdout]
    if any(not isinstance(k,str) or not k for k in keys) or len(set(keys))!=4:
        raise ValueError('Require four distinct segment landmarks')
    if not np.isfinite(relative_tolerance) or not 0<relative_tolerance<=.05:
        raise ValueError('Invalid segment tolerance')
    a,b,c,d=[_xyz(canonical,k) for k in keys]
    u,v,w,t=[_xyz(posed,k) for k in keys]
    A,L,radial=_frame(a,b,c);B,l,posed_radial=_frame(u,v,w)
    if abs(l-L)>relative_tolerance*L:
        raise ValueError('Segment length changed')
    # A nearly axial validation point cannot independently check twist.
    if np.linalg.norm(np.cross(d-a,A[:,0]))<.08*L or np.linalg.norm(np.cross(t-u,B[:,0]))<.08*l:
        raise ValueError('Holdout does not constrain axial twist')
    R=A@B.T;offset=(a+b)/2-R@((u+v)/2)
    train=np.asarray([u,v,w])@R.T+offset
    errors=np.linalg.norm(train-np.asarray([a,b,c]),axis=1)
    check=float(np.linalg.norm(R@t+offset-d))
    if errors.max()>relative_tolerance*L or check>relative_tolerance*L:
        raise ValueError('Independent segment geometry conflict')
    return {'rotation':R.tolist(),'translation':offset.tolist(),
            'segment_length':L,'posed_length':l,'scale':1.,
            'relative_length_change':abs(l-L)/L,'training_max_relative':float(errors.max()/L),
            'holdout_relative':check/L,'orientation_radius_relative':radial/L,
            'posed_orientation_radius_relative':posed_radial/l,
            'physical_accuracy_verified':False,'articulation_output':False}


def apply_segment(transform,points):
    p=np.asarray(points,float)
    if p.ndim!=2 or p.shape[1]!=3 or not np.isfinite(p).all():
        raise ValueError('Invalid segment sample coordinates')
    R=np.asarray(transform['rotation'],float);t=np.asarray(transform['translation'],float)
    return p@R.T+t
