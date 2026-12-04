"""Initialize subject-specific 3D anchors from stable 2D tracks, without a template."""
from itertools import combinations
import cv2
import numpy as np
from .canonical_photo_fusion import _points, reconstruct


def _seed(a,b,keys,K,L,tolerance,diagnostic=None):
    def reject(reason):
        if diagnostic is not None:diagnostic['reason']=reason
        return None
    x=cv2.undistortPoints(np.array([a[k] for k in keys])[:,None,:],K,None).reshape(-1,2)
    y=cv2.undistortPoints(np.array([b[k] for k in keys])[:,None,:],L,None).reshape(-1,2)
    threshold=tolerance/max(K[0,0],K[1,1],L[0,0],L[1,1])
    E,m=cv2.findEssentialMat(x,y,np.eye(3),method=cv2.RANSAC,prob=.999,threshold=threshold,maxIters=1000)
    if E is None or m is None or E.shape!=(3,3):
        return reject('essential_matrix')
    n,R,t,mask=cv2.recoverPose(E,x,y,np.eye(3),mask=m.copy())
    keep=mask.ravel()!=0
    if n<max(8,int(np.ceil(.75*len(keys)))):
        return reject('pose_inlier_count')
    P=np.column_stack([np.eye(3),np.zeros(3)])
    Q=np.column_stack([R,t])
    h=cv2.triangulatePoints(P,Q,x[keep].T,y[keep].T)
    if np.any(abs(h[3])<1e-10):
        return reject('invalid_homogeneous_depth')
    p=(h[:3]/h[3]).T
    q=p@R.T+t.ravel()
    if not np.isfinite(p).all() or np.any(p[:,2]<=0) or np.any(q[:,2]<=0):
        return reject('invalid_triangulated_depth')
    def pixels(v,M):
        uv=v[:,:2]/v[:,2,None]
        return uv*[M[0,0],M[1,1]]+M[:2,2]
    used=np.array(keys)[keep]
    errors=np.maximum(np.linalg.norm(pixels(p,K)-np.array([a[k] for k in used]),axis=1),
                      np.linalg.norm(pixels(q,L)-np.array([b[k] for k in used]),axis=1))
    good=errors<=tolerance
    if good.sum()<max(8,int(np.ceil(.75*len(keys)))):
        return reject('reprojection_consensus')
    p=p[good];used=used[good]
    d=p/np.linalg.norm(p,axis=1)[:,None]
    v=p+R.T@t.ravel()
    v/=np.linalg.norm(v,axis=1)[:,None]
    angles=np.degrees(np.arccos(np.clip(np.einsum('ij,ij->i',d,v),-1,1)))
    angle=float(np.median(angles))
    if not 5<=angle<=80:
        return reject('insufficient_or_excessive_parallax')
    centered=p-p.mean(0)
    s=np.linalg.svd(centered,compute_uv=False)
    if s[0]<=1e-12 or s[-1]/s[0]<.025:
        return reject('degenerate_anchor_shape')
    # Arbitrary, repeatable relative units: anchor RMS radius of 100.
    radius=np.sqrt(np.mean(np.sum(centered**2,axis=1)))
    anchors={str(k):v.tolist() for k,v in zip(used,centered*100/radius)}
    if diagnostic is not None:diagnostic.update(reason='accepted',anchors=len(anchors),parallax_deg=angle)
    return anchors,angle,float(np.sqrt(np.mean(errors[good]**2)))


def bootstrap(views,stable_labels,neutral_indices,stable_extra_labels=None,max_error_px=2.):
    if not isinstance(views,list) or not 3<=len(views)<=48:
        raise ValueError('Provide 3–48 views')
    if not isinstance(stable_labels,list) or not 8<=len(stable_labels)<=64 or any(not isinstance(k,str) or not k or len(k)>64 for k in stable_labels) or len(set(stable_labels))!=len(stable_labels):
        raise ValueError('Choose 8–64 reviewed stable landmark labels')
    if type(max_error_px) not in (int,float) or not np.isfinite(max_error_px) or not .5<=max_error_px<=4:
        raise ValueError('Choose a 0.5–4 pixel threshold')
    labels=set(stable_labels)
    rows=[];intrinsics=[]
    for view in views:
        if not isinstance(view,dict):raise ValueError('Invalid view')
        obs=_points(view.get('observations'),2)
        K=np.asarray(view.get('intrinsics'),dtype=float)
        if K.shape!=(3,3) or not np.isfinite(K).all() or not np.allclose(K[2],[0,0,1]) or not np.allclose([K[0,1],K[1,0]],0) or not 0<K[0,0]<=20000 or not 0<K[1,1]<=20000:
            raise ValueError('Invalid undistorted camera intrinsics')
        if any(np.any(p<0) or np.any(p>8192) for p in obs.values()):
            raise ValueError('Landmarks outside supported pixel range')
        rows.append({k:p for k,p in obs.items() if k in labels});intrinsics.append(K)
    # Bounded search: use up to four well-observed reference views, spread
    # across the supplied set, each compared against every other view.
    ordered=sorted(range(len(rows)),key=lambda i:(-len(rows[i]),i))
    eligible=[i for i in ordered if len(rows[i])>=8]
    if len(eligible)<3:raise ValueError('Insufficient stable observations')
    spread=sorted(eligible[:max(4,len(eligible)//2)])
    refs={eligible[0],*([spread[i] for i in np.linspace(0,len(spread)-1,min(3,len(spread)),dtype=int)])}
    pairs=sorted({tuple(sorted((i,j))) for i in refs for j in eligible if i!=j})
    candidates=[];pair_diagnostics={}
    for i,j in pairs:
        keys=sorted(set(rows[i])&set(rows[j]))
        if len(keys)<8:
            pair_diagnostics['insufficient_shared_landmarks']=pair_diagnostics.get('insufficient_shared_landmarks',0)+1
            continue
        diagnostic={}
        try:
            seed=_seed(rows[i],rows[j],keys,intrinsics[i],intrinsics[j],max_error_px,diagnostic)
        except cv2.error:
            diagnostic['reason']='opencv_geometry_error';seed=None
        reason=diagnostic.get('reason','unknown')
        pair_diagnostics[reason]=pair_diagnostics.get(reason,0)+1
        if seed is not None:
            anchors,angle,rms=seed
            candidates.append((len(anchors),angle,-rms,i,j,anchors))
    if not candidates:
        counts=', '.join(f'{k}={v}' for k,v in sorted(pair_diagnostics.items()))
        raise ValueError('No nondegenerate stable anchor pair with sufficient parallax; pair outcomes: '+counts)
    best=None
    # Verify initialization against all photographs, not just its source pair.
    anchor_views=[{'intrinsics':v['intrinsics'],'observations':{k:p.tolist() for k,p in row.items()}} for v,row in zip(views,rows)]
    # Keep observations for sparse views valid for the canonical validator.
    for i,row in enumerate(anchor_views):
        if not row['observations']:row['observations']=views[i]['observations']
    for count,angle,neg_rms,i,j,anchors in sorted(candidates,key=lambda c:c[:3],reverse=True)[:5]:
        try:
            report=reconstruct(anchors,anchor_views,[],[],max_error_px)
        except (ValueError,cv2.error):
            continue
        accepted=[v for v in report['views'] if v['accepted']]
        if len(accepted)<max(3,int(np.ceil(.6*len(eligible)))):continue
        # At least one independent photograph must verify the seed.
        if not any(v['view'] not in (i,j) for v in accepted):continue
        score=(len(accepted),sum(len(v['anchor_inliers']) for v in accepted),-float(np.mean([v['rms_px'] for v in accepted])),angle)
        if best is None or score>best[0]:best=(score,anchors,i,j,angle)
    if best is None:raise ValueError('Anchor initialization failed independent view consensus')
    _,anchors,i,j,angle=best
    extra=sorted(labels|set(stable_extra_labels or []))
    result=reconstruct(anchors,views,neutral_indices,extra,max_error_px)
    result.update(method='stable_track_anchor_bootstrap_and_canonical_fusion',seed_views=[i,j],
                  seed_median_parallax_deg=angle,seed_pairs_considered=len(pairs),seed_pair_outcomes=pair_diagnostics,
                  scale_calibrated=False,coordinate_units='relative_anchor_rms_radius_100',
                  limitations='Requires reviewed stable 2D tracks and known undistorted intrinsics. Relative shape only; no metric scale, automatic visibility/expression classification, dense surface or raw-photo inference.')
    return result


def execute(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    return bootstrap(req.get('views'),req.get('stable_labels'),req.get('neutral_indices'),req.get('stable_extra_labels'),req.get('max_error_px',2.))
