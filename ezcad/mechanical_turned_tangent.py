import math
import numpy as np
from scipy.optimize import least_squares


def tangent_fit(mask, fits, tol, fixed_radius_px=None, junction_search_px=12):
    """Constrain one line followed by one circular arc; all samples rechecked."""
    if [f['kind'] for f in fits]!=['line','arc']:
        raise ValueError('Exact tangent fitting currently requires one line followed by one arc')
    n=mask.shape[1]; x=np.arange(n,dtype=float)+.5
    y=np.count_nonzero(mask,axis=0).astype(float)/2
    left,right=fits; j0=left['end'][0]; r0=left['end'][1]
    m0=(left['end'][1]-left['start'][1])/j0
    sign=right['circle'][3]; radius0=right['radius_px']
    minimum=max(8,4*tol); lower=max(minimum,j0-junction_search_px); upper=min(n-minimum,j0+junction_search_px)
    if lower>=upper:raise ValueError('No resolved tangent junction search interval')
    def unpack(p):
        j,r,m=p[:3]; R=fixed_radius_px if fixed_radius_px is not None else p[3]
        q=math.sqrt(1+m*m)
        return j,r,m,R,j+sign*R*m/q,r-sign*R/q
    def residual(p):
        j,r,m,R,cz,cr=unpack(p); arc=x>=j
        term=R*R-(x-cz)**2
        pred=np.where(arc,cr+sign*np.sqrt(np.maximum(term,0)),r+m*(x-j))
        # Penalize arcs crossing the branch domain; retain a fixed-size residual.
        invalid=np.where(arc,np.maximum(0,abs(x-cz)-R),0)
        end_invalid=max(0,abs(n-cz)-R)
        return np.r_[pred-y,invalid*10,end_invalid*10]
    initial=[min(upper,max(lower,j0)),r0,min(10,max(-10,m0))]
    low=[lower,1e-6,-10]; high=[upper,1e6,10]
    if fixed_radius_px is None:
        initial.append(min(1e7,max(1.,radius0)));low.append(1.);high.append(1e7)
    elif not math.isfinite(fixed_radius_px) or not 1<=fixed_radius_px<=1e7:
        raise ValueError('Invalid constrained radius')
    sol=least_squares(residual,initial,bounds=(low,high),max_nfev=300,x_scale='jac',ftol=1e-10,xtol=1e-10,gtol=1e-10)
    j,r,m,R,cz,cr=unpack(sol.x)
    # OCC classifies extremely shallow cones as cylinders, but the small
    # nonzero taper then disagrees with independently integrated profile volume.
    # For a land whose total taper is below 0.001 raster pixel (and well below
    # the approved raster tolerance), explicitly refit the cylindrical model.
    # This is a fit of a simpler primitive, not a post-fit coordinate snap.
    if sol.success and abs(m*j)<=min(.001,tol*.001):
        def axial_residual(p):
            return residual(np.r_[p[:2],0.,p[2:]])
        ids=[0,1]+([] if fixed_radius_px is not None else [3])
        axial=least_squares(axial_residual,sol.x[ids],
                            bounds=([low[i] for i in ids],[high[i] for i in ids]),
                            max_nfev=300,x_scale='jac',ftol=1e-10,xtol=1e-10,gtol=1e-10)
        if axial.success and np.max(np.abs(axial_residual(axial.x)[:n]))<=tol:
            j,r,m,R,cz,cr=unpack(np.r_[axial.x[:2],0.,axial.x[2:]])
    def rad(z):
        term=R*R-(np.asarray(z)-cz)**2
        if np.any(term< -1e-8*R*R):raise ValueError('Constrained arc exceeds resolved branch')
        return cr+sign*np.sqrt(np.maximum(term,0))
    ax=x[x<j]; bx=x[x>=j]
    e0=float(np.max(abs(r+m*(ax-j)-y[x<j])));e1=float(np.max(abs(rad(bx)-y[x>=j])))
    if not sol.success or max(e0,e1)>tol or min(r-m*j,r,float(np.min(rad(np.linspace(j,n,257)))))<=0:
        raise ValueError('Exact tangent fit exceeds raster allowance')
    joint=[float(j),float(r)]
    return [dict(kind='line',start=[0.,float(r-m*j)],mid=[float(j/2),float(r-m*j/2)],end=joint.copy(),max_radial_residual_px=e0),dict(kind='arc',start=joint.copy(),mid=[float((j+n)/2),float(rad((j+n)/2))],end=[float(n),float(rad(n))],circle=[float(cz),float(cr),float(R),sign],radius_px=float(R),max_radial_residual_px=e1)]
