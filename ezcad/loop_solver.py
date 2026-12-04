"""Simultaneous local rigid-body mate solve with explicit grounded poses."""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from .mate_solver import residual, transform


def fit_loop(poses, moving, pairs, scale, tolerance=1e-5):
    """Each pair is (occurrence A, local face A, occurrence B, local face B, mate).

    All movable poses are solved together. Local rank is not a proof of global
    mobility or uniqueness, particularly at singular configurations.
    """
    moving=list(moving)
    n=6*len(moving)
    if not n or not pairs or scale<=0:
        raise ValueError('Empty loop solve or invalid scale')
    def unpack(x, base):
        result=dict(base)
        for i,key in enumerate(moving):
            R,t=base[key]; d=x[6*i:6*i+6]
            result[key]=(Rotation.from_rotvec(d[:3])*R,np.asarray(t)+scale*d[3:])
        return result
    def errors(p):
        return [residual(transform(a,*p[i]),transform(b,*p[j]),s,scale)
                for i,a,j,b,s in pairs]
    def fun(x):
        return np.concatenate(errors(unpack(x,poses)))
    f=least_squares(fun,np.zeros(n),max_nfev=200,ftol=1e-11,xtol=1e-11,gtol=1e-11)
    result=unpack(f.x,poses)
    def at(x):return np.concatenate(errors(unpack(x,result)))
    eye=np.eye(n);eps=1e-6
    J=np.column_stack([(at(eps*v)-at(-eps*v))/(2*eps) for v in eye])
    singular=np.linalg.svd(J,compute_uv=False)
    rank=int(np.sum(singular>max(1e-7,singular[0]*1e-7)))
    err=[float(np.max(np.abs(r))) for r in errors(result)]
    return result,{'passed':max(err)<=tolerance,'max_residual_mm_equivalent':max(err),
                   'mate_residuals_mm_equivalent':err,'local_rank':rank,
                   'remaining_dof':n-rank,'local_solution_only':True,
                   'simultaneous':True,'solver_evaluations':int(f.nfev)}
