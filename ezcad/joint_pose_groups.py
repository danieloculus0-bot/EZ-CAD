"""Reviewed articulated capture groups, with no automatic CAD articulation."""
import numpy as np
from .anatomical_features import CHAINS,_solve,_errors,_independent
from .joint_pose_normalize import fit_segment,apply_segment
from .region_pose_observability import qualify

SEGMENTS={}
for side,ids in (('left',(11,13,15,23,25,27)),('right',(12,14,16,24,26,28))):
    for name,a,b in zip(('upper_arm','forearm','thigh','shin'),(ids[0],ids[1],ids[3],ids[4]),(ids[1],ids[2],ids[4],ids[5])):
        SEGMENTS[side+'_'+name]=('b'+str(a),'b'+str(b))
for name,chain in CHAINS.items():
    if '_hand_' not in chain[0]:continue
    for i,(a,b) in enumerate(zip(chain,chain[1:])):
        SEGMENTS[name+'_'+str(i+1)]=(a,b)


def _triangulate(key,views,masks,span,tolerance):
    rows=[]
    for i,P,obs in views:
        if key not in obs:continue
        m=masks[i];h,w=m.shape
        uv=np.asarray(obs[key],float)
        if uv.shape!=(2,) or not np.isfinite(uv).all() or not (0<=uv[0]<w and 0<=uv[1]<h):
            raise ValueError('Invalid segment observation')
        x,y=np.clip(np.rint(uv).astype(int),[0,0],[w-1,h-1])
        if m[max(0,y-2):y+3,max(0,x-2):x+3].any():rows.append((i,P,uv))
    if len(rows)<3:raise ValueError('Three visible views required per segment landmark')
    p=_solve(rows)
    if p is None or not _independent(rows,p) or _errors(rows,p).max()>tolerance:
        raise ValueError('Segment landmark reprojection conflict')
    q=qualify(p,rows,span,tolerance)
    if not q['accepted']:raise ValueError('Segment landmark: '+q['reason'])
    return p,q


def evaluate(groups,anchors,canonical,projections,masks,tolerance=2.):
    if not isinstance(groups,list) or len(groups)>12:raise ValueError('Choose at most twelve articulated segment groups')
    receipts=[]
    for group in groups:
        record={'accepted':False}
        receipts.append(record)
        try:
            if not isinstance(group,dict) or group.get('same_local_shape_reviewed') is not True or group.get('same_scale_reviewed') is not True:
                raise ValueError('Confirm same local segment shape and coordinate scale')
            segment=group.get('segment');record['segment']=segment
            if segment not in SEGMENTS:raise ValueError('Unknown anatomical segment')
            endpoints=SEGMENTS[segment]
            a,b=[np.asarray(anchors[k],float) for k in endpoints]
            span=float(np.linalg.norm(b-a))
            if span<=1e-8:raise ValueError('Missing usable canonical segment')
            marker,holdout=group.get('orientation_marker'),group.get('holdout_marker')
            samples=group.get('sample_labels',[])
            if not isinstance(samples,list) or len(samples)>64:raise ValueError('Invalid segment samples')
            keys=[*endpoints,marker,holdout,*samples]
            if any(not isinstance(k,str) or not k or len(k)>80 for k in keys) or len(set(keys))!=len(keys):
                raise ValueError('Segment labels must be distinct')
            def parse(items,is_canonical):
                if not isinstance(items,list) or not 3<=len(items)<=12:raise ValueError('Require 3–12 calibrated segment views')
                rows=[];seen=set()
                for item in items:
                    i=item['view'];obs=item['observations']
                    if type(i) is not int or not 0<=i<len(masks) or i in seen or masks[i] is None:
                        raise ValueError('Invalid or repeated segment view')
                    if (i in canonical)!=is_canonical:raise ValueError('Do not mix canonical and alternate pose views')
                    P=np.asarray(projections[i] if is_canonical else item['projection'],float)
                    if P.shape!=(3,4) or not np.isfinite(P).all() or np.linalg.matrix_rank(P[:,:3])<3:
                        raise ValueError('Invalid calibrated segment projection')
                    if not isinstance(obs,dict) or not set(obs)<=set(keys):raise ValueError('Invalid segment observation labels')
                    seen.add(i);rows.append((i,P,obs))
                return rows
            cv=parse(group['canonical_views'],True);pv=parse(group['posed_views'],False)
            c={k:anchors[k] for k in endpoints};p={};evidence={}
            for k in (marker,holdout):
                c[k],evidence['canonical:'+k]=_triangulate(k,cv,masks,span,tolerance)
            for k in keys:
                p[k],evidence['posed:'+k]=_triangulate(k,pv,masks,span,tolerance)
            fit=fit_segment(c,p,endpoints,marker,holdout)
            normalized={};canonical_samples={}
            blend=group.get('surface_blend_reviewed',False)
            if type(blend) is not bool:raise ValueError('Invalid surface blend option')
            if blend and len(samples)<3:raise ValueError('Surface blend requires at least three reviewed samples per segment')
            axis=(b-a)/span
            for k in samples:
                q=apply_segment(fit,[p[k]])[0]
                axial=float((q-a)@axis);radial=float(np.linalg.norm(q-a-axis*axial))
                if not -.1*span<=axial<=1.1*span or radial>.5*span:
                    raise ValueError('Sample outside reviewed segment neighborhood')
                normalized[k]=q.tolist()
                if blend:
                    original,evidence['canonical:'+k]=_triangulate(k,cv,masks,span,tolerance)
                    if np.linalg.norm(original-q)>.03*span:
                        raise ValueError('Canonical and normalized surface samples disagree')
                    canonical_samples[k]=original.tolist()
            record.update(accepted=True,transform=fit,normalized_samples=normalized,observability=evidence,
                          canonical_surface_samples=canonical_samples,surface_blend_reviewed=blend)
        except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:record['reason']=str(exc)
    return {'segments':receipts,'canonical_landmarks_modified':False,'mesh_modified':False,
            'articulation_output':False,'physical_accuracy_verified':False}
