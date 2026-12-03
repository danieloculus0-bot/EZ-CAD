"""Fixed-ray verification of bounded iterative dense geometry refinement."""
import numpy as np
from .multi_dense import fuse_multi


def front_depth(mesh, pair, pixels):
    W=np.asarray(pair['camera_to_world'],dtype=float)
    v=(np.asarray(mesh.vertices)-W[:3,3])@W[:3,:3]
    if np.any(v[:,2]<=1) or not np.isfinite(v).all():raise ValueError('Mesh lies outside positive camera depth')
    f=mesh.faces;uv=v[:,:2]*pair['focal_px']/v[:,2,None]+[pair['cx'],pair['cy']]
    tri=uv[f];lo=tri.min(axis=1);hi=tri.max(axis=1);bins={};budget=0
    pixels=np.asarray(pixels,dtype=float)
    for i,p in enumerate(pixels):bins.setdefault(tuple(np.floor(p/16).astype(int)),[]).append(i)
    result=np.full(len(pixels),np.nan)
    for (x,y),group in bins.items():
        ids=np.flatnonzero((lo[:,0]<=16*(x+1))&(hi[:,0]>=16*x)&(lo[:,1]<=16*(y+1))&(hi[:,1]>=16*y))
        budget+=len(ids)*len(group)+len(f)
        if budget>30_000_000:raise ValueError('Fixed-ray validation exceeds work budget')
        a,b,c=np.moveaxis(tri[ids],1,0);ab=b-a;ac=c-a;det=ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
        good=np.abs(det)>1e-10;a,ab,ac,det=a[good],ab[good],ac[good],det[good];z=v[f[ids[good]],2]
        for i in group:
            q=pixels[i]-a;s=(q[:,0]*ac[:,1]-q[:,1]*ac[:,0])/det;t=(ab[:,0]*q[:,1]-ab[:,1]*q[:,0])/det
            hit=(s>=-1e-8)&(t>=-1e-8)&(s+t<=1+1e-8)
            if hit.any():result[i]=np.min(1/((1-s[hit]-t[hit])/z[hit,0]+s[hit]/z[hit,1]+t[hit]/z[hit,2]))
    return result


def freeze_rays(prior,pairs,limit_mm):
    frozen=[]
    for pair in pairs:
        p=np.asarray(pair['patch'].vertices,dtype=float)
        if not len(p) or np.any(p[:,2]<=1) or not np.isfinite(p).all():raise ValueError('Invalid stereo patch')
        uv=p[:,:2]*pair['focal_px']/p[:,2,None]+[pair['cx'],pair['cy']]
        # Canonical image-space order, deterministic stratified subset, no input-order preference.
        order=np.lexsort((uv[:,0],uv[:,1]));ids=order[np.linspace(0,len(order)-1,min(2048,len(order)),dtype=int)]
        depth=front_depth(prior,pair,uv[ids]);ok=np.isfinite(depth)&(np.abs(depth-p[ids,2])<=limit_mm)
        ids=ids[ok]
        if len(ids)<16:raise ValueError('Insufficient fixed validation rays for a camera pair')
        frozen.append((uv[ids],p[ids,2].copy()))
    return frozen


def evaluate(mesh,pairs,frozen):
    errors=[];views=[];missing=0
    for pair,(uv,depth) in zip(pairs,frozen):
        rendered=front_depth(mesh,pair,uv);valid=np.isfinite(rendered);missing+=int((~valid).sum())
        err=np.abs(rendered[valid]-depth[valid]);errors.extend(err.tolist())
        views.append(float(err.mean()) if len(err) else None)
    return {'rays':sum(len(d) for _,d in frozen),'missing':missing,'mean_mm':float(np.mean(errors)) if errors else None,'p95_mm':float(np.percentile(errors,95)) if errors else None,'per_view_mean_mm':views}


def refine_iterative(prior,pairs,max_shift_mm,agreement_mm=.5,min_views=2,iterations=3,adaptive_detail=None):
    if type(iterations) is not int or not 1<=iterations<=3:raise ValueError('Choose 1–3 refinement iterations')
    if type(max_shift_mm) not in (int,float) or not np.isfinite(max_shift_mm) or not 0<max_shift_mm<=10:raise ValueError('Invalid total displacement budget')
    if type(agreement_mm) not in (int,float) or not np.isfinite(agreement_mm) or not 0<agreement_mm<=max_shift_mm:raise ValueError('Invalid agreement tolerance')
    if type(min_views) is not int or not 2<=min_views<=6 or not isinstance(pairs,list) or not min_views<=len(pairs)<=6:raise ValueError('Require independent multi-angle evidence')
    frozen=freeze_rays(prior,pairs,max_shift_mm);before=evaluate(prior,pairs,frozen)
    current=prior.copy();score=before;used=0.;history=[];last=None
    for i in range(iterations):
        remaining=max_shift_mm-used
        if remaining<.005:break
        tol=min(agreement_mm,remaining)
        try:
            if i==0 and adaptive_detail is not None:
                from .multi_adaptive import refine
                candidate,receipt=refine(current,pairs,remaining,tol,min_views,**adaptive_detail)
            else:candidate,receipt=fuse_multi(current,pairs,remaining,tol,min_views)
        except ValueError as e:
            if i==0:raise
            history.append({'iteration':i+1,'accepted':False,'reason':str(e)});break
        new=evaluate(candidate,pairs,frozen);move=receipt['max_displacement_mm']
        accept=(new['missing']==0 and new['mean_mm'] is not None and new['mean_mm']<score['mean_mm']-1e-5 and new['p95_mm']<=score['p95_mm']+.005 and all(a is not None and a<=b+.005 for a,b in zip(new['per_view_mean_mm'],score['per_view_mean_mm'])) and used+move<=max_shift_mm+1e-8 and candidate.is_volume and .85<=candidate.volume/prior.volume<=1.15 and candidate.euler_number==prior.euler_number and candidate.body_count==prior.body_count)
        history.append({'iteration':i+1,'accepted':bool(accept),'validation':new,'max_displacement_mm':move})
        if not accept:break
        current,score,last=candidate,new,receipt;used+=move
    return current,{'method':'iterative_fixed_ray_multi_angle_refinement','initial_validation':before,'final_validation':score,'iterations':history,'accepted_iterations':sum(x['accepted'] for x in history),'cumulative_max_displacement_bound_mm':used,'last_accepted_refinement':last,'physical_accuracy_verified':False,'limitations':'Fixed stereo measurement rays from the same inputs, not independent held-out truth. No hidden anatomy synthesis or self-intersection certification.'}
