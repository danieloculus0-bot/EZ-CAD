"""Equal-radius S blend between two parallel axial lands."""
import math
import numpy as np
from scipy.optimize import least_squares


def parallel_blend(mask, fits, tol, fixed_radius_px=None, junction_search_px=12):
    if [f['kind'] for f in fits]!=['line','arc','arc','line']:
        raise ValueError('Parallel blend requires line, arc, arc, line spans')
    n=mask.shape[1]; x=np.arange(n,dtype=float)+.5
    y=np.count_nonzero(mask,axis=0).astype(float)/2
    a0,b0=fits[0]['end'][0],fits[2]['end'][0]
    r0=float(np.median(y[x<a0])); end0=float(np.median(y[x>=b0]))
    sign=1 if end0>r0 else -1
    if abs(end0-r0)<=4*tol:raise ValueError('Blend rise is not resolved')
    minimum=max(8,4*tol)
    alo,ahi=max(minimum,a0-junction_search_px),min(a0+junction_search_px,b0-2*minimum)
    blo,bhi=max(b0-junction_search_px,a0+2*minimum),min(n-minimum,b0+junction_search_px)
    if alo>=ahi or blo>=bhi:raise ValueError('No resolved blend junction search interval')
    if fixed_radius_px is not None and (not math.isfinite(fixed_radius_px) or not 1<=fixed_radius_px<=1e7):
        raise ValueError('Invalid constrained radius')
    def unpack(p):
        a,b,r=p[:3]; d=(b-a)/2
        R=fixed_radius_px if fixed_radius_px is not None else d+math.exp(p[3])
        rise=2*sign*(R-math.sqrt(max(0.,R*R-d*d)))
        return a,b,r,d,R,r+rise
    def predicted(p,z):
        a,b,r,d,R,end=unpack(p); mid=(a+b)/2
        first=r+sign*(R-np.sqrt(np.maximum(0,R*R-(z-a)**2)))
        second=end-sign*(R-np.sqrt(np.maximum(0,R*R-(z-b)**2)))
        return np.where(z<a,r,np.where(z<mid,first,np.where(z<b,second,end)))
    def residual(p):
        a,b,r,d,R,end=unpack(p)
        return np.r_[predicted(p,x)-y,10*max(0.,d-R+1e-5),10*max(0.,minimum-d)]
    p=[a0,b0,r0];low=[alo,blo,1e-6];high=[ahi,bhi,1e6]
    if fixed_radius_px is None:
        R0=float(np.mean([fits[1]['radius_px'],fits[2]['radius_px']]))
        p.append(math.log(max(1.,R0-(b0-a0)/2)));low.append(math.log(1e-5));high.append(math.log(1e7))
    sol=least_squares(residual,p,bounds=(low,high),max_nfev=300,x_scale='jac',ftol=1e-10,xtol=1e-10,gtol=1e-10)
    a,b,r,d,R,end=unpack(sol.x);mid=(a+b)/2
    if not sol.success or d<minimum or d>=R or min(r,end)<=0 or max(abs(predicted(sol.x,x)-y))>tol:
        raise ValueError('Parallel tangent blend exceeds raster allowance')
    if abs(end-r)<=4*tol:raise ValueError('Blend rise is not resolved')
    boundaries=[0.,float(a),float(mid),float(b),float(n)]
    # Use common endpoint objects and exact analytic circles, not independently fitted arcs.
    ends=[float(v) for v in predicted(sol.x,np.array(boundaries))]
    out=[]
    for i,(lo,hi) in enumerate(zip(boundaries,boundaries[1:])):
        q=(x>=lo)&(x<hi)
        f=dict(kind='arc' if i in (1,2) else 'line',start=[lo,ends[i]],end=[hi,ends[i+1]],
               mid=[(lo+hi)/2,float(predicted(sol.x,np.array([(lo+hi)/2]))[0])],
               max_radial_residual_px=float(max(abs(predicted(sol.x,x[q])-y[q]))))
        if i==1:f.update(radius_px=float(R),circle=[float(a),float(r+sign*R),float(R),-sign])
        if i==2:f.update(radius_px=float(R),circle=[float(b),float(end-sign*R),float(R),sign])
        out.append(f)
    return out
