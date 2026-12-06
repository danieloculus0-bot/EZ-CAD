"""Dense stereo samples for reviewed, registered articulated segments.

Relative camera coordinates are scaled internally to the stereo solver's
numerical units, then transformed back. No physical scale is asserted.
"""
import itertools
import cv2
import numpy as np
from scipy.spatial import cKDTree
from .joint_pose_groups import SEGMENTS
from .joint_pose_normalize import apply_segment


def _camera(P):
    P=np.asarray(P,float)
    if P.shape!=(3,4) or not np.isfinite(P).all():raise ValueError('Invalid stereo projection')
    K,R,C,*_=cv2.decomposeProjectionMatrix(P)
    K=K/K[2,2];C=C[:3,0]/C[3,0]
    if not np.isfinite(C).all() or not np.allclose(R.T@R,np.eye(3),atol=1e-6) or not np.isclose(np.linalg.det(R),1):
        raise ValueError('Invalid stereo camera')
    return K,R,C


def _pairs(views,center,quality=None,shapes=None):
    from .regional_photo_quality import pair_score
    centers={i:_camera(P)[2] for i,P in views}
    choices=[]
    for (i,P),(j,Q) in itertools.combinations(views,2):
        if shapes is not None and shapes[i]!=shapes[j]:continue
        a=centers[i]-center;b=centers[j]-center
        if min(np.linalg.norm(a),np.linalg.norm(b))<=1e-8:continue
        angle=np.degrees(np.arccos(np.clip(a@b/(np.linalg.norm(a)*np.linalg.norm(b)),-1,1)))
        if 4<=angle<=25:
            score=abs(angle-12) if quality is None else -pair_score(angle,quality[i],quality[j])
            choices.append((score,i,j,P,Q))
    choices.sort(key=lambda r:r[:3])
    # Maximize the weaker pair, then the stronger pair; independent camera
    # centers remain mandatory, even for highly ranked photographs.
    best=None
    for a,b in itertools.combinations(choices,2):
        ids=[*a[1:3],*b[1:3]]
        if len(set(ids))!=4:continue
        c=[centers[i] for i in ids]
        if not all(np.linalg.norm(x-y)>1e-4*max(np.linalg.norm(x-center),np.linalg.norm(y-center),1.)
                   for i,x in enumerate(c) for y in c[i+1:]):continue
        key=(max(a[0],b[0]),min(a[0],b[0]),tuple(ids))
        if best is None or key<best[0]:best=(key,[a,b])
    return best[1] if best is not None else []


def _cloud(pair,rows,center,span):
    from .stereo_rectify import rectify
    from .dense_surface import reconstruct
    _,i,j,P,Q=pair
    scale=100./span
    for left,right,A,B in ((i,j,P,Q),(j,i,Q,P)):
        try:
            K,R,C=_camera(A);L,S,D=_camera(B)
            world=np.eye(4);world[:3,:3]=R.T;world[:3,3]=C*scale
            rel=S@R.T;t=S@(C-D)*scale
            images,geo,_=rectify(rows[left]['gray'],rows[right]['gray'],
                rows[left]['mask'],rows[right]['mask'],{'left_intrinsic':K.tolist(),'right_intrinsic':L.tolist(),
                'left_distortion':[0.]*5,'right_distortion':[0.]*5,
                'right_from_left_rotation':rel.tolist(),'right_from_left_translation_mm':t.tolist(),
                'left_camera_to_world':world.tolist()})
            W=np.asarray(geo['camera_to_world'])
            depth=float(((center*scale-W[:3,3])@W[:3,:3])[2])-75.
            if depth<=1:continue
            need=geo['focal_px']*geo['baseline_mm']/depth
            disparity=next((n for n in (16,32,64,96,128,192,256) if n>need*1.1 and images[0].shape[1]>2*n+16),None)
            if disparity is None:continue
            patch,receipt=reconstruct(*images,geo['focal_px'],geo['baseline_mm'],geo['cx'],geo['cy'],disparity,4)
            cloud=(patch.vertices@W[:3,:3].T+W[:3,3])/scale
            return cloud[::max(1,int(np.ceil(len(cloud)/20000)))],{'views':[left,right],'depth_samples':receipt['valid_depth_pixels']}
        except (ValueError,cv2.error,np.linalg.LinAlgError):continue
    raise ValueError('No usable stereo patch for independent pair')


def _region(cloud,a,b):
    span=np.linalg.norm(b-a);axis=(b-a)/span
    delta=cloud-a;axial=delta@axis;radial=np.linalg.norm(delta-axial[:,None]*axis,axis=1)
    return cloud[(axial>=-.1*span)&(axial<=1.1*span)&(radial<=.5*span)]


def consensus(first,second,tolerance,*,pixel_spacing=None,span=None):
    """Mutual nearest agreement between disjoint stereo pairs."""
    a,b=np.asarray(first,float),np.asarray(second,float)
    if not len(a) or not len(b):
        empty=np.empty((0,3))
        return (empty,np.empty(0)) if pixel_spacing is not None else empty
    d,j=cKDTree(b).query(a);_,i=cKDTree(a).query(b)
    good=(d<=tolerance)&(i[j]==np.arange(len(a)))
    points=(a[good]+b[j[good]])*.5
    if pixel_spacing is None:return points
    from .dense_sample_quality import agreement_weights
    return points,agreement_weights(d[good],tolerance,pixel_spacing,span)


def correspond(mesh,canonical,posed,a,b,extent,used=None,*,quality=None,weights_out=None):
    """Spatially match independently supported clouds; never match across sides."""
    a,b=np.asarray(a,float),np.asarray(b,float);span=float(np.linalg.norm(b-a))
    c=_region(np.asarray(canonical,float),a,b);p=_region(np.asarray(posed,float),a,b)
    if not len(c) or not len(p):return {},{},0
    if not np.isfinite(c).all() or not np.isfinite(p).all():raise ValueError('Invalid dense samples')
    tree=cKDTree(mesh.vertices);d,idx=tree.query(c)
    dist,j=cKDTree(p).query(c);_,back=cKDTree(c).query(p)
    cap=min(.02*span,.005*extent)
    valid=(dist<=.015*span)&(back[j]==np.arange(len(c)))&(d<=.04*span)
    valid&=np.linalg.norm(p[j]-mesh.vertices[idx],axis=1)<=cap
    axis=(b-a)/span
    cr=c-a-((c-a)@axis)[:,None]*axis
    pr=p[j]-a-((p[j]-a)@axis)[:,None]*axis
    valid&=np.einsum('ij,ij->i',cr,pr)>0
    # Preserve geometric normal direction: reject strongly tangential matches.
    shift=p[j]-mesh.vertices[idx];length=np.linalg.norm(shift,axis=1)
    normal=np.asarray(mesh.vertex_normals)[idx]
    valid&=np.abs(np.einsum('ij,ij->i',normal,shift))>=.5*length
    confidence=None
    if quality is not None:
        qc,qp=quality
        _,ci=cKDTree(canonical).query(c);_,pi=cKDTree(posed).query(p)
        confidence=np.minimum(np.asarray(qc)[ci],np.asarray(qp)[pi[j]])
        confidence*=np.clip(1-dist/(.03*span),.5,1.)
    candidates=np.flatnonzero(valid)
    used=set() if used is None else used
    chosen={}
    rank=(dist[candidates]+d[candidates]) if confidence is None else -confidence[candidates]
    for k in candidates[np.lexsort((candidates,rank))]:
        v=int(idx[k])
        if v not in chosen and v not in used:chosen[v]=k
    count=len(chosen)
    # Evenly cover vertex indices rather than select solely by residual.
    ordered=sorted(chosen)
    if confidence is not None:
        from .dense_sample_quality import select
        selected,_=select(mesh.vertices[ordered],np.asarray([confidence[chosen[v]] for v in ordered]),ordered,span)
        ordered=[ordered[i] for i in selected]
    elif len(ordered)>128:ordered=[ordered[i] for i in np.linspace(0,len(ordered)-1,128,dtype=int)]
    out={};target={}
    for v in ordered:
        k=chosen[v];key=f'dense_{v:08d}'
        out[key]=c[k].tolist();target[key]=p[j[k]].tolist()
        if weights_out is not None:weights_out[key]=float(confidence[k]) if confidence is not None else 1.
    if len(out)>=6:used.update(ordered)
    return out,target,count


def extract(mesh,groups,records,anchors,projections,rows,extent):
    receipts=[];used=set()
    tree=cKDTree(mesh.vertices)
    # Reserve reviewed vertices before automatic allocation, including
    # manual segments processed later in the group list.
    for record in records:
        if record.get('accepted') and record.get('surface_blend_reviewed'):
            points=np.asarray(list(record.get('canonical_surface_samples',{}).values()),float)
            if len(points):used.update(map(int,tree.query(points)[1]))
    for group,record in zip(groups,records):
        if group.get('dense_surface_auto') is not True or not record.get('accepted'):continue
        name=record['segment'];info={'segment':name,'accepted':False};receipts.append(info)
        try:
            if record.get('surface_blend_reviewed'):
                raise ValueError('Manual surface evidence takes precedence')
            a,b=[np.asarray(anchors[k],float) for k in SEGMENTS[name]]
            span=float(np.linalg.norm(b-a));center=(a+b)/2
            fit=record['transform'];R=np.asarray(fit['rotation']);t=np.asarray(fit['translation'])
            posed_center=R.T@(center-t)
            clouds=[];qualities=[]
            for key,center_i,posed in (('canonical_views',center,False),('posed_views',posed_center,True)):
                views=[(v['view'],np.asarray(v['projection'] if posed else projections[v['view']],float)) for v in group[key]]
                from .regional_photo_quality import assess
                local_a,local_b=(R.T@(a-t),R.T@(b-t)) if posed else (a,b)
                scores={};shapes={};usable=[]
                for i,P in views:
                    gray=rows[i]['gray'];mask=rows[i]['mask']
                    if mask is None or min(gray.shape)<64 or max(gray.shape)>2048:
                        scores[i]={'usable':False,'score':0.,'reason':'unsupported_stereo_image'};continue
                    scores[i]=assess(gray,mask,P,local_a,local_b)
                    if scores[i]['usable']:
                        shapes[i]=gray.shape;usable.append((i,P))
                info[key]={'photo_quality':scores}
                pairs=_pairs(usable,center_i,{i:scores[i]['score'] for i,_ in usable},shapes)
                if len(pairs)!=2:raise ValueError('Need two usable disjoint stereo pairs per pose')
                patches=[];pair_receipts=[];spacing=[]
                for pair in pairs:
                    cloud,receipt=_cloud(pair,rows,center_i,span)
                    if posed:cloud=apply_segment(fit,cloud)
                    patches.append(_region(cloud,a,b));pair_receipts.append(receipt)
                    # Conservative projected sample footprint, including stereo stride.
                    for P in pair[3:5]:
                        K,camera_rotation,C=_camera(P)
                        depth=float((camera_rotation@(center_i-C))[2])
                        if depth<=0:raise ValueError('Segment behind stereo camera')
                        spacing.append(4*depth/min(K[0,0],K[1,1]))
                agreed,q=consensus(*patches,.01*span,pixel_spacing=max(spacing),span=span)
                weakest=min(scores[i]['score'] for pair in pairs for i in pair[1:3])
                q*=weakest
                info[key].update(pairs=pair_receipts,consensus_samples=len(agreed),weakest_selected_photo_score=weakest)
                if len(agreed)<6:raise ValueError('Insufficient independent stereo agreement')
                clouds.append(agreed);qualities.append(q)
            weights={}
            c,p,count=correspond(mesh,*clouds,a,b,extent,used,quality=qualities,weights_out=weights)
            info.update(unique_correspondences=count,retained_samples=len(c))
            if len(c)<6:raise ValueError('Insufficient compatible surface correspondences')
            record.update(canonical_surface_samples=c,normalized_samples=p,surface_blend_reviewed=True,
                          surface_sample_origin='disjoint_stereo_pair_consensus',surface_sample_weights=weights)
            info['median_sample_weight']=float(np.median(list(weights.values())))
            info.update(accepted=True,physical_accuracy_verified=False)
        except (ValueError,TypeError,KeyError,cv2.error,np.linalg.LinAlgError) as exc:info['reason']=str(exc)
    return receipts
