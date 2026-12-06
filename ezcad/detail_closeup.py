"""Register reviewed same-pose close-ups without changing the canonical cameras."""
import cv2
import numpy as np


def register(spec,anchors,mask,tolerance=2.):
    if not isinstance(spec,dict) or spec.get('same_pose_reviewed') is not True:
        raise ValueError('Close-up requires reviewed same-pose capture')
    K=np.asarray(spec.get('intrinsics'),float)
    if K.shape!=(3,3) or not np.isfinite(K).all() or K[0,0]<=0 or K[1,1]<=0 or not np.allclose(K[2],[0,0,1]) or abs(K[0,1])+abs(K[1,0])>1e-8:
        raise ValueError('Close-up needs explicit undistorted camera intrinsics')
    obs=spec.get('registration_points')
    if not isinstance(obs,dict) or not 8<=len(obs)<=64 or not set(obs)<=set(anchors):
        raise ValueError('Close-up needs eight or more existing canonical correspondences')
    labels=sorted(obs)
    holdout=labels[::4][:2];train=[k for k in labels if k not in holdout]
    xyz=np.asarray([anchors[k] for k in train],float)
    uv=np.asarray([obs[k] for k in train],float)
    alluv=np.asarray([obs[k] for k in labels],float)
    h,w=mask.shape
    if alluv.shape!=(len(labels),2) or not np.isfinite(alluv).all() or np.any(alluv<0) or np.any(alluv>=[w,h]):
        raise ValueError('Invalid close-up registration pixels')
    for x,y in np.clip(np.rint(alluv).astype(int),[0,0],[w-1,h-1]):
        if not mask[max(0,y-2):y+3,max(0,x-2):x+3].any():raise ValueError('Registration point outside subject')
    s=np.linalg.svd(xyz-xyz.mean(0),compute_uv=False)
    if s[0]<=1e-8 or s[-1]<.005*s[0]:raise ValueError('Close-up registration is nearly planar or degenerate')
    ok,r,t=cv2.solvePnP(xyz,uv,K,None,flags=cv2.SOLVEPNP_EPNP)
    if not ok:raise ValueError('Close-up camera solve failed')
    r,t=cv2.solvePnPRefineLM(xyz,uv,K,None,r,t)
    R=cv2.Rodrigues(r)[0]
    P=K@np.column_stack((R,t.reshape(3)))
    points=np.asarray([anchors[k] for k in labels])
    q=points@P[:,:3].T+P[:,3]
    if np.any(q[:,2]<=0):raise ValueError('Close-up registration behind camera')
    errors=np.linalg.norm(q[:,:2]/q[:,2,None]-alluv,axis=1)
    if not np.isfinite(errors).all() or errors.max()>tolerance:
        raise ValueError('Close-up registration failed held-out reprojection')
    return P,{'accepted':True,'training_labels':train,'holdout_labels':holdout,
              'max_reprojection_px':float(errors.max()),
              'holdout_max_px':float(max(errors[labels.index(k)] for k in holdout)),
              'canonical_camera_modified':False}


def fuse(observations,projections,masks,selected,extent,specs,base_anchors,tolerance=2.):
    from .anatomical_features import reconstruct
    initial=reconstruct(observations,projections,masks,selected,extent,tolerance)
    anchors={**base_anchors,**initial['landmarks']}
    combined=[dict(row) for row in observations];cameras=dict(projections)
    ids=list(selected);receipts={}
    for i,spec in sorted(specs.items()):
        try:
            if i in selected or masks[i] is None:raise ValueError('Close-up must be a separate masked view')
            auto_receipt={}
            if spec.get('automatic') is True:
                from .detail_auto_register import automatic_spec
                spec,auto_receipt=automatic_spec(spec,anchors,combined[i],masks[i],tolerance)
            P,receipt=register(spec,anchors,masks[i],tolerance)
            receipt.update(auto_receipt)
            # Correspondences used for camera fit or validation cannot serve as
            # fresh evidence for their own triangulation.
            combined[i]={k:v for k,v in combined[i].items() if k not in spec['registration_points']}
            cameras[i]=P;ids.append(i);receipts[i]=receipt
        except (ValueError,TypeError,KeyError,np.linalg.LinAlgError,cv2.error) as exc:
            receipts[i]={'accepted':False,'reason':str(exc)}
    result=reconstruct(combined,cameras,masks,ids,extent,tolerance)
    # A conflicting close-up may not erase an already supported landmark.
    for k,v in initial['landmarks'].items():
        if k not in result['landmarks']:
            result['landmarks'][k]=v
            result['evidence'][k]={**initial['evidence'][k],'closeup_conflict_retained_baseline':True}
    # Recompute chain records after any baseline preservation.
    from .anatomical_features import CHAINS
    for name,labels in CHAINS.items():
        present=[k for k in labels if k in result['landmarks']]
        edges=[]
        for a,b in zip(labels,labels[1:]):
            if a in present and b in present:
                d=float(np.linalg.norm(np.asarray(result['landmarks'][a])-result['landmarks'][b]))
                if d>extent*1e-6:edges.append({'from':a,'to':b,'relative_length':d})
        result['chains'][name]={'status':'complete_landmark_chain' if len(edges)==len(labels)-1 else 'partial' if present else 'unobserved','observed_labels':present,'segments':edges}
    result['closeup_registration']=receipts
    result['closeup_used_for_global_hull']=False
    return result
