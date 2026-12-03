"""Canonical landmark fusion for independently posed photos.

Uses supplied subject-specific stable 3D anchors, reviewed 2D observations and
known undistorted intrinsics. No generic face geometry or identity matching.
"""
import cv2
import numpy as np
from itertools import combinations
from scipy.optimize import least_squares


def _points(row, dim):
    if not isinstance(row, dict) or not 1 <= len(row) <= 512:
        raise ValueError('Invalid landmark dictionary')
    out = {}
    for k, p in row.items():
        p = np.asarray(p, dtype=float)
        if not isinstance(k, str) or not k or len(k) > 64 or p.shape != (dim,) or not np.isfinite(p).all() or np.max(abs(p)) > 1e6:
            raise ValueError('Invalid landmark coordinate')
        out[k] = p
    return out


def _project(P, x):
    q = P[:, :3] @ x + P[:, 3]
    return q[:2] / np.maximum(q[2], 1e-9), q[2]


def _triangulate(items, tolerance):
    # Batch all two-view hypotheses; score every hypothesis against all views.
    P = np.array([p for _, p, _ in items])
    uv = np.array([q for _, _, q in items])
    rows = uv[:, :, None] * P[:, 2:3, :] - P[:, :2, :]
    rows /= np.maximum(np.linalg.norm(rows[:, :, :3], axis=2, keepdims=True), 1e-12)
    pairs = np.array(list(combinations(range(len(items)), 2)))
    A = rows[pairs].reshape(-1, 4, 4)
    _, _, vh = np.linalg.svd(A)
    h = vh[:, -1]
    good = abs(h[:, 3]) > 1e-10
    if not good.any():
        return None
    x = h[good, :3] / h[good, 3:4]
    x = x[np.isfinite(x).all(axis=1) & (np.max(abs(x), axis=1) <= 1e6)]
    if not len(x):
        return None
    projected = np.einsum('vij,hj->hvi', P[:, :, :3], x) + P[None, :, :, 3]
    z = projected[:, :, 2]
    errors = np.linalg.norm(projected[:, :, :2] / np.maximum(z[:, :, None], 1e-9) - uv, axis=2)
    mask = (z > 0) & (errors <= tolerance)
    counts = mask.sum(axis=1)
    scores = np.sum(np.where(mask, errors**2, 0), axis=1)
    best = np.lexsort((scores, -counts))[0]
    minimum = max(3, int(np.ceil(2*len(items)/3)))
    if counts[best] < minimum:
        return None
    keep = mask[best]
    def residual(v):
        return np.concatenate([_project(p, v)[0]-q for p,q in zip(P[keep],uv[keep])])
    fit = least_squares(residual, x[best], loss='soft_l1', f_scale=tolerance, max_nfev=50)
    v = fit.x
    if not np.isfinite(v).all() or np.max(abs(v)) > 1e6:
        return None
    predictions = [_project(p, v) for p in P]
    errors = np.array([np.linalg.norm(p-q) for (p,_),q in zip(predictions,uv)])
    keep = (errors <= tolerance) & np.array([z > 0 for _,z in predictions])
    if keep.sum() < minimum:
        return None
    centers = np.array([-np.linalg.solve(p[:,:3],p[:,3]) for p in P[keep]])
    directions = v-centers
    norms = np.linalg.norm(directions,axis=1)
    if np.any(norms < 1e-9):
        return None
    directions /= norms[:,None]
    angle = float(np.degrees(np.arccos(np.clip(np.min(abs(directions@directions.T)),0,1))))
    if angle < 3:
        return None
    return {'xyz':v.tolist(),'inlier_views':[i for (i,_,_),ok in zip(items,keep) if ok],
            'rms_px':float(np.sqrt(np.mean(errors[keep]**2))), 'parallax_deg':angle}


def reconstruct(anchors, views, neutral_indices, stable_extra_labels=None, max_error_px=2.):
    if not isinstance(anchors,dict) or not 6 <= len(anchors) <= 64:
        raise ValueError('Provide 6–64 subject-specific stable 3D anchors')
    if not isinstance(views,list) or not 3 <= len(views) <= 48:
        raise ValueError('Provide 3–48 independently posed photographs')
    if not isinstance(neutral_indices,list) or any(type(i) is not int or not 0 <= i < len(views) for i in neutral_indices) or len(set(neutral_indices)) != len(neutral_indices):
        raise ValueError('Invalid reviewed neutral view indices')
    stable_extra_labels = [] if stable_extra_labels is None else stable_extra_labels
    if not isinstance(stable_extra_labels,list) or len(stable_extra_labels)>512 or any(not isinstance(k,str) or not k or len(k)>64 for k in stable_extra_labels):
        raise ValueError('Invalid stable extra labels')
    if type(max_error_px) not in (int,float) or not np.isfinite(max_error_px) or not .5 <= max_error_px <= 4:
        raise ValueError('Choose a 0.5–4 pixel threshold')
    fixed = _points(anchors,3)
    reports, tracks = [], {}
    for i,view in enumerate(views):
        if not isinstance(view,dict):
            raise ValueError('Invalid view')
        K = np.asarray(view.get('intrinsics'),dtype=float)
        obs = _points(view.get('observations'),2)
        if K.shape != (3,3) or not np.isfinite(K).all() or not np.allclose(K[2],[0,0,1]) or not np.allclose([K[0,1],K[1,0]],0) or not 0 < K[0,0] <= 20000 or not 0 < K[1,1] <= 20000:
            raise ValueError('Invalid undistorted camera intrinsics')
        if any(np.any(p<0) or np.any(p>8192) for p in obs.values()):
            raise ValueError('Landmarks outside supported pixel range')
        keys = sorted(set(fixed)&set(obs))
        report = {'view':i,'accepted':False}
        reports.append(report)
        if len(keys)<6:
            report['reason']='insufficient visible anchors'
            continue
        a = np.array([fixed[k] for k in keys])
        q = np.array([obs[k] for k in keys])
        if np.linalg.matrix_rank(a-a.mean(0),tol=1e-3)<3:
            report['reason']='degenerate anchor geometry'
            continue
        ok,rv,tv,inliers = cv2.solvePnPRansac(a,q,K,None,iterationsCount=300,reprojectionError=float(max_error_px),confidence=.999,flags=cv2.SOLVEPNP_EPNP)
        minimum = max(6,int(np.ceil(.75*len(keys))))
        if not ok or inliers is None or len(inliers)<minimum:
            report['reason']='pose consensus failed'
            continue
        keep = inliers.ravel()
        ok,rv,tv = cv2.solvePnP(a[keep],q[keep],K,None,rv,tv,True,flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            report['reason']='pose refinement failed'
            continue
        R = cv2.Rodrigues(rv)[0]
        t = tv.ravel()
        P = K@np.column_stack([R,t])
        pred = [_project(P,p) for p in a]
        error = np.linalg.norm(np.array([v for v,_ in pred])-q,axis=1)
        keep = (error<=max_error_px)&np.array([z>0 for _,z in pred])
        if keep.sum()<minimum:
            report['reason']='refined pose consensus failed'
            continue
        report.update(accepted=True,anchor_inliers=[k for k,v in zip(keys,keep) if v],rms_px=float(np.sqrt(np.mean(error[keep]**2))),projection=P.tolist())
        for k,p in obs.items():
            if k not in fixed:
                tracks.setdefault(k,[]).append((i,P,p))
        if len(tracks)>512:
            raise ValueError('Too many distinct reconstruction tracks')
    if sum(r['accepted'] for r in reports)<3:
        raise ValueError('Fewer than three photographs have consistent poses')
    stable=set(stable_extra_labels)
    neutral=set(neutral_indices)
    landmarks, rejected = {}, {}
    for k,items in sorted(tracks.items()):
        eligible = [row for row in items if k in stable or row[0] in neutral]
        if len(eligible)<3:
            rejected[k]='insufficient expression-compatible observations'
            continue
        point = _triangulate(eligible,max_error_px)
        if point is None:
            rejected[k]='insufficient geometric consensus or parallax'
            continue
        point['eligible_views']=[i for i,_,_ in eligible]
        point['expression_policy']='stable' if k in stable else 'reviewed_neutral_only'
        landmarks[k]=point
    return {'method':'independent_pose_canonical_landmark_fusion','views':reports,'landmarks':landmarks,
            'rejected':rejected,'fixed_anchors':{k:p.tolist() for k,p in fixed.items()},
            'estimated':True,'physical_accuracy_verified':False,
            'limitations':'Requires subject-specific 3D anchors, known intrinsics and reviewed observations. No raw photo detection, unknown camera calibration, dense surface, or inferred neutral expression.'}


def execute(req):
    if req.get('allow_estimate') is not True:
        raise ValueError('Confirm estimated geometry')
    return reconstruct(req.get('anchors'),req.get('views'),req.get('neutral_indices'),req.get('stable_extra_labels'),req.get('max_error_px',2.))
