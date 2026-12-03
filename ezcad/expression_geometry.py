"""Separate rigid head motion and observed expression changes, without a face template."""
import numpy as np
from itertools import combinations


def fuse(captures, stable_labels, neutral_indices, tolerance_mm=1.):
    if not isinstance(captures,list) or not 3<=len(captures)<=12:
        raise ValueError('Require 3–12 separately reconstructed expression captures')
    if not isinstance(stable_labels,list) or not 4<=len(stable_labels)<=16 or any(not isinstance(k,str) or not k or len(k)>64 for k in stable_labels) or len(set(stable_labels))!=len(stable_labels):
        raise ValueError('Choose 4–16 distinct stable alignment landmarks')
    if not isinstance(neutral_indices,list) or not neutral_indices or any(type(i) is not int or not 0<=i<len(captures) for i in neutral_indices) or len(set(neutral_indices))!=len(neutral_indices):
        raise ValueError('Explicitly select one or more reviewed neutral captures')
    if type(tolerance_mm) not in (int,float) or not np.isfinite(tolerance_mm) or not .1<=tolerance_mm<=5:
        raise ValueError('Choose 0.1–5 mm agreement tolerance')
    points=[]
    for c in captures:
        if not isinstance(c,dict) or not 4<=len(c)<=512:raise ValueError('Invalid capture landmarks')
        row={}
        for k,p in c.items():
            p=np.asarray(p,dtype=float)
            if not isinstance(k,str) or not k or len(k)>64 or p.shape!=(3,) or not np.isfinite(p).all() or np.max(abs(p))>1e6:
                raise ValueError('Invalid metric landmark')
            row[k]=p
        points.append(row)
    ref=points[neutral_indices[0]]
    if not set(stable_labels)<=set(ref):raise ValueError('Reference neutral capture lacks stable landmarks')
    def rigid(a,b):
        ac,bc=a.mean(axis=0),b.mean(axis=0)
        x,y=a-ac,b-bc
        if min(np.linalg.svd(x,compute_uv=False)[1],np.linalg.svd(y,compute_uv=False)[1])<1e-3:return None
        u,_,vt=np.linalg.svd(x.T@y);R=vt.T@u.T
        if np.linalg.det(R)<0:vt[-1]*=-1;R=vt.T@u.T
        return R,bc-R@ac
    aligned={};reports=[]
    for i,row in enumerate(points):
        keys=[k for k in stable_labels if k in row]
        if len(keys)<4:
            reports.append({'capture':i,'accepted':False,'reason':'insufficient stable landmarks'});continue
        a=np.array([row[k] for k in keys]);b=np.array([ref[k] for k in keys]);minimum=max(4,int(np.ceil(.75*len(stable_labels))))
        best=None;best_key=(-1,-np.inf)
        for seed in combinations(range(len(keys)),3):
            pose=rigid(a[list(seed)],b[list(seed)])
            if pose is None:continue
            R,t=pose;err=np.linalg.norm(a@R.T+t-b,axis=1);keep=err<=tolerance_mm
            score=(int(keep.sum()),-float(np.sum(err[keep]**2)))
            if score>best_key:best_key=score;best=keep
        if best is None or best.sum()<minimum:
            reports.append({'capture':i,'accepted':False,'reason':'stable anchor consensus failed'});continue
        pose=rigid(a[best],b[best])
        if pose is None:
            reports.append({'capture':i,'accepted':False,'reason':'degenerate stable geometry'});continue
        R,t=pose;err=np.linalg.norm(a@R.T+t-b,axis=1);keep=err<=tolerance_mm
        if keep.sum()<minimum:
            reports.append({'capture':i,'accepted':False,'reason':'refined anchor consensus failed'});continue
        aligned[i]={k:R@p+t for k,p in row.items()}
        reports.append({'capture':i,'accepted':True,'stable_inliers':[k for k,ok in zip(keys,keep) if ok],
            'stable_rms_mm':float(np.sqrt(np.mean(err[keep]**2))),'rotation':R.tolist(),'translation_mm':t.tolist()})
    if neutral_indices[0] not in aligned or len(aligned)<3 or not set(neutral_indices)<=set(aligned):
        raise ValueError('Insufficient consistent captures or rejected neutral capture')
    result={};excluded={}
    for k in sorted(set().union(*(row.keys() for row in aligned.values()))):
        neutral=[(i,aligned[i][k]) for i in neutral_indices if k in aligned[i]]
        if not neutral:
            excluded[k]='no reviewed neutral observation';continue
        base=np.median([p for _,p in neutral],axis=0)
        if max(np.linalg.norm(p-base) for _,p in neutral)>tolerance_mm:
            excluded[k]='neutral observations disagree';continue
        agreeing=[];motion=[]
        for i,row in aligned.items():
            if k not in row:continue
            d=float(np.linalg.norm(row[k]-base));motion.append(d)
            if d<=tolerance_mm:agreeing.append((i,row[k]))
        # Never average expressive observations into mobile anatomy. Stable anchors
        # may borrow additional evidence only if it agrees with the neutral base.
        fused=agreeing if k in stable_labels else neutral
        if k in stable_labels and len(fused)<3:
            excluded[k]='stable landmark lacks cross-capture agreement';continue
        xyz=np.median([p for _,p in fused],axis=0)
        result[k]={'xyz_mm':xyz.tolist(),'neutral_views':[i for i,_ in neutral],
            'fused_captures':[i for i,_ in fused],'max_expression_displacement_mm':max(motion),
            'expression_variable':max(motion)>tolerance_mm}
    return {'method':'neutral_anchored_rigid_expression_separation','landmarks':result,'excluded':excluded,
        'captures':reports,'neutral_reference':neutral_indices[0],'neutral_indices':neutral_indices,
        'physical_accuracy_verified':False,'estimated':True,
        'limitations':'Requires reviewed neutral captures, stable corresponding landmarks and calibrated metric observations. No neutral anatomy inferred where missing; no template, reflection or scale fit.'}


def execute(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    from .human_geometry import triangulate
    groups=req.get('captures')
    if not isinstance(groups,list) or not 3<=len(groups)<=12 or any(not isinstance(g,dict) or not isinstance(g.get('cameras'),list) for g in groups):
        raise ValueError('Require 3–12 separately calibrated expression capture groups')
    if sum(len(g['cameras']) for g in groups)>48:raise ValueError('Capture exceeds 48-view budget')
    reconstructed=[]
    for g in groups:
        r=triangulate(g['cameras'],g.get('observations'),req.get('max_error_px',2.))
        reconstructed.append({k:v['xyz_mm'] for k,v in r['landmarks'].items()})
    return fuse(reconstructed,req.get('stable_labels'),req.get('neutral_indices'),req.get('tolerance_mm',1.))
