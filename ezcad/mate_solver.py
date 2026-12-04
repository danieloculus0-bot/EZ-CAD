"""Local six-DOF rigid mate solver. Coordinates in mm; angles in radians internally."""
import math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

def _v(x):
    return np.asarray(x,dtype=float)

def _unit(x):
    x=_v(x)
    return x/np.linalg.norm(x)

def transform(face,R,t):
    return {**face,'point':R.apply(face['point'])+t,'axis':R.apply(face['axis'])}

def residual(a,b,s,L):
    """a is moving, b fixed. Return residuals in mm-equivalent units."""
    u,v=_unit(a['axis']),_unit(b['axis'])
    d=_v(a['point'])-_v(b['point'])
    kind=s['kind'];sign=-1 if s.get('opposed',kind=='coincident') else 1
    align=L*(u-sign*v)
    normal=float(d@v)
    radial=d-normal*v
    if kind in ('parallel','flush','coincident','offset','concentric','coaxial'):
        if kind=='parallel':return align
        if kind in ('concentric','coaxial'):return np.r_[align,radial]
        return np.r_[align,normal-float(s.get('offset_mm',0))]
    if kind in ('perpendicular','angle'):
        target=math.pi/2 if kind=='perpendicular' else math.radians(float(s['angle_deg']))
        # atan2 stays sensitive near parallel and antiparallel configurations.
        if target==0:return L*(u-v)
        if target==math.pi:return L*(u+v)
        return np.array([L*(math.atan2(np.linalg.norm(np.cross(u,v)),float(u@v))-target)])
    if kind=='tangent':
        side=float(s.get('side',1))
        if a['kind']=='cylinder' and b['kind']=='plane':
            return np.array([L*float(u@v),normal-side*a['radius']])
        if a['kind']=='plane' and b['kind']=='cylinder':
            return np.array([L*float(u@v),float(-d@u)-side*b['radius']])
        return np.r_[align,np.linalg.norm(radial)-a['radius']-b['radius']]
    raise ValueError('Unknown mate type')

def fit_pose(pairs,R0,t0,L,tolerance=1e-5):
    """Solve near the supplied pose with bounded deterministic alternate starts."""
    t0=_v(t0)
    def unpack(x):
        return Rotation.from_rotvec(x[:3])*R0,t0+L*x[3:]
    def fun(x):
        R,t=unpack(x)
        return np.concatenate([residual(transform(a,R,t),b,s,L) for a,b,s in pairs])
    starts=[np.zeros(6)]
    for i in range(3):
        for angle in (math.pi/2,-math.pi/2,math.pi):
            seed=np.zeros(6);seed[i]=angle;starts.append(seed)
    best=None
    for seed in starts:
        f=least_squares(fun,seed,max_nfev=150,ftol=1e-11,xtol=1e-11,gtol=1e-11)
        err=float(np.max(np.abs(f.fun)))
        score=(err,float(np.linalg.norm(f.x)))
        if best is None or score<best[0]:best=(score,f)
        if err<=tolerance:break
    _,f=best
    R,t=unpack(f.x)
    def at(delta):
        rr=Rotation.from_rotvec(delta[:3])*R
        tt=t+L*delta[3:]
        return np.concatenate([residual(transform(a,rr,tt),b,s,L) for a,b,s in pairs])
    eps=1e-6
    J=np.column_stack([(at(eps*e)-at(-eps*e))/(2*eps) for e in np.eye(6)])
    # Rank of local independent equations, not a global mechanism proof.
    _,sing,V=np.linalg.svd(J,full_matrices=True)
    rank=int(np.sum(sing>max(1e-7,(sing[0] if len(sing) else 0)*1e-7)))
    errors=[float(np.max(np.abs(residual(transform(a,R,t),b,s,L)))) for a,b,s in pairs]
    return R,t,{'passed':max(errors)<=tolerance,'max_residual_mm_equivalent':max(errors),
                'mate_residuals_mm_equivalent':errors,'local_rank':rank,'remaining_dof':6-rank,
                'local_nullspace_scaled':V[rank:].tolist(),
                'local_solution_only':True}
