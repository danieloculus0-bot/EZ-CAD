"""Reconstruct reviewed fine anatomical landmarks from accepted camera views.

No missing landmarks are synthesized. The graph is relative-scale observation
geometry, not a skin model or a claim about hidden anatomy.
"""
import numpy as np

DIGITS=('thumb','index','middle','ring','little')
CHAINS={}
REGION_LABELS={}
for side in ('left','right'):
    hand=side+'_hand_detail';foot=side+'_foot_detail';ear=side+'_ear_detail'
    for digit in DIGITS:
        joints=('base','mcp','ip','tip') if digit=='thumb' else ('mcp','pip','dip','tip')
        chain=tuple(side+'_hand_'+digit+'_'+j for j in joints)
        CHAINS[side+'_'+digit]=chain
    REGION_LABELS[hand]=tuple(k for name,chain in CHAINS.items() if name.startswith(side+'_') for k in chain)
    for i in range(1,6):
        CHAINS[side+'_toe_'+str(i)]=tuple(side+'_toe_'+str(i)+'_'+j for j in ('base','tip'))
    REGION_LABELS[foot]=tuple(k for i in range(1,6) for k in CHAINS[side+'_toe_'+str(i)])
    REGION_LABELS[ear]=tuple(side+'_ear_'+k for k in ('helix_top','helix_outer','tragus','lobe'))
    CHAINS[ear]=REGION_LABELS[ear]
    REGION_LABELS[side+'_eye_detail']=tuple(side+'_eye_'+k for k in ('inner','upper','outer','lower'))
    CHAINS[side+'_eye_detail']=REGION_LABELS[side+'_eye_detail']
    REGION_LABELS[side+'_jaw_detail']=tuple(side+'_jaw_'+k for k in ('angle','mid','chin'))
    CHAINS[side+'_jaw_detail']=REGION_LABELS[side+'_jaw_detail']
REGION_LABELS['nose_detail']=('nose_bridge','nose_tip','nose_left_ala','nose_right_ala')
REGION_LABELS['mouth_detail']=('mouth_left_corner','mouth_upper_mid','mouth_right_corner','mouth_lower_mid')
CHAINS['nose_detail']=('nose_bridge','nose_tip')
CHAINS['mouth_detail']=REGION_LABELS['mouth_detail']
LABELS=frozenset(k for keys in REGION_LABELS.values() for k in keys)


def _point(P,uv):
    return np.stack((uv[0]*P[2]-P[0],uv[1]*P[2]-P[1]))


def _solve(rows):
    A=np.concatenate([_point(P,uv) for _,P,uv in rows])
    lengths=np.linalg.norm(A[:,:3],axis=1)
    if np.any(lengths<1e-12):return None
    _,s,V=np.linalg.svd(A/lengths[:,None])
    if s[-2]<1e-10 or abs(V[-1,3])<1e-10:return None
    p=V[-1,:3]/V[-1,3]
    return p if np.isfinite(p).all() else None


def _independent(rows,p):
    rays=[]
    for _,P,_ in rows:
        c=-np.linalg.solve(P[:,:3],P[:,3])
        d=p-c;n=np.linalg.norm(d)
        if n<1e-10:return False
        rays.append(d/n)
    return any(abs(float(a@b))<np.cos(np.deg2rad(12))
               for i,a in enumerate(rays) for b in rays[i+1:])


def _errors(rows,p):
    errors=[]
    for _,P,uv in rows:
        q=P@np.r_[p,1.]
        errors.append(float(np.linalg.norm(q[:2]/q[2]-uv)) if q[2]>1e-8 else float('inf'))
    return np.asarray(errors)


def reconstruct(observations,projections,masks,selected,extent,tolerance_px=2.):
    if not isinstance(observations,list) or len(observations)!=len(masks) or not 3<=len(observations)<=48:
        raise ValueError('Supply fine-feature dictionaries for every capture')
    if not np.isfinite(extent) or extent<=0 or not .5<=tolerance_px<=5.:
        raise ValueError('Invalid fine-feature tolerance or extent')
    seen={};rejected={}
    for i,row in enumerate(observations):
        if not isinstance(row,dict) or not set(row)<=LABELS:raise ValueError('Unknown fine-feature label')
        if i not in selected or i not in projections:continue
        P=np.asarray(projections[i],float);m=np.asarray(masks[i],bool)
        h,w=m.shape
        if P.shape!=(3,4) or not np.isfinite(P).all():raise ValueError('Invalid fine-feature camera')
        for k,value in row.items():
            uv=np.asarray(value,float)
            if uv.shape!=(2,) or not np.isfinite(uv).all() or not (0<=uv[0]<w and 0<=uv[1]<h):
                raise ValueError('Invalid fine-feature pixel coordinate')
            x,y=np.clip(np.rint(uv).astype(int),[0,0],[w-1,h-1])
            if not m[max(0,y-2):y+3,max(0,x-2):x+3].any():
                rejected.setdefault(k,[]).append(i);continue
            seen.setdefault(k,[]).append((i,P,uv))
    points={};receipts={}
    for k,rows in seen.items():
        row={'status':'insufficient_evidence','views':[r[0] for r in rows],
             'outside_mask_views':rejected.get(k,[])}
        receipts[k]=row
        if len(rows)<3:continue
        # Fixed ordered holdout, independent from the training pair.
        chosen=None
        for h in range(len(rows)-1,-1,-1):
            train=[r for j,r in enumerate(rows) if j!=h]
            p=_solve(train)
            if p is not None and _independent(train,p) and all(_independent([r,rows[h]],p) for r in train):
                chosen=(h,train,p);break
        if chosen is None:
            row['status']='insufficient_camera_baseline';continue
        h,train,p=chosen
        errors=_errors(rows,p)
        if not np.isfinite(errors).all() or errors.max()>tolerance_px:
            row['status']='reprojection_conflict';continue
        final=_solve(rows)
        if final is None or np.linalg.norm(final-p)>.01*extent or _errors(rows,final).max()>tolerance_px:
            row['status']='unstable_triangulation';continue
        points[k]=final.tolist()
        row.update(status='triangulated_estimate',holdout_view=rows[h][0],
                   holdout_error_px=float(errors[h]),max_training_error_px=float(np.delete(errors,h).max()))
    for k,views in rejected.items():
        receipts.setdefault(k,{'status':'outside_mask','views':[],'outside_mask_views':views})
    chains={}
    for name,labels in CHAINS.items():
        edges=[]
        for a,b in zip(labels,labels[1:]):
            if a in points and b in points:
                length=float(np.linalg.norm(np.asarray(points[a])-points[b]))
                if length>extent*1e-6:edges.append({'from':a,'to':b,'relative_length':length})
        present=[k for k in labels if k in points]
        chains[name]={'status':'complete_landmark_chain' if len(edges)==len(labels)-1 else 'partial' if present else 'unobserved',
                      'observed_labels':present,'segments':edges}
    return {'landmarks':points,'evidence':receipts,'chains':chains,
            'estimated':True,'physical_scale_verified':False,
            'missing_features_synthesized':False,'surface_accuracy_verified':False}
