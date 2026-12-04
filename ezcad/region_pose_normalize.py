"""Rigid-region normalization of alternate-pose detail photographs.

Effective region cameras map canonical coordinates directly into a photograph.
No global pose, skinning, joint motion, or full-image silhouette is inferred.
"""
import cv2
import numpy as np
from .anatomical_features import REGION_LABELS,CHAINS,reconstruct
from .detail_auto_register import match,estimate_intrinsics
from .detail_closeup import register

GROUPS={
    'head':tuple(k for name,keys in REGION_LABELS.items()
                 if not ('hand' in name or 'foot' in name) for k in keys),
    'left_hand':REGION_LABELS['left_hand_detail'],
    'right_hand':REGION_LABELS['right_hand_detail'],
    'left_foot':REGION_LABELS['left_foot_detail'],
    'right_foot':REGION_LABELS['right_foot_detail']}
COARSE={'head':('b0','b7','b8'),'left_hand':('b15','b17','b19','b21'),
        'right_hand':('b16','b18','b20','b22'),'left_foot':('b27','b29','b31'),
        'right_foot':('b28','b30','b32')}


def region_camera(group,anchors,coarse,detail,mask,prior,tolerance):
    if group not in GROUPS:raise ValueError('Unknown rigid anatomical region')
    allowed=set(GROUPS[group])|set(COARSE[group])
    # Facial expression changes can move lips, jaw and eyelids. Avoid using
    # these as registration anchors; head pose alone does not correct them.
    if group=='head':
        allowed={k for k in allowed if not ('mouth' in k or 'jaw' in k or
                 k.endswith(('_upper','_lower')))}
    obs=match({k:v for k,v in anchors.items() if k in allowed},coarse,detail,mask)
    if len(obs)<8:raise ValueError('Insufficient rigid region correspondences')
    K,method=estimate_intrinsics(anchors,obs,mask.shape,prior,tolerance)
    P,receipt=register({'same_pose_reviewed':True,'intrinsics':K.tolist(),
                        'registration_points':obs},anchors,mask,tolerance)
    receipt.update(region=group,focal_method=method,region_projection=P.tolist(),
                   global_camera_modified=False,rigid_shape_assumed=True,
                   expression_or_digit_articulation_normalized=False)
    return P,set(obs),receipt


def fuse_regions(initial,observations,coarse,projections,masks,canonical,extras,
                 base_anchors,priors,extent,tolerance=2.):
    # Fit all regional cameras to the original baseline only. Do not allow
    # previously inferred points to bootstrap further pose estimates.
    anchors={**base_anchors,**initial['landmarks']}
    points=dict(initial['landmarks']);evidence=dict(initial['evidence'])
    receipts={};added=[];rejected={}
    for group,labels in GROUPS.items():
        keys=set(labels)
        canonical_rows=[{k:v for k,v in row.items() if k in keys} for row in observations]
        cameras={i:projections[i] for i in canonical if i in projections}
        ids=list(cameras);accepted=[]
        for i in extras:
            row={'accepted':False,'region':group};receipts.setdefault(i,{})[group]=row
            if masks[i] is None:
                row['reason']='missing_subject_mask';continue
            try:
                P,used,record=region_camera(group,anchors,coarse[i],observations[i],
                                             masks[i],priors[i],tolerance)
                fresh={k:v for k,v in canonical_rows[i].items() if k not in used and k not in anchors}
                if group=='head':
                    # Rigid head rotation is supported, not expression changes.
                    fresh={k:v for k,v in fresh.items() if not ('mouth' in k or 'jaw' in k or
                           k.endswith(('_upper','_lower')))}
                if not fresh:
                    row.update(record);row.update(accepted=False,reason='no_unused_detail_observations');continue
                canonical_rows[i]=fresh;cameras[i]=P;ids.append(i);accepted.append(i)
                row.update(record);row['fresh_feature_count']=len(fresh)
            except (ValueError,TypeError,KeyError,np.linalg.LinAlgError,cv2.error) as exc:
                row['reason']=str(exc)
        if not accepted:continue
        result=reconstruct(canonical_rows,cameras,masks,ids,extent,tolerance)
        region_anchor=np.asarray([anchors[k] for k in keys if k in anchors],float)
        if len(region_anchor)<2:continue
        lo=region_anchor.min(0);hi=region_anchor.max(0)
        span=float(np.linalg.norm(hi-lo))
        margin=max(.01*extent,.35*span)
        from .region_pose_observability import qualify
        for k,p in result['landmarks'].items():
            if k in anchors or k in points or k not in keys:continue
            info=result['evidence'][k]
            # Require actual new photographic contribution, and reject
            # implausibly distant triangulated points.
            if not set(info['views'])&set(accepted) or np.any(np.asarray(p)<lo-margin) or np.any(np.asarray(p)>hi+margin):continue
            observed=[(i,cameras[i],np.asarray(canonical_rows[i][k],float))
                      for i in info['views'] if i in cameras and k in canonical_rows[i]]
            qualification=qualify(p,observed,span,tolerance)
            if not qualification['accepted']:
                rejected[k]={'region':group,**qualification};continue
            points[k]=p;evidence[k]={**info,'pose_normalized_region':group,
                                    'local_observability':qualification,
                                    'alternate_pose_views':sorted(set(info['views'])&set(accepted))}
            added.append(k)
    chains={}
    for name,labels in CHAINS.items():
        present=[k for k in labels if k in points];edges=[]
        for a,b in zip(labels,labels[1:]):
            if a in points and b in points:
                d=float(np.linalg.norm(np.asarray(points[a])-points[b]))
                if d>extent*1e-6:edges.append({'from':a,'to':b,'relative_length':d})
        chains[name]={'status':'complete_landmark_chain' if len(edges)==len(labels)-1 else 'partial' if present else 'unobserved',
                      'observed_labels':present,'segments':edges}
    return {**initial,'landmarks':points,'evidence':evidence,'chains':chains,
            'pose_normalization':{'method':'independent_rigid_region_cameras',
                'views':receipts,'added_labels':sorted(added),'rejected_labels':rejected,'canonical_landmarks_modified':False,
                'alternate_pose_used_for_global_hull':False,'full_articulation_supported':False,
                'limitations':'Assumes unchanged local shape. No expression, digit bending, limb skin deformation or physical pose recovery.'}}
