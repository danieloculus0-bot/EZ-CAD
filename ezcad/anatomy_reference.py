"""Subject-specific anatomical reference and evidence-gated landmark hypotheses.

No generated anatomy is added to a mesh here. Typical anatomy describes a
reference topology, never a requirement imposed on a particular person.
"""
import numpy as np
import cv2

PAIRS=((11,12),(13,14),(15,16),(17,18),(19,20),(21,22),
       (23,24),(25,26),(27,28),(29,30),(31,32))
REGIONS={'left_arm':(11,13,15),'right_arm':(12,14,16),
         'left_hand':(17,19,21),'right_hand':(18,20,22),
         'left_leg':(23,25,27),'right_leg':(24,26,28),
         'left_foot':(29,31),'right_foot':(30,32)}
CHAINS={'left_arm':(11,13,15,19),'right_arm':(12,14,16,20),
        'left_leg':(23,25,27,31),'right_leg':(24,26,28,32),
        'shoulders':(11,12),'pelvis':(23,24),'left_torso':(11,23),'right_torso':(12,24)}


def _plane(a):
    keys=['b11','b12','b23','b24']
    if not all(k in a for k in keys):return None
    shoulder=(a['b11']+a['b12'])/2;hip=(a['b23']+a['b24'])/2
    axis=a['b12']-a['b11']+a['b24']-a['b23']
    vertical=shoulder-hip
    length=np.linalg.norm(vertical)
    if length<1e-8:return None
    vertical/=length
    axis-=vertical*(axis@vertical)
    n=np.linalg.norm(axis)
    if n<1e-8:return None
    return (shoulder+hip)/2,axis/n


def _views(masks,projections):
    if len(masks)!=len(projections) or len(masks)>24:raise ValueError('Invalid anatomical evidence views')
    out=[]
    for m,P in zip(masks,projections):
        m=np.asarray(m);P=np.asarray(P,float)
        if m.ndim!=2 or min(m.shape)<16 or max(m.shape)>2048 or P.shape!=(3,4) or not np.isfinite(P).all():
            raise ValueError('Invalid anatomical evidence projection')
        fg=m.astype(bool)
        if not fg.any():raise ValueError('Empty anatomical evidence mask')
        distance=cv2.distanceTransform((~fg).astype(np.uint8),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
        try:center=-np.linalg.solve(P[:,:3],P[:,3])
        except np.linalg.LinAlgError:raise ValueError('Singular anatomical evidence camera')
        out.append((distance,P,center))
    return out


def _support(point,views):
    inside=outside=unavailable=0;negative=[]
    for distance,P,center in views:
        q=P@np.r_[point,1.]
        if q[2]<=0:unavailable+=1;continue
        uv=q[:2]/q[2];h,w=distance.shape
        if not np.isfinite(uv).all() or not (0<=uv[0]<w and 0<=uv[1]<h):
            unavailable+=1;continue
        x,y=np.clip(np.rint(uv).astype(int),[0,0],[w-1,h-1])
        if distance[y,x]>3.:
            outside+=1
            ray=point-center;n=np.linalg.norm(ray)
            if n>1e-8:negative.append(ray/n)
        else:inside+=1
    independent=any(abs(float(a@b))<np.cos(np.deg2rad(12)) for i,a in enumerate(negative) for b in negative[i+1:])
    state=('contradicted' if independent else 'ambiguous' if outside else
           'silhouette_compatible_unverified' if inside>=2 else 'insufficient_evidence')
    return {'status':state,'compatible_views':inside,'outside_views':outside,'unavailable_views':unavailable}


def reference(anchors,masks,projections,confirmed_absent=None):
    if not isinstance(anchors,dict) or len(anchors)>64:raise ValueError('Invalid anatomical anchors')
    a={}
    for k,p in anchors.items():
        p=np.asarray(p,float)
        if not isinstance(k,str) or p.shape!=(3,) or not np.isfinite(p).all():raise ValueError('Invalid anatomical anchor')
        a[k]=p
    absent=[] if confirmed_absent is None else confirmed_absent
    if not isinstance(absent,list) or any(not isinstance(k,str) or k not in REGIONS for k in absent) or len(set(absent))!=len(absent):
        raise ValueError('Invalid confirmed anatomical variation regions')
    # A confirmed absent arm/leg also prevents distal completion; this is an
    # annotation, not a command to delete observed surface or medical diagnosis.
    absent=set(absent)
    for side in ('left','right'):
        if side+'_arm' in absent:absent.add(side+'_hand')
        if side+'_leg' in absent:absent.add(side+'_foot')
    blocked={'b'+str(i) for region in absent for i in REGIONS[region]}
    # Retain the proximal attachment point in a documented limb variation.
    blocked-={'b11','b12','b23','b24'}
    views=_views(masks,projections)
    plane=_plane(a);landmarks={k:{'xyz':p.tolist(),'status':'observed_estimated'} for k,p in a.items()}
    if plane is not None:
        center,normal=plane
        for i,j in PAIRS:
            for target,source in (('b'+str(i),'b'+str(j)),('b'+str(j),'b'+str(i))):
                if target in landmarks or source not in a or target in blocked or source in blocked:continue
                q=a[source]-2*normal*float((a[source]-center)@normal)
                support=_support(q,views)
                landmarks[target]={'xyz':q.tolist(),'source':source,'method':'contralateral_reference_hypothesis',**support}
    regions={}
    for name,labels in REGIONS.items():
        keys=['b'+str(i) for i in labels]
        observed=[k for k in keys if k in a]
        inferred=[k for k in keys if k in landmarks and k not in a]
        if name in absent:
            # A proximal shoulder/hip may remain present even with limb loss.
            distal=[k for k in observed if k not in ('b11','b12','b23','b24')]
            state='confirmed_variation_conflicting_landmarks' if distal else 'confirmed_variation'
        elif len(observed)==len(keys):state='observed_landmark_set'
        elif observed or inferred:state='partial_or_uncertain'
        else:state='unobserved'
        regions[name]={'status':state,'observed_labels':observed,'hypothesis_labels':inferred}
    lengths={}
    for name,chain in CHAINS.items():
        lengths[name]=[{'from':'b'+str(i),'to':'b'+str(j),'relative_length':float(np.linalg.norm(a['b'+str(i)]-a['b'+str(j)]))}
                       for i,j in zip(chain,chain[1:]) if 'b'+str(i) in a and 'b'+str(j) in a]
    return {'method':'subject_specific_anatomical_reference_graph','typical_reference':{'fingers_per_hand':5,'toes_per_foot':5},
            'landmarks':landmarks,'regions':regions,'observed_segment_lengths':lengths,'confirmed_absent_regions':sorted(absent),
            'learned_shape_prior':False,'geometry_modified':False,'physical_accuracy_verified':False,
            'limitations':'Typical anatomy is a reference, not a constraint. Missing detections do not establish amputation. Reflected candidates are not measured points; silhouettes do not prove depth, shape or digit count. No completion is applied.'}
