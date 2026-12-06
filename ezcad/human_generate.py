"""Local geometry-only photo-to-mesh orchestration.

The initial subject is reconstructed from full, expression-compatible silhouettes.
Dense stereo refines only supported surface regions. All image processing is transient.
"""
import base64
import hashlib
import io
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
    from .human_runtime import verified,available,foreground_session,foreground_mask
    if verified('u2net.onnx') is not None and available('onnxruntime'):
        session=foreground_session()
        for i in missing:
            with Image.open(io.BytesIO(base64.b64decode(photos[i],validate=True))) as image:
                fg=foreground_mask(session,image)
            if fg.shape!=rows[i]['gray'].shape or not fg.any() or fg.all():raise ValueError('Foreground segmentation failed')
            rows[i].update(mask=fg,mask_source='local_u2net')
        return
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


def build_surface(rows,report,neutral_indices,resolution=128,detail=True,coherence=True,scope='head'):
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
            if scope=='body':
                from .body_grid import tight_reconstruction
                result,hull=tight_reconstruction(masks,matrices,bounds,resolution,report['fixed_anchors'])
            else:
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
        stage['hull_view_selection']={'method':selection_report['method'],'selected':list(selected),
            'rejected_incoherent':rejected,'candidates':list(candidates)}
    else:
        stage['hull_view_selection']={'method':'direction_spread','selected':list(selected),
            'rejected_incoherent':[],'candidates':list(candidates),
            'reason':'silhouette coherence selection disabled'}
    # Preserve the original hull as a valid, explicitly labeled lower-detail
    # result if the supplied capture cannot support dense stereo.
    if detail:
        # Try photo-consistency only on coherent, unclipped views; retain the
        # existing normalized stereo path when evidence is insufficient.
        from .photo_refine import refine as photo_refine
        try:
            improved,receipt=photo_refine(result,[{'gray':rows[i]['gray'],'mask':rows[i]['mask'],'projection':projections[i]} for i in ids])
            evidence=receipt.pop('vertex_evidence')
            result=improved
            stage.update(dense_status='accepted',dense_method='multi_view_photo_consistency',dense_refinement=receipt,
                         surface_evidence={'observed_vertices':int((evidence=='observed').sum()),'inferred_vertices':int((evidence=='inferred').sum())})
            detail=False
        except (ValueError,cv2.error,np.linalg.LinAlgError) as exc:
            stage['multi_view_dense_reason']=str(exc)[:400]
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
    scope=req.get('scope','head')
    if scope not in ('head','body'):raise ValueError('Choose head or full-body reconstruction')
    figure=req.get('action_figure')
    if figure is not None:
        if scope!='body' or not isinstance(figure,dict) or set(figure)!={'height_inches'}:
            raise ValueError('Action Figure requires body scope and a finished height')
        height=figure['height_inches']
        if type(height) not in (int,float) or not np.isfinite(height) or not 2<=height<=12:
            raise ValueError('Choose a 2–12 inch finished figure height')
        req={**req,'auto_detail':True,'combined_repair':True}

    if 'anatomical_prior' in req and scope!='body':raise ValueError('Anatomical reference option requires body mode')
    if 'skeletal_pose_groups' in req and scope!='body':raise ValueError('Skeletal pose groups require body mode')
    reference_candidate=None
    gap_candidate=None
    feature_candidate=None
    removal_candidate=None
    combined_candidate=None
    fine_candidate=None
    joint_candidate=None
    photos=req.get('images');rows=_load(photos,req.get('masks'))
    neutral=req.get('neutral_indices')
    if not isinstance(neutral,list) or len(neutral)<3 or any(type(i) is not int or not 0<=i<len(rows) for i in neutral) or len(set(neutral))!=len(neutral):
        raise ValueError('Select at least three same-expression, static-shape views')
    joint_groups=req.get('joint_pose_groups',[])
    if not isinstance(joint_groups,list) or len(joint_groups)>12:raise ValueError('Choose at most twelve articulated segment groups')
    joint_extras=set()
    for group in joint_groups:
        if not isinstance(group,dict) or not isinstance(group.get('posed_views'),list):
            raise ValueError('Invalid articulated segment group')
        for view in group['posed_views']:
            i=view.get('view') if isinstance(view,dict) else None
            if type(i) is not int or not 0<=i<len(rows) or i in neutral:
                raise ValueError('Articulated pose views must be separate from canonical views')
            joint_extras.add(i)
    closeup_specs=req.get('detail_closeups',[])
    if not isinstance(closeup_specs,list) or len(closeup_specs)>12:raise ValueError('Choose at most twelve detail close-ups')
    closeups={}
    for spec in closeup_specs:
        if not isinstance(spec,dict):raise ValueError('Invalid close-up specification')
        i=spec.get('view')
        if type(i) is not int or not 0<=i<len(rows) or i in neutral or i in closeups or i in joint_extras:
            raise ValueError('Close-up indices must be distinct from canonical surface views')
        if spec.get('hand_side') not in (None,'left','right'):raise ValueError('Invalid close-up hand side')
        closeups[i]=spec
    auto_closeups=req.get('auto_closeups',False)
    if type(auto_closeups) is not bool:raise ValueError('Invalid automatic close-up option')
    if auto_closeups:
        # The opt-in confirms that unselected photos depict the same static
        # shape. Do not silently reinterpret expression/pose variation.
        for i in range(len(rows)):
            if i not in neutral and i not in closeups and i not in joint_extras and len(closeups)<12:
                closeups[i]={'view':i,'same_pose_reviewed':True,'automatic':True}
    normalize_pose=req.get('normalize_pose',False)
    if type(normalize_pose) is not bool:raise ValueError('Invalid regional pose normalization option')
    if normalize_pose and (auto_closeups or closeups):
        raise ValueError('Choose same-pose close-up fusion or alternate-pose regional fusion')
    pose_extras=[i for i in range(len(rows)) if i not in neutral and i not in joint_extras][:12] if normalize_pose else []
    auto_detail=req.get('auto_detail',False)
    if type(auto_detail) is not bool:raise ValueError('Invalid automatic detail option')
    from .body_observations import LABELS as BODY_LABELS
    stable=req.get('stable_labels',list(BODY_LABELS) if scope=='body' else None)
    if not isinstance(stable,list) or not 12<=len(stable)<=64 or any(not isinstance(k,str) or not k for k in stable) or len(set(stable))!=len(stable):
        raise ValueError('Supply 12–64 stable anatomical landmark labels')
    _segment(rows,photos,neutral)
    observations=req.get('observations')
    reviewed_detail=None
    if 'landmark_review' in req:
        if observations is not None or 'detail_observations' in req:raise ValueError('Choose reviewed or separately supplied landmarks, not both')
        from .landmark_review import validate as validate_review
        observations,reviewed_detail=validate_review(req['landmark_review'],rows,scope)
    if observations is None:
        if scope=='body':
            from .body_observations import detect
            origin='automatic_local_body_landmark_candidates'
        else:
            from .face_observations import detect
            origin='automatic_local_landmark_candidates'
        detected=detect({'images':photos,'allow_estimate':True})['views']
        observations=[v['candidates'] if scope=='head' else {k:p for k,p in v['candidates'].items() if k in stable} for v in detected]
    else:origin='manual_reviewed_observations' if reviewed_detail is not None else 'supplied_observations'
    if not isinstance(observations,list) or len(observations)!=len(rows) or any(not isinstance(o,dict) for o in observations):
        raise ValueError('Supply one landmark dictionary per image')
    # Metadata-backed sparse views can now pass the independent pose
    # holdout in auto_camera; do not discard them before that check.
    eligible=[i for i,o in enumerate(observations)
              if len(set(o)&set(stable))>=12 or
              (len(set(o)&set(stable))>=8 and rows[i]['hint']['focal_px_prior'] is not None)]
    # Unlike head expression changes, arbitrary limb movement invalidates a
    # global rigid-pose solve. Only the reviewed same-pose group seeds body cameras.
    eligible=[i for i in eligible if i not in closeups and i not in pose_extras and i not in joint_extras]
    if scope=='body' or normalize_pose:eligible=[i for i in eligible if i in neutral]
    if len(eligible)<3:raise ValueError('Fewer than three views have adequate stable landmark evidence')
    views=[{**rows[i]['hint'],'observations':{k:p for k,p in observations[i].items() if k in stable}} for i in eligible]
    from .auto_camera import auto_bootstrap
    reference_fallback=req.get('face_reference_fallback',True)
    if type(reference_fallback) is not bool:raise ValueError('Invalid face reference fallback option')
    shared_focal=req.get('shared_focal','auto')
    if shared_focal not in ('auto',True,False):raise ValueError('Invalid shared focal option')
    local_neutral=[j for j,i in enumerate(eligible) if i in neutral]
    body_fallback=req.get('body_reference_fallback',True)
    if type(body_fallback) is not bool:raise ValueError('Invalid body reference fallback option')
    try:
        report=auto_bootstrap(views,stable,local_neutral,[],req.get('max_error_px',2.),shared_focal)
    except (ValueError,cv2.error) as exc:
        if shared_focal is True or not (reference_fallback if scope=='head' else body_fallback):raise
        if scope=='body':
            from .body_reference_camera import initialize
        else:
            from .face_reference_camera import initialize
        try:
            report=initialize(views,stable,local_neutral,req.get('max_error_px',2.))
        except (ValueError,cv2.error,np.linalg.LinAlgError) as failure:
            raise ValueError(str(exc)+'; reference initialization: '+str(failure)) from failure
        report['reference_initialization']['original_failure']=str(exc)[:800]
        report['reference_initialization']['selected_views']=[eligible[j] for j in report['reference_initialization']['selected_views']]
        if 'rejected_views' in report['reference_initialization']:
            report['reference_initialization']['rejected_views']={str(eligible[int(j)]):reason
                for j,reason in report['reference_initialization']['rejected_views'].items()}
    # A shared-focal view can pass canonical PnP but fail independent camera
    # consensus. It must not re-enter via pose, fine features or the receipt.
    accepted_cameras={v['view'] for v in report['camera_estimates'] if v['accepted']}
    for v in report['views']:
        if v['accepted'] and v['view'] not in accepted_cameras:
            v['accepted']=False
            v['reason']='camera consensus rejected view'
        v['view']=eligible[v['view']]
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
    pose=None
    if scope=='body':
        from .body_observations import screen,joint_candidates
        # Reference-seeded body cameras report the detector-scale tolerance
        # they were validated at; regional screening must use the same scale.
        pose=screen(observations,report,neutral,max(req.get('max_error_px',2.),report.get('effective_tolerance_px',0.)))
        neutral=[i for i in neutral if i not in pose['rejected_surface_views']]
    mesh,stage=build_surface(rows,report,neutral,req.get('resolution',128),req.get('dense_detail',True) is True,coherence,scope)
    if expression is not None:stage['expression_consistency']=expression
    if 'reference_initialization' in report:stage['reference_camera_initialization']=report['reference_initialization']
    stage['camera_model']=report.get('camera_model','reference_initialized' if 'reference_initialization' in report else 'per_view')
    if 'shared_focal' in report:stage['shared_focal']=report['shared_focal']
    if report.get('shared_focal_fallback'):stage['shared_focal_fallback']=report['shared_focal_fallback']
    if pose is not None:
        from .anatomy_reference import reference
        stage['body_pose_consistency']=pose
        stage['articulation_landmark_candidates']=joint_candidates(report)
        selected=stage['hull_views']
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        prepared=[_downsample(rows[i],projections[i]) for i in selected]
        masks,matrices=zip(*prepared)
        stage['anatomical_reference']=reference(report['fixed_anchors'],masks,matrices,req.get('confirmed_absent_regions'))

    if 'skeletal_pose_groups' in req:
        from .skeletal_pose import evaluate_groups
        groups=req['skeletal_pose_groups']
        allowed=set(range(len(rows)))-set(req['neutral_indices'])-set(closeups)
        # Only explicit alternate-pose groups with supplied common-frame
        # camera matrices enter the joint solver. Never use their masks for hull.
        missing=[i for i in allowed if rows[i]['mask'] is None]
        if missing:
            try:_segment(rows,photos,missing)
            except (ValueError,cv2.error):pass
        if isinstance(groups,list) and len(groups)<=4:
            from .body_reference_camera import register_group
            prepared_groups=[]
            for group in groups:
                if not isinstance(group,dict) or 'projections' in group or group.get('same_alternate_pose_reviewed') is not True:
                    prepared_groups.append(group);continue
                # No supplied cameras: solve the group independently and
                # register it to the canonical subject by its torso.
                ids=group.get('views')
                if not isinstance(ids,list) or not 3<=len(ids)<=12 or any(type(i) is not int or i not in allowed for i in ids) or len(set(ids))!=len(ids):
                    raise ValueError('Require distinct noncanonical alternate pose views')
                hinted=[{**rows[i]['hint'],'observations':observations[i]} for i in range(len(rows))]
                try:
                    cams,receipt=register_group(hinted,stable,ids,report['fixed_anchors'],req.get('max_error_px',2.))
                except (ValueError,cv2.error,np.linalg.LinAlgError) as exc:
                    stage.setdefault('skeletal_pose_camera_failures',[]).append({'views':ids,'reason':str(exc)[:400]})
                    continue
                kept=[i for i in ids if i in cams]
                if len(kept)<3:
                    stage.setdefault('skeletal_pose_camera_failures',[]).append({'views':ids,'reason':'fewer than three registered views'})
                    continue
                prepared_groups.append({**group,'views':kept,'projections':[cams[i] for i in kept],
                    'effective_tolerance_px':receipt['effective_tolerance_px'],'camera_estimation':receipt})
            groups=prepared_groups
        stage['skeletal_pose_normalization']=evaluate_groups(groups,report['fixed_anchors'],observations,
            [r['mask'] for r in rows],allowed,float(max(mesh.extents)),req.get('max_error_px',2.))
    if reviewed_detail is not None or 'detail_observations' in req or auto_detail or closeups or normalize_pose:
        from .anatomical_features import reconstruct
        from .body_prior_fit import silhouette_scores
        from .body_contour_refine import refine
        selected=stage['hull_views']
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        extent=float(max(mesh.extents))
        detail=reviewed_detail if reviewed_detail is not None else req.get('detail_observations',[{} for _ in photos])
        if not isinstance(detail,list) or len(detail)!=len(photos) or any(not isinstance(r,dict) for r in detail):
            raise ValueError('Supply fine-feature dictionaries for every capture')
        if reviewed_detail is None and (auto_detail or auto_closeups or normalize_pose):
            from .fine_feature_observations import detect
            try:
                detected,detector_receipt=detect(photos,observations,[*selected,*closeups,*pose_extras],
                    {i:s['hand_side'] for i,s in closeups.items() if s.get('hand_side')})
                detail=[{**a,**b} for a,b in zip(detected,detail)]
                stage['fine_feature_detection']=detector_receipt
            except (ValueError,RuntimeError,ImportError,OSError,cv2.error) as exc:
                stage['fine_feature_detection']={'status':'optional_detection_failed','reason':str(exc)}
        if closeups:
            for i,spec in list(closeups.items()):
                if spec.get('automatic') is True:
                    closeups[i]={**spec,'coarse_observations':observations[i],
                        'canonical_observations':[{**observations[j],**detail[j]} for j in selected],
                        'focal_px_prior':rows[i]['hint']['focal_px_prior']}
            from .detail_closeup import fuse
            # Optional close-ups without masks cannot invalidate a full-body reconstruction.
            missing=[i for i in closeups if rows[i]['mask'] is None]
            if missing:
                try:_segment(rows,photos,missing)
                except (ValueError,cv2.error):pass
            features=fuse(detail,projections,[r['mask'] for r in rows],selected,extent,
                          closeups,report['fixed_anchors'],req.get('max_error_px',2.))
        else:
            features=reconstruct(detail,projections,[r['mask'] for r in rows],
                                 selected,extent,req.get('max_error_px',2.))
        if normalize_pose:
            from .region_pose_normalize import fuse_regions
            missing=[i for i in pose_extras if rows[i]['mask'] is None]
            if missing:
                try:_segment(rows,photos,missing)
                except (ValueError,cv2.error):pass
            try:
                features=fuse_regions(features,detail,observations,projections,
                    [r['mask'] for r in rows],selected,pose_extras,report['fixed_anchors'],
                    [r['hint']['focal_px_prior'] for r in rows],extent,req.get('max_error_px',2.))
            except (ValueError,TypeError,KeyError,np.linalg.LinAlgError,cv2.error) as exc:
                features['pose_normalization']={'accepted':False,'reason':str(exc),
                    'canonical_landmarks_modified':False,'alternate_pose_used_for_global_hull':False}
        stage['fine_anatomical_features']=features
        if reviewed_detail is not None:stage['landmark_review']={'applied':True,'coarse_counts':[len(o) for o in observations],'detail_counts':[len(o) for o in reviewed_detail],'automatic_reinsertion':False}
        # Fine observations never change the global pose solve. Return a separate
        # optional surface candidate only if the contour gates accept the trial.
        if len(features['landmarks'])>=2:
            prepared=[_downsample(rows[i],projections[i]) for i in selected]
            masks,matrices=zip(*prepared)
            points=features['landmarks']
            try:
                baseline=silhouette_scores(mesh,masks,matrices,points)
                trial,_,receipt=refine(mesh,masks,matrices,points,
                    list(report['fixed_anchors'].values()),baseline,extent)
                features['surface_refinement']=receipt
                if receipt['accepted']:
                    from .hybrid import MAX_MESH_BYTES
                    from .generation import reconstruction_quality
                    trial=trial.copy()
                    trial.visual=trimesh.visual.ColorVisuals(mesh=trial)
                    trial.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                    fine_data=trial.export(file_type='glb')
                    if len(fine_data)>MAX_MESH_BYTES:raise ValueError('Fine feature candidate exceeds native byte budget')
                    fine_quality=reconstruction_quality(fine_data)
                    if not fine_quality['watertight'] or fine_quality['volume_mm3'] is None:
                        raise ValueError('Fine feature candidate failed native reload')
                    fine_candidate={'glb':base64.b64encode(fine_data).decode(),
                        'artifact_sha256':_digest(fine_data),'estimated':True,'native_import':True,
                        'geometry_only':True,'quality':fine_quality}
            except (ValueError,TypeError,KeyError,np.linalg.LinAlgError,cv2.error) as exc:
                features['surface_refinement']={'accepted':False,'reason':str(exc)}
        features['observed_reconstruction_replaced']=False
    if joint_groups:
        from .joint_pose_groups import evaluate
        missing=[i for i in sorted(joint_extras) if rows[i]['mask'] is None]
        if missing:
            try:_segment(rows,photos,missing)
            except (ValueError,cv2.error):pass
        canonical=stage['hull_views']
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        anchors={**report['fixed_anchors'],**stage.get('fine_anatomical_features',{}).get('landmarks',{})}
        stage['joint_pose_evidence']=evaluate(joint_groups,anchors,canonical,projections,
                                             [r['mask'] for r in rows],req.get('max_error_px',2.))
        if any(g.get('dense_surface_auto') is True for g in joint_groups):
            from .joint_dense_correspondence import extract
            stage['joint_pose_evidence']['dense_correspondences']=extract(mesh,joint_groups,
                stage['joint_pose_evidence']['segments'],anchors,projections,rows,float(max(mesh.extents)))
        if any(r.get('surface_blend_reviewed') for r in stage['joint_pose_evidence']['segments']):
            from .joint_surface_blend import blend
            from .body_prior_fit import silhouette_scores,regional_gate
            joint_report={'accepted':False}
            try:
                trial,joint_report=blend(mesh,stage['joint_pose_evidence']['segments'],anchors,float(max(mesh.extents)))
                if joint_report['accepted']:
                    prepared=[_downsample(rows[i],projections[i]) for i in canonical]
                    masks,matrices=zip(*prepared)
                    old=silhouette_scores(mesh,masks,matrices,anchors)
                    new=silhouette_scores(trial,masks,matrices,anchors)
                    if (any(y['iou']<x['iou']-.002 or y['missing_fraction']>x['missing_fraction']+.002 or
                            y['excess_fraction']>x['excess_fraction']+.002 for x,y in zip(old,new)) or
                        any(r['status']=='conflict' for r in regional_gate(old,new).values())):
                        joint_report.update(accepted=False,reason='canonical_silhouette_regression')
                    else:
                        from .hybrid import MAX_MESH_BYTES
                        from .generation import reconstruction_quality
                        trial=trial.copy();trial.visual=trimesh.visual.ColorVisuals(mesh=trial)
                        trial.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                        joint_data=trial.export(file_type='glb')
                        if len(joint_data)>MAX_MESH_BYTES:raise ValueError('Joint surface candidate exceeds native byte budget')
                        joint_quality=reconstruction_quality(joint_data)
                        if not joint_quality['watertight'] or joint_quality['volume_mm3'] is None:
                            raise ValueError('Joint surface candidate failed native reload')
                        joint_candidate={'glb':base64.b64encode(joint_data).decode(),'artifact_sha256':_digest(joint_data),
                            'estimated':True,'native_import':True,'geometry_only':True,'quality':joint_quality}
            except (ValueError,TypeError,KeyError,np.linalg.LinAlgError,cv2.error) as exc:
                joint_report.update(accepted=False,reason=str(exc))
            stage['joint_pose_evidence']['surface_blending']=joint_report
    if pose is not None and 'anatomical_prior' in req:
        from .body_prior_candidate import optional_candidate
        from .anatomical_feature_completion import FEATURES
        gap_enabled=req.get('gap_completion',True)
        feature_enabled=req.get('feature_completion',True)
        removal_enabled=req.get('gap_removal',True)
        combined_enabled=req.get('combined_repair',True)
        absent=req.get('confirmed_absent_features',[])
        if any(type(x) is not bool for x in (gap_enabled,feature_enabled,removal_enabled,combined_enabled)):
            raise ValueError('Invalid anatomical completion option')
        if not isinstance(absent,list) or any(not isinstance(k,str) or k not in FEATURES for k in absent) or len(set(absent))!=len(absent):
            raise ValueError('Invalid confirmed absent anatomical features')
        selected=stage['hull_views']
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        masks,matrices=zip(*[_downsample(rows[i],projections[i]) for i in selected])
        # Only canonical, independently triangulated landmarks may authorize
        # a topology repair. Alternate-pose estimates cannot do so.
        fine=stage.get('fine_anatomical_features',{})
        supported={}
        for k,v in fine.get('landmarks',{}).items():
            e=fine.get('evidence',{}).get(k,{})
            ids=set(e.get('views',[]))
            if e.get('status')=='triangulated_estimate' and len(ids)>=3 and ids<=set(selected) and e.get('holdout_view') in selected:
                supported[k]=v
        reference_candidate=optional_candidate(req['anatomical_prior'],report,masks,matrices,
            req.get('confirmed_absent_regions'),observed_mesh=mesh,feature_anchors=supported if feature_enabled else None,
            feature_absent=absent,gap_enabled=gap_enabled,
            removal_anchors={**report['fixed_anchors'],**supported} if removal_enabled else None,combined=combined_enabled)
        gap_candidate=reference_candidate.pop('gap_completion_candidate',None)
        feature_candidate=reference_candidate.pop('feature_completion_candidate',None)
        removal_candidate=reference_candidate.pop('gap_removal_candidate',None)
        combined_candidate=reference_candidate.pop('combined_repair_candidate',None)
    # Coverage is diagnostic only: it cannot turn an inferred surface into
    # measured depth or reintroduce rejected/alternate-pose views.
    if req.get('surface_coverage',True) is not False:
        from .surface_coverage import evaluate as coverage
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        rejected=set(stage.get('silhouette_selection',{}).get('rejected_photo_indices',[]))
        # Use only selected hull views until other candidate silhouettes have
        # been independently qualified for full-subject coverage.
        selected=[i for i in stage['hull_views'] if i not in rejected]
        try:
            stage['surface_coverage']=coverage(mesh,rows,projections,selected,report['fixed_anchors'])
        except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
            stage['surface_coverage']={'status':'unavailable','reason':str(exc),'depth_measured_by_this_check':False}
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
    result={'kind':'human_generate','scope':scope,**({'combined_repair_candidate':combined_candidate} if combined_candidate is not None else {}),**({'gap_removal_candidate':removal_candidate} if removal_candidate is not None else {}),**({'feature_completion_candidate':feature_candidate} if feature_candidate is not None else {}),**({'gap_completion_candidate':gap_candidate} if gap_candidate is not None else {}),**({'joint_surface_candidate':joint_candidate} if joint_candidate is not None else {}),**({'fine_feature_candidate':fine_candidate} if fine_candidate is not None else {}),**({'reference_candidate':reference_candidate} if reference_candidate is not None else {}),'glb':base64.b64encode(data).decode(),'artifact_sha256':_digest(data),
        'source_hashes':[row['sha256'] for row in rows],'source_sha256':_digest(''.join(row['sha256'] for row in rows).encode()),'estimated':True,'native_import':True,'geometry_only':True,
        'scale_calibrated':False,'relative_longest_extent':extent,'relative_bounds':bounds,'quality':quality,
        'reconstruction':{'method':'local_photo_camera_hull_dense_pipeline','observation_origin':origin,
            'camera_estimates':report['camera_estimates'],'accepted_pose_views':[v['view'] for v in report['views'] if v['accepted']],
            'mask_sources':[row['mask_source'] for row in rows],**stage,
            # Stable anchors in the relative_bounds frame, so the mesh can be
            # checked against an independent reference (human_fidelity).
            'alignment_landmarks':{k:[float(x) for x in p] for k,p in report['fixed_anchors'].items()},
            'limitations':'Same static shape and expression for surface views; estimated intrinsics, no physical scale, no verified exact likeness. Silhouette-only unless dense evidence is accepted.'}}

    if figure is not None:
        from .action_figure import candidate
        projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
        try:result['action_figure_candidate']=candidate(result,rows,projections,stage['hull_views'],figure['height_inches'])
        except (ValueError,TypeError,KeyError,RuntimeError,ImportError,np.linalg.LinAlgError,cv2.error) as exc:
            result['action_figure_candidate']={'available':False,'reason':str(exc)}
    return result
