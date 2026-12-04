"""Conforming subdivision guided by consistent multi-angle surface probes."""
import numpy as np
from .adaptive_detail import subdivide_edges
from .multi_dense import consensus, fuse_multi


def refine(prior,pairs,max_shift_mm,agreement_mm=.5,min_views=2,passes=2,face_budget=250000,residual_mm=.25):
    if type(passes) is not int or not 1<=passes<=3 or type(face_budget) is not int or not len(prior.faces)<=face_budget<=250000:
        raise ValueError('Invalid adaptive refinement budget')
    if type(residual_mm) not in (int,float) or not np.isfinite(residual_mm) or type(max_shift_mm) not in (int,float) or not 0<residual_mm<max_shift_mm:
        raise ValueError('Invalid detail threshold')
    if type(min_views) is not int or min_views<2:raise ValueError('Adaptive multi-angle refinement requires at least two views')
    out=prior.copy();counts=[]
    for _ in range(passes):
        e=out.edges_unique
        # Bounded probe batches; all use the same unchanged geometry and calibration.
        ev,ok,*_=consensus(out,pairs,max_shift_mm,agreement_mm,min_views)
        vertex=np.full(len(out.vertices),np.nan);vertex[ok]=np.nanmedian(ev[:,ok],axis=0)
        scores=np.zeros(len(e))
        for start in range(0,len(e),20000):
            batch=e[start:start+20000];evidence,eligible,*_=consensus(out,pairs,max_shift_mm,agreement_mm,min_views,edges=batch)
            ids=np.flatnonzero(eligible);offset=np.nanmedian(evidence[:,ids],axis=0)
            endpoints=vertex[batch[ids]];both=np.isfinite(endpoints).all(axis=1)
            error=np.abs(offset);error[both]=np.abs(offset[both]-endpoints[both].mean(axis=1))
            scores[start+ids]=error
        ids=np.flatnonzero(scores>=residual_mm);count=min(len(ids),(face_budget-len(out.faces))//2)
        if not count:break
        ids=ids[np.lexsort((ids,-scores[ids]))[:count]]
        out=subdivide_edges(out,{tuple(sorted(map(int,e[i]))) for i in ids});counts.append(count)
    result,receipt=fuse_multi(out,pairs,max_shift_mm,agreement_mm,min_views)
    receipt['adaptive_detail']={'method':'multi_angle_midpoint_consensus','original_triangles':len(prior.faces),'refined_triangles':len(out.faces),'split_edges_per_pass':counts,'residual_threshold_mm':residual_mm,'face_budget':face_budget,'geometry_unchanged_before_fusion':True}
    receipt['faces_unchanged_relative_to_input']=len(out.faces)==len(prior.faces)
    return result,receipt
