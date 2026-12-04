"""Detect incompatible mobile facial observations without changing identity.

A geometric consistency check relative to the user-selected surface views,
not an expression classifier or an inference of neutral facial anatomy.
"""
import numpy as np
from .canonical_photo_fusion import _triangulate, _project

REGIONS={
    'mouth':('13','14','61','291','78','308','81','311','82','312','87','317'),
    'left_eyelid':('159','145','160','144','158','153'),
    'right_eyelid':('386','374','385','380','387','373'),
}


def assess(observations, projections, neutral, reference_ids, stable, tolerance_px=2.):
    if type(tolerance_px) not in (int,float) or not np.isfinite(tolerance_px) or not .5<=tolerance_px<=4:
        raise ValueError('Invalid expression reprojection tolerance')
    stable=set(stable)
    accepted=[i for i in neutral if i in projections]
    references=[i for i in reference_ids if i in accepted][:12]
    reports=[];rejected=[]
    for i in accepted:
        obs=observations[i];P=np.asarray(projections[i],float)
        anchors=np.array([obs[k] for k in sorted(stable&set(obs))],dtype=float)
        if len(anchors)<6 or anchors.shape[1:]!=(2,) or not np.isfinite(anchors).all():
            reports.append({'view':i,'status':'insufficient_evidence','regions':{}});continue
        span=float(np.linalg.norm(np.ptp(anchors,axis=0)))
        cutoff=max(3*tolerance_px,.04*span)
        regions={}
        for name,labels in REGIONS.items():
            errors=[]
            for k in labels:
                if k in stable or k not in obs:continue
                q=np.asarray(obs[k],float)
                if q.shape!=(2,) or not np.isfinite(q).all():continue
                items=[]
                for j in references:
                    if j==i or k not in observations[j]:continue
                    uv=np.asarray(observations[j][k],float)
                    if uv.shape==(2,) and np.isfinite(uv).all():
                        items.append((j,np.asarray(projections[j],float),uv))
                if len(items)<3:continue
                point=_triangulate(items,tolerance_px)
                if point is None:continue
                pred,depth=_project(P,np.asarray(point['xyz']))
                if depth>0:errors.append(float(np.linalg.norm(pred-q)))
            if len(errors)>=4:
                count=sum(e>cutoff for e in errors)
                regions[name]={'tested':len(errors),'inconsistent':count,'median_error_px':float(np.median(errors)),
                               'incompatible':count>=max(3,int(np.ceil(.6*len(errors))))}
        bad=any(v['incompatible'] for v in regions.values())
        reports.append({'view':i,'status':'incompatible' if bad else 'consistent' if regions else 'insufficient_evidence',
                        'threshold_px':cutoff,'regions':regions})
        if bad:rejected.append(i)
    # Fail closed when no clear minority exists. A majority expression is not
    # necessarily neutral, and no consensus check may invent a reference face.
    if rejected and (len(rejected)>(len(accepted)-1)//3 or len(accepted)-len(rejected)<3):
        raise ValueError('Selected surface views have incompatible facial observations; select a consistent expression set')
    return {'method':'leave_one_view_out_mobile_landmark_consensus','rejected_surface_views':rejected,
            'reference_views':references,'views':reports,'neutral_expression_verified':False,
            'limitations':'Geometric inconsistency may reflect expression, occlusion, detector error or camera error. Unscored views are not validated. Only selected surface views form the reference.'}
