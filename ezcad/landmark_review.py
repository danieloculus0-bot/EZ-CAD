"""Transient, photo-bound review of 2D landmarks. No image or review persistence."""
import numpy as np


def labels(scope):
    from .body_observations import LABELS as body
    from .anatomical_features import LABELS as fine
    if scope not in ('head','body'):raise ValueError('Choose head or body landmarks')
    coarse=list(body) if scope=='body' else [str(i) for i in range(478)]
    return coarse,sorted(fine)


def checked_points(points,allowed,w,h):
    if not isinstance(points,dict) or len(points)>len(allowed) or not set(points)<=set(allowed):
        raise ValueError('Unknown or excessive landmark labels')
    out={}
    for k,p in points.items():
        if not isinstance(p,(list,tuple)) or len(p)!=2 or any(type(x) not in (int,float) for x in p):
            raise ValueError('Invalid landmark coordinate')
        a=np.asarray(p,float)
        if not np.isfinite(a).all() or not (0<=a[0]<w and 0<=a[1]<h):
            raise ValueError('Landmark outside original photo')
        out[k]=a.tolist()
    return out


def validate(review,rows,scope):
    coarse,fine=labels(scope)
    if not isinstance(review,dict) or set(review)!={'schema','scope','views'} or review['schema']!=1 or review['scope']!=scope:
        raise ValueError('Invalid landmark review schema or scope')
    views=review['views']
    if not isinstance(views,list) or len(views)!=len(rows):
        raise ValueError('Review must correspond to every photo')
    observations=[];details=[]
    for v,row in zip(views,rows):
        if not isinstance(v,dict) or set(v)!={'source_sha256','coarse','detail'} or v['source_sha256']!=row['sha256']:
            raise ValueError('Landmark review photo identity mismatch')
        h,w=row['gray'].shape
        observations.append(checked_points(v['coarse'],coarse,w,h))
        details.append(checked_points(v['detail'],fine,w,h))
    return observations,details


def execute(req):
    from .human_generate import _load
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated landmark observations')
    scope=req.get('scope','head');coarse_labels,fine_labels=labels(scope)
    photos=req.get('images');rows=_load(photos,None)
    coarse=[{} for _ in rows];detail=[{} for _ in rows];diagnostics={}
    # Manual-only mode supports a capture even if the optional detector models
    # are unavailable. Generation still requires the existing camera/mask gates.
    manual=req.get('manual_only',False)
    if type(manual) is not bool:raise ValueError('Invalid manual mode')
    if not manual:
        try:
            if scope=='body':
                from .body_observations import detect
            else:
                from .face_observations import detect
            detected=detect({'images':photos,'allow_estimate':True})['views']
            for i,(row,d) in enumerate(zip(rows,detected)):
                if row['sha256']!=d['source_sha256']:raise ValueError('Detector photo identity mismatch')
                h,w=row['gray'].shape
                coarse[i]=checked_points({k:p for k,p in d['candidates'].items() if k in coarse_labels},coarse_labels,w,h)
            diagnostics['coarse']='automatic_candidates'
        except (ValueError,RuntimeError,ImportError,OSError) as exc:
            diagnostics['coarse']='manual_available: '+str(exc)[:300]
        try:
            from .fine_feature_observations import detect as fine_detect,face_points
            if scope=='head' and any(coarse):
                detail=[face_points(p) for p in coarse]
            else:
                detail,_=fine_detect(photos,coarse,list(range(len(rows))))
            for i,row in enumerate(rows):
                h,w=row['gray'].shape;detail[i]=checked_points(detail[i],fine_labels,w,h)
            diagnostics['detail']='automatic_candidates'
        except (ValueError,RuntimeError,ImportError,OSError) as exc:
            diagnostics['detail']='manual_available: '+str(exc)[:300]
    review={'schema':1,'scope':scope,'views':[{'source_sha256':r['sha256'],'coarse':c,'detail':d}
        for r,c,d in zip(rows,coarse,detail)]}
    validate(review,rows,scope)
    return {'review':review,'coarse_labels':coarse_labels,'detail_labels':fine_labels,
        'dimensions':[[r['gray'].shape[1],r['gray'].shape[0]] for r in rows],
        'diagnostics':diagnostics,'visibility_verified':False,'saved':False}
