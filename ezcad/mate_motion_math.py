"""Infer only simple rigid freedoms supported by finite mate-equation probes."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from .mate_solver import residual,transform

def advance(R,t,mode,axis,pivot,amount):
    axis=np.asarray(axis,dtype=float)
    axis=axis/np.linalg.norm(axis)
    t=np.asarray(t,dtype=float);pivot=np.asarray(pivot,dtype=float)
    if mode=='slide':
        return R,t+axis*amount
    if mode=='rotate':
        delta=Rotation.from_rotvec(axis*math.radians(amount))
        return delta*R,pivot+delta.apply(t-pivot)
    raise ValueError('Unsupported constrained motion')

def infer(pairs,R,t,L,nullspace,tolerance=1e-5):
    """Nullspace classification plus finite analytic residual validation.

    Returns a suggestion, never creates a physical joint or claims unlimited
    travel. A finite probe can falsify a local inference, not prove all travel.
    """
    V=np.asarray(nullspace,dtype=float).reshape(-1,6)
    n=len(V)
    result={'remaining_dof':n,'joint_kind':'fixed' if n==0 else 'unclassified',
            'modes':[],'suggestion_only':True,'finite_probe_verified':False}
    if n not in (1,2):return result
    t=np.asarray(t,dtype=float)
    def valid(mode,axis,pivot):
        for value in ((-L*.25,L*.25) if mode=='slide' else (-45.,45.,90.)):
            rr,tt=advance(R,t,mode,axis,pivot,value)
            if any(np.max(np.abs(residual(transform(a,rr,tt),b,s,L)))>tolerance
                   for a,b,s in pairs):return False
        return True
    if n==1:
        w=V[0,:3];v=V[0,3:]*L
        norm=np.linalg.norm(w)
        if norm<1e-7:
            if np.linalg.norm(v)<1e-12:return result
            axis=v/np.linalg.norm(v);pivot=t;kind='slider';modes=['slide']
        else:
            axis=w/norm
            if abs(float(axis@v))/norm>1e-6*L:return result
            pivot=t+np.cross(w,v)/(norm**2);kind='revolute';modes=['rotate']
    else:
        # A cylindrical pair has independent translation and rotation about
        # the same line. Require a real coaxial face constraint as evidence.
        axes=[b for a,b,s in pairs if s['kind'] in ('coaxial','concentric')]
        if not axes:return result
        axis=np.asarray(axes[0]['axis'],dtype=float);axis/=np.linalg.norm(axis)
        pivot=np.asarray(axes[0]['point'],dtype=float)
        slide=np.r_[np.zeros(3),axis]
        spin=np.r_[axis,np.cross(axis,t-pivot)/L]
        for twist in (slide,spin):
            if np.linalg.norm(twist-V.T@(V@twist))>1e-6*np.linalg.norm(twist):return result
        kind='cylindrical';modes=['slide','rotate']
    if not all(valid(mode,axis,pivot) for mode in modes):return result
    result.update(joint_kind=kind,modes=modes,axis=axis.tolist(),pivot_mm=pivot.tolist(),
                  finite_probe_verified=True)
    return result
