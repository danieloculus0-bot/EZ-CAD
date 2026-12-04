"""Order-independent normal-offset consensus from calibrated visible depth patches."""
import numpy as np
from .dense_fusion import measure


def consensus(prior, pairs, max_shift_mm, agreement_mm=.5, min_views=2, edges=None):
    if not isinstance(pairs,list) or not 2<=len(pairs)<=6:raise ValueError('Choose 2–6 calibrated stereo pairs')
    if type(min_views) is not int or not 1<=min_views<=len(pairs):raise ValueError('Invalid minimum view support')
    if any(type(x) not in (int,float) or not np.isfinite(x) for x in (max_shift_mm,agreement_mm)) or not 0<agreement_mm<=max_shift_mm<=10:raise ValueError('Invalid consensus tolerances')
    if not prior.is_volume or not 4<=len(prior.faces)<=250000 or len(prior.vertices)>250000 or not np.isfinite(prior.vertices).all():raise ValueError('Require bounded closed prior')
    v=np.asarray(prior.vertices,dtype=float);n=np.asarray(prior.vertex_normals)
    if edges is not None:
        v=v[edges].mean(axis=1);n=n[edges].mean(axis=1);n/=np.maximum(np.linalg.norm(n,axis=1),1e-12)[:,None]
    evidence=np.full((len(pairs),len(v)),np.nan);centers=[];reports=[]
    for i,pair in enumerate(pairs):
        W=np.asarray(pair['camera_to_world'],dtype=float)
        if W.shape!=(4,4) or not np.isfinite(W).all() or not np.allclose(W[3],[0,0,0,1]) or not np.allclose(W[:3,:3].T@W[:3,:3],np.eye(3),atol=1e-6) or not np.isclose(np.linalg.det(W[:3,:3]),1,atol=1e-6):raise ValueError('Require proper metric camera transform')
        if any(np.linalg.norm(W[:3,3]-c)<.1 for c in centers):raise ValueError('Duplicate or coincident left camera position')
        centers.append(W[:3,3].copy());local=prior.copy();local.apply_transform(np.linalg.inv(W))
        inv=np.linalg.inv(W);q=v@inv[:3,:3].T+inv[:3,3];normal=n@inv[:3,:3].T
        ids,depth=measure(local,pair['patch'],pair['focal_px'],pair['cx'],pair['cy'],pair.get('step',2),probe_points=q,probe_normals=normal)
        if edges is not None:
            u=local.vertices[edges[ids]];uv=u[:,:,:2]*pair['focal_px']/u[:,:,2,None]
            keep=np.linalg.norm(uv[:,0]-uv[:,1],axis=1)>4*pair.get('step',2)
            ids,depth=ids[keep],depth[keep]
        # Fixed-prior ray-to-local-normal projection: exact for parallel planar offsets,
        # an approximation for curvature. Never sum camera ray displacements.
        p=q[ids];ray=p*(depth/p[:,2]-1)[:,None];offset=np.einsum('ij,ij->i',ray@W[:3,:3].T,n[ids])
        evidence[i,ids]=offset
        reports.append({'visible_vertices':len(ids)})
    valid=np.isfinite(evidence);count=valid.sum(axis=0)
    lo=np.min(np.where(valid,evidence,np.inf),axis=0);hi=np.max(np.where(valid,evidence,-np.inf),axis=0)
    conflict=(count>1)&(hi-lo>agreement_mm);over=(count>0)&((lo < -max_shift_mm)|(hi>max_shift_mm))
    eligible=(count>=min_views)&~conflict&~over
    if min_views>=2:
        # A repeated/near-collinear view does not establish independent angular evidence.
        distinct=np.zeros(len(v),bool)
        rays=[v-c for c in centers];rays=[r/np.maximum(np.linalg.norm(r,axis=1),1e-12)[:,None] for r in rays]
        for i in range(len(pairs)):
            for j in range(i+1,len(pairs)):
                distinct|=valid[i]&valid[j]&(np.abs(np.einsum('ij,ij->i',rays[i],rays[j]))<np.cos(np.deg2rad(3)))
        eligible&=distinct
    return evidence,eligible,conflict,over,count,reports


def fuse_multi(prior, pairs, max_shift_mm, agreement_mm=.5, min_views=2):
    evidence,eligible,conflict,over,count,reports=consensus(prior,pairs,max_shift_mm,agreement_mm,min_views)
    v=np.asarray(prior.vertices,dtype=float);f=np.asarray(prior.faces);n=np.asarray(prior.vertex_normals)
    valid=np.isfinite(evidence)
    ids=np.flatnonzero(eligible)
    if len(ids)<3:raise ValueError('Insufficient consistent multi-angle depth evidence')
    offsets=np.zeros(len(v));offsets[ids]=np.nanmedian(evidence[:,ids],axis=0)
    support=valid[:,ids];obs=evidence[:,ids];before=np.abs(obs[support]);result=prior.copy();accepted=0.;after=before.copy()
    def normals(x):
        a,b,c=np.moveaxis(x[f],1,0);return np.cross(b-a,c-a)
    base=normals(v);base2=np.einsum('ij,ij->i',base,base)
    if np.any(base2<=1e-24):raise ValueError('Degenerate prior triangle')
    for factor in (1.,.5,.25,.125,.0625):
        candidate=v+factor*offsets[:,None]*n
        if np.any(np.einsum('ij,ij->i',normals(candidate),base)<.2*base2):continue
        err=np.abs(obs-factor*offsets[ids][None,:])[support]
        if err.mean()>=before.mean()-1e-9 or np.any(err>before+agreement_mm):continue
        trial=prior.copy();trial.vertices=candidate
        if not trial.is_volume or not .85<=trial.volume/prior.volume<=1.15:continue
        result=trial;accepted=factor;after=err;break
    return result,{'method':'common_prior_multi_angle_normal_consensus','pairs':reports,'minimum_view_support':min_views,'agreement_mm':agreement_mm,'supported_vertices':len(ids),'multi_view_vertices':int(np.sum(eligible&(count>=2))),'conflicting_vertices':int(conflict.sum()),'over_limit_vertices':int(over.sum()),'accepted_step':accepted,'moved_vertices':int(np.count_nonzero(np.linalg.norm(result.vertices-v,axis=1)>1e-9)),'mean_normal_offset_error_before_mm':float(before.mean()),'mean_normal_offset_error_after_mm':float(after.mean()),'max_displacement_mm':float(np.linalg.norm(result.vertices-v,axis=1).max()),'physical_accuracy_verified':False,'faces_unchanged':True,'limitations':'Fixed-prior local normal offset residual, not held-out geometric accuracy. No hidden detail synthesis or self-intersection certification; reviewed neutral registered stereo pairs required.'}


def execute(req):
    import base64,hashlib
    import trimesh
    from .dense_surface import prepare_pair
    from .hybrid import load_body,MAX_MESH_BYTES
    from .generation import reconstruction_quality
    if req.get('allow_estimate') is not True or req.get('neutral_pair_confirmed') is not True or req.get('prior_alignment_confirmed') is not True:
        raise ValueError('Confirm estimated geometry, static neutral captures and prior alignment')
    prior=req.get('prior')
    if not isinstance(prior,dict) or any(k not in prior for k in ('source','format','size_mm','tx','ty','tz','rx','ry','rz')) or any(type(prior[k]) not in (int,float) or not np.isfinite(prior[k]) for k in ('size_mm','tx','ty','tz','rx','ry','rz')):
        raise ValueError('Explicit metric prior placement required')
    pairs=req.get('pairs')
    if not isinstance(pairs,list) or not 2<=len(pairs)<=6 or any(not isinstance(p,dict) for p in pairs):raise ValueError('Choose 2–6 calibrated stereo pairs')
    keys=('left','right','mask_left','mask_right')
    if any(not isinstance(p.get(k),str) for p in pairs for k in keys) or sum(len(p[k]) for p in pairs for k in keys)>64_000_000:raise ValueError('Capture exceeds aggregate input budget')
    body,digest=load_body(prior);prepared=[];receipts=[];seen=set()
    for pair in pairs:
        patch,report,world,hashes,params=prepare_pair({**pair,'allow_estimate':True,'neutral_pair_confirmed':True})
        identity=tuple(sorted(hashes[:2]))
        if identity in seen or hashes[0]==hashes[1]:raise ValueError('Duplicate stereo image pair')
        seen.add(identity)
        prepared.append({'patch':patch,'camera_to_world':world,'focal_px':params['focal_px'],'cx':params['cx'],'cy':params['cy'],'step':params.get('step',2)})
        receipts.append({'source_hashes':hashes,'stereo':report})
    opts=req.get('adaptive_detail')
    if 'adaptive_detail' in req and (not isinstance(opts,dict) or set(opts)-{'passes','face_budget','residual_mm'}):raise ValueError('Invalid adaptive detail options')
    if 'iterations' in req:
        from .iterative_dense import refine_iterative
        result,receipt=refine_iterative(body,prepared,req.get('max_shift_mm'),req.get('agreement_mm',.5),req.get('min_views',2),req['iterations'],opts)
    elif opts is not None:
        from .multi_adaptive import refine
        result,receipt=refine(body,prepared,req.get('max_shift_mm'),req.get('agreement_mm',.5),req.get('min_views',2),**opts)
    else:
        result,receipt=fuse_multi(body,prepared,req.get('max_shift_mm'),req.get('agreement_mm',.5),req.get('min_views',2))
    bounds=result.bounds.tolist();extent=float(max(result.extents))
    result.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=result.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Refined geometry exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Refinement failed native round trip')
    receipt.update(prior_source_sha256=digest,actual_neural_inference=False,stereo_pairs=receipts)
    return {'kind':'human_multi_dense_refine','glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),'estimated':True,'native_import':True,'calibrated_longest_extent_mm':extent,'calibrated_bounds_mm':bounds,'quality':quality,'reconstruction':receipt}
