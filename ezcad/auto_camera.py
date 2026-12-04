"""Metadata-seeded and geometry-refined camera intrinsics for local reconstruction."""
import cv2
import numpy as np
from scipy.optimize import least_squares
from .canonical_photo_fusion import _points, reconstruct
from .anchor_bootstrap import bootstrap


def camera_hint(image):
    """35mm equivalent focal length is a prior, not a calibrated camera matrix."""
    exif=image.getexif()
    try:
        focal=float(exif.get(41989,0) or exif.get_ifd(34665).get(41989,0))
    except (TypeError,ValueError,ZeroDivisionError,KeyError):
        focal=0.
    w,h=image.size
    f=focal*np.hypot(w,h)/np.hypot(36,24)
    return {'dimensions':[w,h],'focal_px_prior':float(f) if np.isfinite(f) and 0<f<=20000 else None,
            'source':'exif_35mm_equivalent' if np.isfinite(f) and 0<f<=20000 else 'unknown',
            'calibrated':False}


def _K(f,w,h):
    return np.array([[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1.]])


def _fit_prior_pose(xyz,uv,dimensions,prior,tolerance):
    """Use a supplied focal prior only when independent holdouts support it.

    Sparse views cannot reliably estimate a new focal length. Preserve their
    surface coverage if a metadata-derived focal passes an independent pose
    test. Never infer a new focal from sparse observations.
    """
    if prior is None or not np.isfinite(prior) or not 20 <= prior <= 20000 or len(xyz)<8:
        return None
    w,h=dimensions
    K=_K(prior,w,h)
    test=np.arange(len(xyz))%5==0
    train=~test
    if train.sum()<6 or test.sum()<2:
        return None
    if np.linalg.matrix_rank(xyz[train]-xyz[train].mean(0),tol=1e-3)<3:
        return None
    try:
        ok,rv,tv,ids=cv2.solvePnPRansac(xyz[train],uv[train],K,None,
            iterationsCount=300,reprojectionError=float(tolerance),confidence=.999,flags=cv2.SOLVEPNP_EPNP)
        minimum=max(6,int(np.ceil(.75*train.sum())))
        if not ok or ids is None or len(ids)<minimum:
            return None
        idx=np.flatnonzero(train)[ids.ravel()]
        ok,rv,tv=cv2.solvePnP(xyz[idx],uv[idx],K,None,rv,tv,True,flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            return None
        depths=(xyz@cv2.Rodrigues(rv)[0].T+tv.ravel())[:,2]
        projected=cv2.projectPoints(xyz,rv,tv,K,None)[0].reshape(-1,2)
        err=np.linalg.norm(projected-uv,axis=1)
        keep=(depths>0)&(err<=tolerance)
        if keep[train].sum()<minimum or keep[test].sum()<max(2,int(np.ceil(.75*test.sum()))):
            return None
        return {'intrinsics':K.tolist(),'focal_px':float(prior),'inliers':int(keep.sum()),
                'held_out_inliers':int(keep[test].sum()),'held_out_count':int(test.sum()),
                'rms_px':float(np.sqrt(np.mean(err[keep]**2))),
                'focal_method':'metadata_prior_pose_consensus','calibrated':False}
    except (cv2.error,ValueError,OverflowError):
        return None


def fit_focal(anchors, observations, dimensions, prior=None, tolerance=2.):
    """Independent focal and pose fit, with a held-out stable landmark check."""
    a=_points(anchors,3);obs=_points(observations,2)
    keys=sorted(set(a)&set(obs))
    if len(keys)<8:return None
    xyz=np.array([a[k] for k in keys]);uv=np.array([obs[k] for k in keys])
    if len(keys)<12:
        return _fit_prior_pose(xyz,uv,dimensions,prior,tolerance)
    w,h=dimensions;size=max(w,h)
    train=np.arange(len(keys))%5!=0;test=~train
    s=np.linalg.svd(xyz[train]-xyz[train].mean(0),compute_uv=False)
    if s[0]<=1e-9 or s[-1]/s[0]<.04:return _fit_prior_pose(xyz,uv,dimensions,prior,tolerance)
    low=max(20,.25*size);high=min(20000,5*size)
    if low>=high:return None
    starts=[.5*size,.8*size,1.2*size,2*size,3.5*size]
    if prior is not None:starts.insert(0,prior)
    def residual(z,mask):
        f=np.exp(z[6])
        projected=cv2.projectPoints(xyz[mask],z[:3],z[3:6],_K(f,w,h),None)[0].reshape(-1,2)
        return (projected-uv[mask]).ravel()
    best=None
    for f in starts:
        if not low<f<high:continue
        try:
            ok,rv,tv,ids=cv2.solvePnPRansac(xyz[train],uv[train],_K(f,w,h),None,
                iterationsCount=200,reprojectionError=max(4.,2*tolerance),confidence=.995,flags=cv2.SOLVEPNP_EPNP)
            if not ok or ids is None or len(ids)<max(6,int(.6*train.sum())):continue
            seed=np.r_[rv.ravel(),tv.ravel(),np.log(f)]
            bounds=(np.r_[[-np.inf]*6,np.log(low)],np.r_[[np.inf]*6,np.log(high)])
            fit=least_squares(residual,seed,args=(train,),bounds=bounds,loss='soft_l1',f_scale=tolerance,max_nfev=100)
            z=fit.x
            # Refit only consistent training points; never fit the held-out points.
            training_errors=np.linalg.norm(residual(z,train).reshape(-1,2),axis=1)
            clean=train.copy();clean[train]=training_errors<=tolerance
            if clean.sum()<max(6,int(np.ceil(.75*train.sum()))):continue
            fit=least_squares(residual,z,args=(clean,),bounds=bounds,loss='soft_l1',f_scale=tolerance,max_nfev=100)
            z=fit.x;f=float(np.exp(z[6]))
            if not low*1.01<f<high*.99:continue
            depths=(xyz@cv2.Rodrigues(z[:3])[0].T+z[3:6])[:,2]
            err=np.linalg.norm(residual(z,np.ones(len(keys),bool)).reshape(-1,2),axis=1)
            keep=(err<=tolerance)&(depths>0)
            if keep[train].sum()<max(6,int(np.ceil(.75*train.sum()))) or keep[test].sum()<max(2,int(np.ceil(.75*test.sum()))):continue
            score=(int(keep.sum()),-float(np.mean(err[keep]**2)))
            if best is None or score>best[0]:
                best=(score,{'intrinsics':_K(f,w,h).tolist(),'focal_px':f,
                    'inliers':int(keep.sum()),'held_out_inliers':int(keep[test].sum()),
                    'held_out_count':int(test.sum()),'rms_px':float(np.sqrt(np.mean(err[keep]**2)))})
        except (cv2.error,ValueError,OverflowError):continue
    return _fit_prior_pose(xyz,uv,dimensions,prior,tolerance) if best is None else best[1]


def _shared_bootstrap(views,stable_labels,neutral_indices,stable_extra_labels,max_error_px):
    """One focal length for every view, from a robust bundle adjustment."""
    from .joint_camera import refine
    solution,reason=refine(views,stable_labels,max_error_px)
    if solution is None:return None,reason
    K=solution['intrinsics']
    calibrated=[{'intrinsics':K,'observations':v['observations']} for v in views]
    extra=sorted(set(stable_labels)|set(stable_extra_labels or []))
    try:
        result=reconstruct(solution['anchors'],calibrated,neutral_indices,extra,max_error_px)
    except (ValueError,cv2.error) as exc:
        return None,{'reason':f'canonical fusion rejected shared-focal cameras: {exc}'}
    posed={v['view'] for v in result['views'] if v['accepted']}
    reports=[]
    for i,v in enumerate(views):
        r=solution['view_reports'].get(i,{'accepted':False,'inliers':0,'held_out_inliers':0,'held_out_count':0,'rms_px':None})
        accepted=bool(r['accepted'] and i in posed)
        row={'view':i,'accepted':accepted,'prior_px':v.get('focal_px_prior'),'intrinsics':K,'focal_px':solution['focal_px'],
             'focal_std_px':solution['focal_std_px'],'focal_method':'shared_intrinsics_bundle_adjustment','calibrated':False,
             **{k:r.get(k) for k in ('inliers','held_out_inliers','held_out_count','held_out_median_px','held_out_limit_px','rms_px')}}
        if not accepted:row['reason']='held-out reprojection failed' if not r['accepted'] else 'canonical pose consensus failed'
        reports.append(row)
    return {**result,'camera_estimates':reports,'camera_model':'shared_intrinsics',
            'shared_focal':{k:solution[k] for k in ('focal_px','focal_std_px','residual_rms_px','noise_sigma_px','hypotheses','distinct_adjusted_focals_px')}},None


def auto_bootstrap(views,stable_labels,neutral_indices,stable_extra_labels=None,max_error_px=2.,shared_focal='auto'):
    if not isinstance(views,list) or not 3<=len(views)<=48:raise ValueError('Provide 3–48 views')
    if shared_focal not in ('auto',True,False):raise ValueError('shared_focal must be auto, true or false')
    hints=[]
    for v in views:
        if not isinstance(v,dict):raise ValueError('Invalid view')
        dims=v.get('dimensions')
        if not isinstance(dims,list) or len(dims)!=2 or any(type(n) is not int or not 32<=n<=8192 for n in dims):
            raise ValueError('Provide original observation image dimensions')
        prior=v.get('focal_px_prior')
        if prior is not None and (type(prior) not in (int,float) or not np.isfinite(prior) or not 20<=prior<=20000):
            raise ValueError('Invalid focal prior')
        hints.append(prior)
    if not isinstance(neutral_indices,list) or any(type(i) is not int or not 0<=i<len(views) for i in neutral_indices) or len(set(neutral_indices))!=len(neutral_indices):
        raise ValueError('Invalid neutral indices')
    fallback=None
    if shared_focal is not False:
        shared,why=_shared_bootstrap(views,stable_labels,neutral_indices,stable_extra_labels,max_error_px)
        if shared is not None and sum(v['accepted'] for v in shared['views'])>=max(3,int(np.ceil(.6*len(views)))):
            shared.update(method='shared_intrinsics_bundle_adjustment_and_canonical_fusion',seed_fov_ratio=None,
                scale_calibrated=False,intrinsics_calibrated=False,coordinate_units='relative_anchor_rms_radius_100',
                limitations='One focal length estimated jointly for all views (same camera and zoom assumed), centered principal point, zero distortion, reviewed stable and neutral observations. Low reprojection error does not prove unique 3D shape. No metric scale or dense mesh.')
            return shared
        if shared_focal is True:
            raise ValueError('Shared-focal camera estimation failed: '+(why if isinstance(why,str) else why.get('reason','no consensus')))
        fallback=why if isinstance(why,str) else (why or {}).get('reason','shared views not accepted')
    known=[i for i,f in enumerate(hints) if f is not None]
    # Prefer metadata seeds. Without metadata, try bounded common FOV hypotheses;
    # this is approximate self-initialization, not proof of unique calibration.
    hypotheses=[(known,None)] if len(known)>=3 else []
    hypotheses.extend((list(range(len(views))),ratio) for ratio in (.8,1.2,1.8))
    best=None;initialization_failures=[]
    for ids,ratio in hypotheses:
        rows=[]
        for i in ids:
            v=views[i];w,h=v['dimensions'];f=hints[i] if hints[i] is not None else ratio*max(w,h)
            rows.append({'intrinsics':_K(f,w,h).tolist(),'observations':v['observations']})
        try:
            # Only stable geometry is needed for initialization.
            seed=bootstrap(rows,stable_labels,[],[],max_error_px)
        except (ValueError,cv2.error) as exc:
            initialization_failures.append(str(exc).splitlines()[0][:400]);continue
        anchors={**seed['fixed_anchors'],**{k:p['xyz'] for k,p in seed['landmarks'].items() if k in stable_labels}}
        calibrated=[];reports=[];accepted=[]
        for i,v in enumerate(views):
            fitted=fit_focal(anchors,v['observations'],v['dimensions'],hints[i],max_error_px)
            if fitted is None:
                reports.append({'view':i,'accepted':False,'reason':'focal/pose holdout consensus failed'})
                continue
            accepted.append(i)
            calibrated.append({'intrinsics':fitted['intrinsics'],'observations':v['observations']})
            reports.append({'view':i,'accepted':True,'prior_px':hints[i],**fitted})
        if len(accepted)<max(3,int(np.ceil(.6*len(views)))):
            initialization_failures.append(f'Independent focal/pose consensus: {len(accepted)}/{len(views)} views accepted');continue
        score=(len(accepted),sum(v['inliers'] for v in reports if v['accepted']),-float(np.mean([v['rms_px'] for v in reports if v['accepted']])))
        if best is None or score>best[0]:best=(score,anchors,calibrated,reports,accepted,ratio)
        if ratio is None and len(accepted)==len(views):break
    if best is None:
        details='; '.join(sorted(set(initialization_failures)))
        raise ValueError('Automatic focal initialization failed geometric consensus'+(': '+details if details else ''))
    _,anchors,calibrated,reports,accepted,ratio=best
    if not isinstance(neutral_indices,list) or any(type(i) is not int or not 0<=i<len(views) for i in neutral_indices) or len(set(neutral_indices))!=len(neutral_indices):
        raise ValueError('Invalid neutral indices')
    extra=sorted(set(stable_labels)|set(stable_extra_labels or []))
    result=reconstruct(anchors,calibrated,[j for j,i in enumerate(accepted) if i in neutral_indices],extra,max_error_px)
    for v in result['views']:v['view']=accepted[v['view']]
    for p in result['landmarks'].values():
        for k in ('inlier_views','eligible_views'):p[k]=[accepted[j] for j in p[k]]
    result.update(method='estimated_intrinsics_and_canonical_fusion',camera_estimates=reports,camera_model='per_view',shared_focal_fallback=fallback,
        seed_fov_ratio=ratio,scale_calibrated=False,intrinsics_calibrated=False,
        coordinate_units='relative_anchor_rms_radius_100',
        limitations='Estimated focal lengths, centered principal points, zero distortion, reviewed stable and neutral observations. Low reprojection error does not prove unique 3D shape. No metric scale or dense mesh.')
    return result


def execute(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    return auto_bootstrap(req.get('views'),req.get('stable_labels'),req.get('neutral_indices'),req.get('stable_extra_labels'),req.get('max_error_px',2.),req.get('shared_focal','auto'))
