"""Local geometry-only photo-to-mesh orchestration.

The initial subject is reconstructed from full, expression-compatible silhouettes.
Dense stereo refines only supported surface regions. All image processing is transient.
"""
import base64
import hashlib
import io
from itertools import combinations
import cv2
import numpy as np
from PIL import Image
import trimesh


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _load(photos, masks):
    if not isinstance(photos,list) or not 3<=len(photos)<=48:
        raise ValueError('Choose 3–48 photographs')
    if masks is not None and (not isinstance(masks,list) or len(masks)!=len(photos)):
        raise ValueError('Supply one optional mask entry per photograph')
    rows=[];total=0;pixels=0;seen=set()
    for i,encoded in enumerate(photos):
        if not isinstance(encoded,str) or len(encoded)>13_333_336:
            raise ValueError('Photo exceeds input budget')
        raw=base64.b64decode(encoded,validate=True);total+=len(raw)
        digest=_digest(raw)
        if digest in seen:raise ValueError('Duplicate photographs')
        seen.add(digest)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG') or min(im.size)<64 or max(im.size)>4096 or im.getexif().get(274,1)!=1:
                raise ValueError('Use bounded orientation-normalized photos')
            w,h=im.size;pixels+=w*h
            if total>48_000_000 or pixels>64_000_000:raise ValueError('Capture exceeds input budget')
            rgba=np.asarray(im.convert('RGBA'))
            from .auto_camera import camera_hint
            hint=camera_hint(im)
        supplied=None if masks is None else masks[i]
        if supplied is not None:
            if not isinstance(supplied,str) or len(supplied)>5_600_000:raise ValueError('Mask exceeds input budget')
            mask_raw=base64.b64decode(supplied,validate=True);total+=len(mask_raw)
            if total>48_000_000:raise ValueError('Capture exceeds input budget')
            with Image.open(io.BytesIO(mask_raw)) as mask:
                if mask.format!='PNG' or mask.mode not in ('1','L') or mask.size!=(w,h):
                    raise ValueError('Mask must be a matching binary PNG')
                a=np.asarray(mask.convert('L'))
            if not np.isin(a,[0,255]).all():raise ValueError('Mask must be binary')
            fg=a==255;method='supplied_mask';mask_hash=_digest(mask_raw)
        elif np.any(rgba[:,:,3]<255):
            fg=rgba[:,:,3]>=128;method='source_alpha';mask_hash=None
        else:
            # Optional locally provisioned segmentation, no downloads.
            fg=None;method='missing';mask_hash=None
        if fg is not None and (not fg.any() or fg.all()):
            raise ValueError('Empty or all-foreground subject mask')
        gray=cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2GRAY)
        rows.append({'sha256':digest,'gray':gray,'mask':fg,'mask_source':method,
                     'mask_sha256':mask_hash,'hint':hint})
    return rows


def _segment(rows,photos,needed):
    missing=[i for i in needed if rows[i]['mask'] is None]
    if not missing:return
    import os
    from pathlib import Path
    from .generation import engine_config
    cfg=engine_config()
    weights=Path(cfg[2])/'u2net.onnx' if cfg is not None else None
    if weights is None or not weights.is_file():
        raise ValueError('Local foreground model unavailable; supply subject masks or transparent PNGs')
    with weights.open('rb') as h:
        if hashlib.file_digest(h,lambda:hashlib.md5(usedforsecurity=False)).hexdigest()!='60024c5c889badc19c04ad937298a77b':
            raise ValueError('Local foreground model checksum mismatch')
    # rembg is optional in the current interpreter; do not install on demand.
    try:from rembg import new_session,remove
    except ImportError as exc:raise ValueError('Local foreground runtime unavailable; supply masks or transparent PNGs') from exc
    old=os.environ.get('U2NET_HOME')
    os.environ['U2NET_HOME']=str(weights.parent)
    try:
        session=new_session('u2net',providers=['CPUExecutionProvider'])
        for i in missing:
            with Image.open(io.BytesIO(base64.b64decode(photos[i],validate=True))) as image:
                alpha=remove(image.convert('RGB'),session=session,only_mask=True)
            fg=np.asarray(alpha.convert('L'))>=128
            if fg.shape!=rows[i]['gray'].shape or not fg.any() or fg.all():raise ValueError('Foreground segmentation failed')
            rows[i].update(mask=fg,mask_source='local_u2net')
    finally:
        if old is None:os.environ.pop('U2NET_HOME',None)
        else:os.environ['U2NET_HOME']=old


def _camera(P,K):
    P=np.asarray(P,dtype=float);K=np.asarray(K,dtype=float)
    E=np.linalg.solve(K,P);R=E[:,:3];t=E[:,3]
    if not np.allclose(R.T@R,np.eye(3),atol=1e-5) or not np.isclose(np.linalg.det(R),1,atol=1e-5):
        raise ValueError('Invalid reconstructed camera pose')
    W=np.eye(4);W[:3,:3]=R.T;W[:3,3]=-R.T@t
    return W


def _spread(ids,cameras,center,limit=12):
    rays={i:cameras[i][:3,3]-center for i in ids}
    rays={i:v/np.linalg.norm(v) for i,v in rays.items()}
    chosen=[ids[0]]
    while len(chosen)<min(limit,len(ids)):
        best=max((i for i in ids if i not in chosen),key=lambda i:(min(1-float(rays[i]@rays[j]) for j in chosen),-i))
        chosen.append(best)
    return chosen


def _downsample(row,P,limit=1024):
    h,w=row['gray'].shape;s=min(1.,limit/max(h,w))
    if s==1:return row['mask'],P
    nw,nh=max(1,round(w*s)),max(1,round(h*s));sx,sy=nw/w,nh/h
    # Pixel-center transform. Plain INTER_NEAREST samples floor(x/s), which is
    # biased by about half an output pixel against this transform; the exact
    # variant samples pixel centers, so masks and projections stay aligned.
    A=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])
    # The hull solver requires square pixels. Pad to a square before resizing
    # if integer rounding introduced unequal scales.
    if not np.isclose(sx,sy,rtol=1e-5):
        side=max(h,w);canvas=np.zeros((side,side),np.uint8);canvas[:h,:w]=row['mask']
        mask=cv2.resize(canvas,(limit,limit),interpolation=cv2.INTER_NEAREST_EXACT)>0
        A=np.array([[s,0,(s-1)/2],[0,s,(s-1)/2],[0,0,1.]])
    else:mask=cv2.resize(row['mask'].astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
    return mask,A@P


def build_surface(rows,report,neutral_indices,resolution=128,detail=True,coherence=True):
    from .visual_hull import reconstruct
    from .dense_surface import reconstruct as stereo
    from .stereo_rectify import rectify
    from .iterative_dense import refine_iterative
    estimates={v['view']:v for v in report['camera_estimates'] if v['accepted']}
    projections={v['view']:np.asarray(v['projection'],dtype=float) for v in report['views'] if v['accepted'] and v['view'] in estimates}
    cameras={i:_camera(P,estimates[i]['intrinsics']) for i,P in projections.items()}
    points=np.array(list(report['fixed_anchors'].values()),dtype=float)
    center=points.mean(0);radius=float(np.max(np.linalg.norm(points-center,axis=1)))
    if not np.isfinite(radius) or radius<=1:raise ValueError('Degenerate reconstruction anchors')
    ids=[i for i in sorted(neutral_indices) if i in projections and rows[i]['mask'] is not None]
    # Require full, unclipped silhouettes. Expressive views may establish rigid
    # camera pose but cannot carve a neutral surface.
    ids=[i for i in ids if not any((rows[i]['mask'][0].any(),rows[i]['mask'][-1].any(),
                                  rows[i]['mask'][:,0].any(),rows[i]['mask'][:,-1].any()))]
    if len(ids)<3:raise ValueError('Need three accepted unclipped static-expression silhouettes')
    candidates=_spread(ids,cameras,center,limit=24 if coherence else 12)
    prepared=[_downsample(rows[i],projections[i]) for i in candidates]
    all_masks,all_matrices=zip(*prepared)
    result=None
    selection_report=None
    # Establish a sufficient volume before blaming individual silhouettes.
    # A cheap preliminary hull avoids interpreting clipped landmark bounds
    # as inconsistent photographs; its geometry is never returned.
    multipliers=(1.6,2.4,3.5,5.0)
    initial=_spread(ids,cameras,center,limit=12)
    initial_masks,initial_matrices=zip(*[_downsample(rows[i],projections[i]) for i in initial])
    for start,multiplier in enumerate(multipliers):
        bounds=np.array([center-multiplier*radius,center+multiplier*radius])
        try:
            reconstruct(initial_masks,initial_matrices,bounds,64)
            break
        except ValueError as exc:
            if 'touches bounds' not in str(exc):raise
    else:raise ValueError('Could not bound the full subject from silhouettes')
    for multiplier in multipliers[start:]:
        bounds=np.array([center-multiplier*radius,center+multiplier*radius])
        try:
            if coherence:
                from .view_selection import select_views
                chosen,selection_report=select_views(all_masks,all_matrices,bounds,
                    count=min(12,len(candidates)),max_incoherent_fraction=.02,tolerance_px=1.)
                selected=[candidates[j] for j in chosen]
                masks=[all_masks[j] for j in chosen]
                matrices=[all_matrices[j] for j in chosen]
            else:
                selected=candidates
                masks,matrices=all_masks,all_matrices
            result,hull=reconstruct(masks,matrices,bounds,resolution)
            break
        except ValueError as exc:
            if 'touches bounds' not in str(exc):
                if not coherence or 'silhouettes disagree beyond tolerance' not in str(exc):raise
                if multiplier==multipliers[-1]:raise
    if result is None:raise ValueError('Could not bound the full subject from silhouettes')
    stage={'hull':hull,'hull_views':selected,'dense_pairs':[],'dense_status':'disabled' if not detail else 'insufficient_evidence'}
    if selection_report is not None:
        rejected=[candidates[v['view']] for v in selection_report['rejected_incoherent']]
        stage['silhouette_selection']={**selection_report,'candidate_photo_indices':candidates,
                                       'rejected_photo_indices':rejected}
        # An inconsistent silhouette must not re-enter through dense stereo.
        ids=[i for i in candidates if i not in rejected]
    # Preserve the original hull as a valid, explicitly labeled lower-detail
    # result if the supplied capture cannot support dense stereo.
    if detail:
        from .human_stereo_inputs import normalize_pair,pair_candidates,next_pair
        options=pair_candidates(ids,cameras,center)
        used=set();left_used=set();accepted=[];pairs=[]
        stage['dense_candidate_pairs']=len(options)
        for _ in range(min(24,len(options))):
            if len(pairs)>=6:break
            chosen=next_pair(options,used,accepted)
            i,j,angle,direction=chosen
            options=[p for p in options if p[:2]!=(i,j)]
            if i in left_used and j in left_used:continue
            for left,right in ((i,j),(j,i)):
                if left in left_used:continue
                W=cameras[left];relative=np.linalg.inv(cameras[right])@W
                calibration={'left_intrinsic':estimates[left]['intrinsics'],'right_intrinsic':estimates[right]['intrinsics'],
                    'left_distortion':[0.]*5,'right_distortion':[0.]*5,'right_from_left_rotation':relative[:3,:3].tolist(),
                    'right_from_left_translation_mm':relative[:3,3].tolist(),'left_camera_to_world':W.tolist()}
                try:
                    normalized,normalization=normalize_pair(rows[left],rows[right],
                        calibration['left_intrinsic'],calibration['right_intrinsic'])
                    (lg,lm,L),(rg,rm,R)=normalized
                    calibration.update(left_intrinsic=L.tolist(),right_intrinsic=R.tolist())
                    images,geo,_=rectify(lg,rg,lm,rm,calibration)
                    world=np.asarray(geo['camera_to_world']);local=(result.vertices-world[:3,3])@world[:3,:3]
                    near=float(local[:,2].min())
                    if near<=1:continue
                    maxdisp=geo['focal_px']*geo['baseline_mm']/near
                    w=images[0].shape[1]
                    disparity=next((d for d in (16,32,64,96,128,192,256) if d>maxdisp*1.1 and w>2*d+16),None)
                    if disparity is None:continue
                    patch,receipt=stereo(*images,geo['focal_px'],geo['baseline_mm'],geo['cx'],geo['cy'],disparity,2)
                    pairs.append({'patch':patch,'camera_to_world':world,'focal_px':geo['focal_px'],'cx':geo['cx'],'cy':geo['cy'],'step':2})
                    stage['dense_pairs'].append({'views':[left,right],'depth_samples':receipt['valid_depth_pixels'],
                        'baseline_angle_deg':angle,'normalization':normalization})
                    left_used.add(left);used.update((left,right));accepted.append(direction);break
                except (ValueError,cv2.error):continue
        if len(pairs)>=2:
            try:
                # Apply bounded adaptive detail followed by repeated fixed-ray
                # checks. Do not accept a surface just because the training
                # normal offsets improved: each camera's depth residual and
                # the original closed-volume topology must also pass.
                improved,receipt=refine_iterative(result,pairs,8.,3.,2,iterations=3,
                    adaptive_detail={'passes':2,'face_budget':250000,'residual_mm':1.})
                if receipt['accepted_iterations']>0 and improved.is_volume:
                    result=improved;stage.update(dense_status='accepted',dense_refinement=receipt)
                else:stage['dense_status']='no_accepted_improvement'
            except ValueError as exc:stage.update(dense_status='rejected',dense_reason=str(exc))
    return result,stage


def execute(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated reconstruction')
    photos=req.get('images');rows=_load(photos,req.get('masks'))
    neutral=req.get('neutral_indices')
    if not isinstance(neutral,list) or len(neutral)<3 or any(type(i) is not int or not 0<=i<len(rows) for i in neutral) or len(set(neutral))!=len(neutral):
        raise ValueError('Select at least three same-expression, static-shape views')
    stable=req.get('stable_labels')
    if not isinstance(stable,list) or not 12<=len(stable)<=64 or any(not isinstance(k,str) or not k for k in stable) or len(set(stable))!=len(stable):
        raise ValueError('Supply 12–64 stable anatomical landmark labels')
    _segment(rows,photos,neutral)
    observations=req.get('observations')
    if observations is None:
        from .face_observations import detect
        detected=detect({'images':photos,'allow_estimate':True})['views']
        observations=[v['candidates'] for v in detected]
        origin='automatic_local_landmark_candidates'
    else:origin='supplied_observations'
    if not isinstance(observations,list) or len(observations)!=len(rows) or any(not isinstance(o,dict) for o in observations):
        raise ValueError('Supply one landmark dictionary per image')
    # Metadata-backed sparse views can now pass the independent pose
    # holdout in auto_camera; do not discard them before that check.
    eligible=[i for i,o in enumerate(observations)
              if len(set(o)&set(stable))>=12 or
              (len(set(o)&set(stable))>=8 and rows[i]['hint']['focal_px_prior'] is not None)]
    if len(eligible)<3:raise ValueError('Fewer than three views have adequate stable landmark evidence')
    views=[{**rows[i]['hint'],'observations':{k:p for k,p in observations[i].items() if k in stable}} for i in eligible]
    from .auto_camera import auto_bootstrap
    report=auto_bootstrap(views,stable,[j for j,i in enumerate(eligible) if i in neutral],[],req.get('max_error_px',2.))
    for v in report['views']:v['view']=eligible[v['view']]
    for v in report['camera_estimates']:v['view']=eligible[v['view']]
    coherence=req.get('silhouette_coherence',True)
    if type(coherence) is not bool:raise ValueError('Invalid silhouette coherence option')
    expression=None
    if origin=='automatic_local_landmark_candidates':
        from .expression_screen import assess
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        estimates={v['view']:v for v in report['camera_estimates'] if v['accepted']}
        ids=[i for i in neutral if i in projections and i in estimates]
        if len(ids)>=4:
            cameras={i:_camera(projections[i],estimates[i]['intrinsics']) for i in ids}
            center=np.mean(list(report['fixed_anchors'].values()),axis=0)
            refs=_spread(ids,cameras,center,limit=12)
            expression=assess(observations,projections,ids,refs,stable,req.get('max_error_px',2.))
            neutral=[i for i in neutral if i not in expression['rejected_surface_views']]
    mesh,stage=build_surface(rows,report,neutral,req.get('resolution',128),req.get('dense_detail',True) is True,coherence)
    if expression is not None:stage['expression_consistency']=expression
    if not mesh.is_volume:raise ValueError('No closed positive-volume model generated')
    from .generation import reconstruction_quality
    from .hybrid import MAX_MESH_BYTES
    extent=float(max(mesh.extents));bounds=mesh.bounds.tolist()
    mesh.visual=trimesh.visual.ColorVisuals(mesh=mesh)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=mesh.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Generated mesh exceeds native CAD byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Generated model failed native CAD reload')
    return {'kind':'human_generate','glb':base64.b64encode(data).decode(),'artifact_sha256':_digest(data),
        'source_hashes':[row['sha256'] for row in rows],'source_sha256':_digest(''.join(row['sha256'] for row in rows).encode()),'estimated':True,'native_import':True,'geometry_only':True,
        'scale_calibrated':False,'relative_longest_extent':extent,'relative_bounds':bounds,'quality':quality,
        'reconstruction':{'method':'local_photo_camera_hull_dense_pipeline','observation_origin':origin,
            'camera_estimates':report['camera_estimates'],'accepted_pose_views':[v['view'] for v in report['views'] if v['accepted']],
            'mask_sources':[row['mask_source'] for row in rows],**stage,
            # Stable anchors in the relative_bounds frame, so the mesh can be
            # checked against an independent reference (human_fidelity).
            'alignment_landmarks':{k:[float(x) for x in p] for k,p in report['fixed_anchors'].items()},
            'limitations':'Same static shape and expression for surface views; estimated intrinsics, no physical scale, no verified exact likeness. Silhouette-only unless dense evidence is accepted.'}}
