"""Automatic detail-view correspondence and focal estimation.

Only the canonical landmarks and explicitly compatible detail photographs
participate. Focal hypotheses are ranked on training correspondences only.
"""
import cv2
import numpy as np
from scipy.optimize import least_squares


def match(anchors,coarse,detail,mask):
    h,w=mask.shape
    out={};used=[]
    for k,p in sorted({**coarse,**detail}.items()):
        if k not in anchors:continue
        uv=np.asarray(p,float);xyz=np.asarray(anchors[k],float)
        if uv.shape!=(2,) or xyz.shape!=(3,) or not np.isfinite(uv).all() or not np.isfinite(xyz).all():continue
        if not (0<=uv[0]<w and 0<=uv[1]<h):continue
        x,y=np.clip(np.rint(uv).astype(int),[0,0],[w-1,h-1])
        if not mask[max(0,y-2):y+3,max(0,x-2):x+3].any():continue
        # Aliased facial labels (e.g. both chin labels) are not independent.
        if any(np.linalg.norm(xyz-a)<1e-7 or np.linalg.norm(uv-b)<.5 for a,b in used):continue
        out[k]=uv.tolist();used.append((xyz,uv))
    return out


def estimate_intrinsics(anchors,obs,shape,prior,tolerance):
    h,w=shape;size=max(w,h)
    if len(obs)<8:raise ValueError('Insufficient canonical detail correspondences')
    keys=sorted(obs);holdout=keys[::4][:2];train=[k for k in keys if k not in holdout]
    xyz=np.asarray([anchors[k] for k in train],float);uv=np.asarray([obs[k] for k in train],float)
    def K(f):return np.array([[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1.]])
    if prior is not None and (not np.isfinite(prior) or not 20<=prior<=20000):
        raise ValueError('Invalid close-up focal prior')
    if len(obs)<12:
        if prior is None:raise ValueError('Sparse close-up requires focal metadata')
        return K(prior),'metadata_prior'
    s=np.linalg.svd(xyz-xyz.mean(0),compute_uv=False)
    if s[0]<=1e-8 or s[-1]<.04*s[0]:
        if prior is None:raise ValueError('Close-up focal estimation requires nonplanar geometry')
        return K(prior),'metadata_prior'
    low=max(20.,.25*size);high=min(20000.,5.*size)
    if low>=high:raise ValueError('Invalid focal bounds')
    starts=[.5*size,.8*size,1.2*size,2*size,3.5*size]
    if prior is not None:starts.insert(0,prior)
    def residual(z):
        return (cv2.projectPoints(xyz,z[:3],z[3:6],K(np.exp(z[6])),None)[0].reshape(-1,2)-uv).ravel()
    best=None
    for f in starts:
        if not low<f<high:continue
        try:
            ok,r,t=cv2.solvePnP(xyz,uv,K(f),None,flags=cv2.SOLVEPNP_EPNP)
            if not ok:continue
            fit=least_squares(residual,np.r_[r.ravel(),t.ravel(),np.log(f)],
                bounds=(np.r_[[-np.inf]*6,np.log(low)],np.r_[[np.inf]*6,np.log(high)]),max_nfev=100)
            z=fit.x;f=float(np.exp(z[6]))
            errors=np.linalg.norm(residual(z).reshape(-1,2),axis=1)
            depth=(xyz@cv2.Rodrigues(z[:3])[0].T+z[3:6])[:,2]
            if errors.max()>tolerance or np.any(depth<=0) or not low*1.01<f<high*.99:continue
            score=float(np.mean(errors**2))
            if best is None or score<best[0]:best=(score,f)
        except (ValueError,cv2.error,np.linalg.LinAlgError):continue
    if best is None:
        if prior is None:raise ValueError('Close-up focal estimation failed')
        return K(prior),'metadata_prior'
    return K(best[1]),'training_only_focal_estimate'


def automatic_spec(spec,anchors,detail,mask,tolerance):
    coarse=spec.get('coarse_observations',{})
    obs=match(anchors,coarse,detail,mask)
    if len(obs)<8:raise ValueError('Insufficient unique canonical close-up correspondences')
    # Prefer views that resolve the same established landmarks at higher
    # pixel density than the canonical photographs. No ratio is inferred
    # from a different landmark set.
    spans=[]
    for row in spec.get('canonical_observations',[]):
        keys=sorted(set(obs)&set(row))
        if len(keys)<8:continue
        span=float(np.linalg.norm(np.ptp(np.asarray([row[k] for k in keys],float),axis=0)))
        local=float(np.linalg.norm(np.ptp(np.asarray([obs[k] for k in keys],float),axis=0)))
        if span>1:spans.append(local/span)
    gain=min(spans) if spans else None
    if gain is None or gain<1.2:raise ValueError('No demonstrated close-up pixel-density gain')
    K,method=estimate_intrinsics(anchors,obs,mask.shape,spec.get('focal_px_prior'),tolerance)
    return {**spec,'intrinsics':K.tolist(),'registration_points':obs},{
        'focal_method':method,'focal_px':float(K[0,0]),'pixel_span_gain_min':float(gain),
        'intrinsics_calibrated':False,'matched_correspondences':len(obs)}
