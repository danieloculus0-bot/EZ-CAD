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


WORK_MAX_SIDE=3072


def _normalize(photos):
    """Phone photos as they come: apply the EXIF rotation, bound the size to
    WORK_MAX_SIDE, keep the lens EXIF (35 mm focal prior) with orientation
    reset. Returns (photos, receipt); unchanged photos keep their bytes."""
    from PIL import ImageOps
    out=[];changed=[]
    for i,encoded in enumerate(photos):
        if not isinstance(encoded,str) or len(encoded)>13_333_336:raise ValueError('Photo exceeds input budget')
        raw=base64.b64decode(encoded,validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG'):raise ValueError('Use PNG or JPEG photographs')
            if max(im.size)>12000:raise ValueError('Photo dimensions exceed 12000 px')
            exif=im.getexif();rot=exif.get(274,1)
            if rot==1 and max(im.size)<=WORK_MAX_SIDE:out.append(encoded);continue
            fmt=im.format;fixed=ImageOps.exif_transpose(im)
            if max(fixed.size)>WORK_MAX_SIDE:
                k=WORK_MAX_SIDE/max(fixed.size);fixed=fixed.resize((max(64,round(fixed.width*k)),max(64,round(fixed.height*k))),Image.Resampling.LANCZOS)
            exif[274]=1;buf=io.BytesIO()
            if fmt=='JPEG':fixed.convert('RGB').save(buf,'JPEG',quality=95,exif=exif.tobytes())
            else:fixed.save(buf,'PNG')
            out.append(base64.b64encode(buf.getvalue()).decode());changed.append({'photo':i,'exif_rotation':int(rot),'size':list(fixed.size)})
    return out,changed


def _load(photos, masks, minimum=3):
    if not isinstance(photos,list) or not minimum<=len(photos)<=48:
        raise ValueError(f'Choose {minimum}–48 photographs')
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


def _u2net_masks(weights,photos):
    """u2net foreground masks with onnxruntime only (rembg's preprocessing:
    320x320 LANCZOS, divide by max, ImageNet mean/std; first output map,
    min-max normalised, resized back, threshold 128)."""
    import onnxruntime as ort
    session=ort.InferenceSession(str(weights),providers=['CPUExecutionProvider'])
    name=session.get_inputs()[0].name;mean=np.array([.485,.456,.406]);std=np.array([.229,.224,.225]);out=[]
    for raw in photos:
        with Image.open(io.BytesIO(base64.b64decode(raw,validate=True))) as image:
            image=image.convert('RGB');size=image.size
            a=np.asarray(image.resize((320,320),Image.Resampling.LANCZOS),float);a=a/max(a.max(),1e-12)
        x=((a-mean)/std).transpose(2,0,1)[None].astype(np.float32)
        pred=session.run(None,{name:x})[0][0,0];pred=(pred-pred.min())/max(pred.max()-pred.min(),1e-12)
        mask=Image.fromarray((pred*255).astype(np.uint8),'L').resize(size,Image.Resampling.LANCZOS)
        out.append(np.asarray(mask)>=128)
    return out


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
    # Without it, run the same verified u2net weights through onnxruntime.
    try:from rembg import new_session,remove
    except ImportError:
        try:masks=_u2net_masks(weights,[photos[i] for i in missing])
        except ImportError as exc:raise ValueError('Local foreground runtime unavailable; supply masks or transparent PNGs') from exc
        for i,fg in zip(missing,masks):
            if fg.shape!=rows[i]['gray'].shape or not fg.any() or fg.all():raise ValueError('Foreground segmentation failed')
            rows[i].update(mask=fg,mask_source='local_u2net_onnxruntime')
        return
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


def _select(rows,projections,ids,cameras,center,radius):
    """Choose hull views by silhouette coherence and carving power.

    Estimated poses can be off by a degree or two away from the landmarks;
    one such view carves real material. Leave-one-out silhouette coherence
    (ezcad.view_selection) rejects a minority of incoherent views, then greedy
    carving picks up to 12. If coherence cannot be established, fall back to
    direction spread and say so rather than failing the reconstruction.
    """
    from .view_selection import select_views
    if len(ids)<4:return _spread(ids,cameras,center),{'method':'direction_spread','reason':'fewer than four candidate views'}
    prepared=[_hull_view(rows[i],projections[i]) for i in ids]
    masks,matrices=zip(*prepared)
    bounds=np.array([center-2.4*radius,center+2.4*radius])
    try:
        chosen,receipt=select_views(list(masks),list(matrices),bounds,min(12,len(ids)))
    except ValueError as exc:
        return _spread(ids,cameras,center),{'method':'direction_spread','reason':f'coherence selection unavailable: {exc}'}
    receipt=dict(receipt)
    receipt['rejected_incoherent']=[{**r,'view':ids[r['view']]} for r in receipt['rejected_incoherent']]
    receipt['selected']=[ids[j] for j in chosen]
    for r in receipt['coherence']:r['view']=ids[r['view']]
    receipt.pop('selection_order',None)
    return [ids[j] for j in chosen],receipt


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


def _clipped(mask):
    return bool(mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any())


def _hull_view(row,P,limit=1024):
    """Hull silhouette; a frame-clipped mask is replicate-padded first.

    Beyond the image edge nothing is known, so a subject that touches the
    edge must not be carved there: replicating the edge pixels outward keeps
    the silhouette a conservative constraint instead of discarding the view.
    """
    m=row['mask']
    if _clipped(m):
        h,w=m.shape;pad=round(.2*max(h,w))
        m=cv2.copyMakeBorder(m.astype(np.uint8),pad,pad,pad,pad,cv2.BORDER_REPLICATE).astype(bool)
        P=np.array([[1,0,pad],[0,1,pad],[0,0,1.]])@np.asarray(P,float)
        row={'gray':np.empty(m.shape,np.uint8),'mask':m}
        m,P=_downsample(row,P,limit);m=m.copy()
        # Only the outermost ring, 20% of the frame beyond the real edge, is
        # cleared, so the solver's own unclipped-silhouette rule still holds.
        m[0]=m[-1]=False;m[:,0]=m[:,-1]=False
        return m,P
    return _downsample(row,P,limit)


def build_surface(rows,report,neutral_indices,resolution=128,detail=True,fusion=True,smoothing=True):
    from .visual_hull import reconstruct
    from .dense_surface import reconstruct as stereo
    from .stereo_rectify import rectify
    from .multi_adaptive import refine
    estimates={v['view']:v for v in report['camera_estimates'] if v['accepted']}
    projections={v['view']:np.asarray(v['projection'],dtype=float) for v in report['views'] if v['accepted'] and v['view'] in estimates}
    cameras={i:_camera(P,estimates[i]['intrinsics']) for i,P in projections.items()}
    points=np.array(list(report['fixed_anchors'].values()),dtype=float)
    center=points.mean(0);radius=float(np.max(np.linalg.norm(points-center,axis=1)))
    if not np.isfinite(radius) or radius<=1:raise ValueError('Degenerate reconstruction anchors')
    ids=[i for i in sorted(neutral_indices) if i in projections and rows[i]['mask'] is not None]
    # Require full, unclipped silhouettes. Expressive views may establish rigid
    # camera pose but cannot carve a neutral surface.
    # Frame-clipped silhouettes are kept as conservative constraints
    # (_hull_view); they are no longer discarded.
    clipped=[i for i in ids if _clipped(rows[i]['mask'])]
    if len(ids)<3:raise ValueError('Need three accepted static-expression silhouettes')
    selected,selection=_select(rows,projections,ids,cameras,center,radius)
    prepared=[_hull_view(rows[i],projections[i]) for i in selected]
    masks,matrices=zip(*prepared)
    result=None
    # Infer working volume from sparse subject anchors, expanding only if a
    # silhouette intersection actually reaches a boundary.
    envelope_receipt=None;anatomical=None
    for multiplier in (1.6,2.4,3.5,5.0):
        bounds=np.array([center-multiplier*radius,center+multiplier*radius])
        try:
            result,hull=reconstruct(masks,matrices,bounds,resolution)
            break
        except ValueError as exc:
            if 'touches bounds' not in str(exc) and 'in front of every camera' not in str(exc):raise
            failure=str(exc)
        # Front-hemisphere captures never close the cones behind the head.
        # Bound only the unobserved regions anatomically, at the same size.
        if anatomical is None:
            from .cranial_prior import envelope,frame
            face=report.get('face_prior_points')
            field,envelope_receipt=envelope(report['fixed_anchors'],front_sides=face is not None)
            support=None
            if field is not None and face is not None:
                # A fitted subject face bounds the front, as the cranial
                # envelope bounds the back, and is itself kept solid so
                # imprecise silhouette cones cannot cut creases into it.
                from .face_prior import front_field,face_solid
                fr=frame(report['fixed_anchors']);back=field;front=front_field(face,fr,.01*radius)
                field=lambda p,back=back,front=front:np.minimum(back(p),front(p))
                support=face_solid(face,fr,.25*fr['width'])
                envelope_receipt={**envelope_receipt,'front':'fitted subject face surface','face_solid':'kept against silhouette carving',
                                  'front_sides':'cranial breadth x1.25 for ears; unconstrained above forehead'}
            anatomical=(field,support)
        if anatomical[0] is not None:
            try:
                # Cover the anatomical envelope rather than growing a cube
                # toward the cameras.
                box=getattr(anatomical[0],'extent',None)
                if box is None and envelope_receipt.get('status')=='applied':box=envelope(report['fixed_anchors'],True)[0].extent
                b2=bounds if box is None else np.array([np.minimum(bounds[0],box()[0]),np.maximum(bounds[1],box()[1])])
                result,hull=reconstruct(masks,matrices,b2,resolution,*anatomical);break
            except ValueError as inner:
                envelope_receipt={**envelope_receipt,'status':'failed','reason':str(inner)[:200]}
                if 'touches bounds' not in str(inner):break
        if 'in front of every camera' in failure:break
    if result is None:raise ValueError('Could not bound the full subject from silhouettes')
    if envelope_receipt is not None:hull['anatomical_envelope']=envelope_receipt
    final_evidence=None
    stage={'hull':hull,'hull_views':selected,'frame_clipped_views':clipped,'hull_view_selection':selection,'dense_pairs':[],'dense_status':'disabled' if not detail else 'insufficient_evidence'}
    # Preserve the original hull as a valid, explicitly labeled lower-detail
    # result if the supplied capture cannot support dense stereo.
    if detail and report.get('face_prior_points') is not None and detail!='force':
        # Selfie-like captures (face prior active): the head turns under fixed
        # room light and glasses reflect, so photo-consistency carves false
        # pits. Keep the evidence-fitted face unless dense is forced.
        stage.update(dense_status='skipped',dense_reason='face-prior capture: lighting moves with the head; use dense_detail="force" to override')
        detail=False
    if detail:
        # Primary dense path: multi-view photo-consistency over every accepted
        # unclipped view, carving the conservative hull where photographs agree.
        from .photo_refine import refine as photo_refine
        try:
            improved,receipt=photo_refine(result,[{'gray':rows[i]['gray'],'mask':rows[i]['mask'],'projection':projections[i]} for i in ids])
            evidence=receipt.pop('vertex_evidence')
            result=improved;final_evidence=evidence
            stage.update(dense_status='accepted',dense_method='multi_view_photo_consistency',dense_refinement=receipt,
                         surface_evidence={'observed_vertices':int((evidence=='observed').sum()),'inferred_vertices':int((evidence=='inferred').sum())})
            detail=False
            if fusion:
                # Re-extract from per-view depth maps fused into a signed
                # distance field: finer detail and no folded crease flaps.
                from .depth_fusion import fuse
                try:
                    fused,fusion_receipt=fuse(result,[{'gray':rows[i]['gray'],'mask':rows[i]['mask'],'projection':projections[i]} for i in ids])
                    evidence=fusion_receipt.pop('vertex_evidence')
                    result=fused;final_evidence=evidence
                    stage.update(dense_method='multi_view_photo_consistency+depth_map_sdf_fusion',depth_fusion=fusion_receipt,
                                 surface_evidence={'observed_vertices':int((evidence=='observed').sum()),'inferred_vertices':int((evidence=='inferred').sum())})
                except (ValueError,cv2.error,np.linalg.LinAlgError,MemoryError) as exc:
                    stage['depth_fusion_reason']=str(exc)[:400]
        except (ValueError,cv2.error,np.linalg.LinAlgError) as exc:
            stage['multi_view_dense_reason']=str(exc)[:400]
    if detail:
        options=[]
        for i,j in combinations(ids,2):
            if rows[i]['gray'].shape!=rows[j]['gray'].shape or max(rows[i]['gray'].shape)>2048:continue
            x=cameras[i][:3,3]-center;y=cameras[j][:3,3]-center
            angle=np.degrees(np.arccos(np.clip(x@y/(np.linalg.norm(x)*np.linalg.norm(y)),-1,1)))
            if 4<=angle<=25:options.append((abs(angle-12),i,j))
        used=set();pairs=[]
        for _,i,j in sorted(options)[:24]:
            if len(pairs)>=4:break
            if i in used and j in used:continue
            for left,right in ((i,j),(j,i)):
                W=cameras[left];relative=np.linalg.inv(cameras[right])@W
                calibration={'left_intrinsic':estimates[left]['intrinsics'],'right_intrinsic':estimates[right]['intrinsics'],
                    'left_distortion':[0.]*5,'right_distortion':[0.]*5,'right_from_left_rotation':relative[:3,:3].tolist(),
                    'right_from_left_translation_mm':relative[:3,3].tolist(),'left_camera_to_world':W.tolist()}
                try:
                    images,geo,_=rectify(rows[left]['gray'],rows[right]['gray'],rows[left]['mask'],rows[right]['mask'],calibration)
                    world=np.asarray(geo['camera_to_world']);local=(result.vertices-world[:3,3])@world[:3,:3]
                    near=float(local[:,2].min())
                    if near<=1:continue
                    maxdisp=geo['focal_px']*geo['baseline_mm']/near
                    w=images[0].shape[1]
                    disparity=next((d for d in (16,32,64,96,128,192,256) if d>maxdisp*1.1 and w>2*d+16),None)
                    if disparity is None:continue
                    patch,receipt=stereo(*images,geo['focal_px'],geo['baseline_mm'],geo['cx'],geo['cy'],disparity,2)
                    pairs.append({'patch':patch,'camera_to_world':world,'focal_px':geo['focal_px'],'cx':geo['cx'],'cy':geo['cy'],'step':2})
                    stage['dense_pairs'].append({'views':[left,right],'depth_samples':receipt['valid_depth_pixels']})
                    used.add(left);break
                except (ValueError,cv2.error):continue
        if len(pairs)>=2:
            try:
                improved,receipt=refine(result,pairs,8.,3.,2,passes=1,face_budget=250000,residual_mm=1.)
                if receipt['accepted_step']>0 and improved.is_volume:
                    result=improved;stage.update(dense_status='accepted',dense_refinement=receipt)
                else:stage['dense_status']='no_accepted_improvement'
            except ValueError as exc:stage.update(dense_status='rejected',dense_reason=str(exc))
    parts=result.split(only_watertight=True)
    if len(parts)>1:
        # Floating fragments (mask specks, glasses arms) are not subject
        # geometry: drop disconnected pieces under 0.5% of the total volume.
        total=sum(p.volume for p in parts);keep=[p for p in parts if p.volume>=.005*total]
        stage['removed_fragments']={'count':len(parts)-len(keep),'volume_fraction':float(1-sum(p.volume for p in keep)/total)}
        result=trimesh.util.concatenate(keep) if len(keep)>1 else keep[0];final_evidence=None
    if smoothing:
        # Evidence-weighted refinement: silhouette-only and inferred geometry
        # (staircases, seams, envelope) is smoothed; supported detail is kept.
        from .adaptive_smooth import smooth,strength_from_evidence
        supported=np.zeros(len(result.vertices),bool)
        if final_evidence is not None and len(final_evidence)==len(result.vertices):supported|=final_evidence=='observed'
        face=report.get('face_prior_points')
        if face is not None:
            from .face_prior import surface as face_surface
            from .cranial_prior import frame
            fr=frame(report['fixed_anchors'])
            if fr is not None:
                from scipy.spatial import cKDTree
                samples,_=trimesh.sample.sample_surface(face_surface(face),40000,seed=0)
                dist,_=cKDTree(samples).query(result.vertices)
                supported|=dist<.03*fr['width']
        try:
            result,receipt=smooth(result,strength_from_evidence(result,supported))
            stage['adaptive_refinement']={**receipt,'supported_vertex_fraction':float(supported.mean())}
        except ValueError as exc:stage['adaptive_refinement']={'accepted':False,'reason':str(exc)}
    return result,stage


def _single_view_prior(rows,i,shape,keys):
    """One photograph: the subject template from that photo's 468 points and
    monocular depth (canonical-model scale), camera by PnP with the EXIF focal
    prior or a typical phone lens (~27 mm equivalent)."""
    from .face_prior import subject_template
    try:
        X,info=subject_template([shape])
        h,w=rows[i]['gray'].shape;f=rows[i]['hint']['focal_px_prior'] or .75*max(w,h)
        K=np.array([[f,0,w/2],[0,f,h/2],[0,0,1.]])
        # The template is camera-like (x right, y down, z away): start facing
        # the camera at the distance its width implies, so the solver cannot
        # settle on the mirrored solution behind the camera.
        uv0=shape[:,:2];z0=f*np.ptp(X[:,0])/max(np.ptp(uv0[:,0]),1.)
        t0=np.r_[(uv0.mean(0)-[w/2,h/2])*z0/f,z0]-X.mean(0)
        ok,rv,tv=cv2.solvePnP(np.ascontiguousarray(X),np.ascontiguousarray(uv0),K,None,np.zeros((3,1)),t0.reshape(3,1).copy(),
                              useExtrinsicGuess=True,flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:return None
        R,_=cv2.Rodrigues(rv);P=K@np.c_[R,tv]
        if ((np.c_[X,np.ones(len(X))]@P[2])<=0).any():return None
        uv=np.c_[X,np.ones(len(X))]@P.T;rms=float(np.sqrt(np.mean(np.sum((uv[:,:2]/uv[:,2:]-shape[:,:2])**2,1))))
    except (ValueError,cv2.error,np.linalg.LinAlgError):return None
    return {'views':[{'view':i,'accepted':True,'projection':P.tolist()}],
            'camera_estimates':[{'view':i,'accepted':True,'intrinsics':K.tolist(),'focal_px':float(f),
                                 'focal_method':'exif_prior' if rows[i]['hint']['focal_px_prior'] else 'typical_phone_lens'}],
            'fixed_anchors':{k:X[int(k)].tolist() for k in keys},'face_prior_points':X,
            'face_prior':{'views':1,'reprojection_rms_px':rms,'mode':'single_photograph',
                          'limitations':'Face depth from one photo is a monocular estimate; no cross-view check.'},'landmarks':{}}


def _face_prior_report(rows,full,depths,neutral):
    """Report in the auto_bootstrap shape from the face-mesh prior, or None."""
    from .face_prior import N,subject_template,fit
    if full is None or depths is None:return None
    keys=[str(k) for k in range(N)]
    usable=[i for i in neutral if i<len(full) and all(k in full[i] for k in keys) and all(k in depths[i] for k in keys)]
    if not usable:return None
    shapes=[np.c_[np.array([full[i][k] for k in keys],float),np.array([depths[i][k] for k in keys],float)] for i in usable]
    if len(usable)==1:return _single_view_prior(rows,usable[0],shapes[0],keys)
    try:
        template,info=subject_template(shapes)
        priors=[rows[i]['hint']['focal_px_prior'] for i in usable if rows[i]['hint']['focal_px_prior']]
        cams,X,receipt=fit({i:s[:,:2] for i,s in zip(usable,shapes)},{i:(rows[i]['gray'].shape[1],rows[i]['gray'].shape[0]) for i in usable},
                           template,float(np.median(priors)) if priors else None)
    except (ValueError,cv2.error,np.linalg.LinAlgError):
        return None
    views=[];estimates=[]
    for i in usable:
        if i in cams:
            K,P=cams[i];views.append({'view':i,'accepted':True,'projection':P.tolist()})
            estimates.append({'view':i,'accepted':True,'intrinsics':K.tolist(),'focal_px':float(K[0,0]),'focal_method':'face_prior_shared_focal'})
        else:
            views.append({'view':i,'accepted':False,'reason':receipt['rejected_views'].get(str(i),'rejected')})
            estimates.append({'view':i,'accepted':False})
    receipt['template_spread_mm_median']=float(np.median(info['per_point_spread_mm']))
    return {'views':views,'camera_estimates':estimates,'fixed_anchors':{k:X[int(k)].tolist() for k in keys},
            'face_prior_points':X,'face_prior':receipt,'landmarks':{}}


def _feature_refine(rows,report,observations,neutral,stable):
    """Refine landmark cameras with image features; register landmark-poor views."""
    from .feature_bundle import refine,_triangulate
    est={v['view']:v for v in report['camera_estimates'] if v['accepted']}
    cams={v['view']:(np.asarray(est[v['view']]['intrinsics'],float),np.asarray(v['projection'],float))
          for v in report['views'] if v['accepted'] and v['view'] in est}
    candidates=[i for i in neutral if i not in cams and rows[i]['mask'] is not None]
    masks=[r['mask'] if r['mask'] is not None else np.zeros(r['gray'].shape,bool) for r in rows]
    try:
        refined,receipt=refine([r['gray'] for r in rows],masks,cams,dict(enumerate(observations)),stable,candidates)
    except (ValueError,cv2.error,np.linalg.LinAlgError) as exc:
        return {'accepted':False,'reason':str(exc)[:400]}
    receipt.pop('landmark_points',None)
    if not receipt['accepted']:return receipt
    views={v['view']:v for v in report['views']};estimates={v['view']:v for v in report['camera_estimates']}
    for i,(K,P) in refined.items():
        new=i not in cams
        view=views.get(i)
        if view is None:view={'view':i};report['views'].append(view)
        view.update(accepted=True,projection=P.tolist())
        if new:view['registration']='feature_pnp'
        e=estimates.get(i)
        if e is None:e={'view':i};report['camera_estimates'].append(e)
        e.update(accepted=True,intrinsics=K.tolist(),focal_px=float(K[0,0]),
                 focal_method='feature_bundle_registration' if new else 'feature_bundle_refined')
    # Re-triangulate landmark anchors with the refined cameras.
    for key in list(report['fixed_anchors']):
        seen=[i for i in refined if key in observations[i]]
        if len(seen)>=2:
            X=_triangulate([refined[i][1] for i in seen],[np.asarray(observations[i][key],float) for i in seen])
            if X is not None:report['fixed_anchors'][key]=X.tolist()
    return receipt


def _seeded_surface(rows,photos,report,neutral,options):
    """Seed-first method: local TripoSR mesh from one photo, modified by the
    face-prior points and every accepted silhouette (seed_fit)."""
    from . import seed_fit
    from .face_observations import render_landmarker
    from .generation import photo_mesh
    from .face_prior import N
    if not all(str(k) in report['fixed_anchors'] for k in range(N)):
        raise ValueError('Seeded reconstruction needs the face-mesh prior (all face points)')
    X=np.array([report['fixed_anchors'][str(k)] for k in range(N)],float)
    projections={v['view']:np.asarray(v['projection'],float) for v in report['views'] if v['accepted']}
    ids=[i for i in neutral if i in projections and rows[i]['mask'] is not None]
    if not ids:raise ValueError('Seeded reconstruction needs an accepted silhouette')
    detector=render_landmarker()
    if detector is None:raise ValueError('Seeded reconstruction needs the local landmark model')
    _,_,fwd=seed_fit.head_axes(X)
    def facing(i):   # camera looking most directly at the face
        P=projections[i];C=-np.linalg.solve(P[:,:3],P[:,3]);d=C-X[1];return float(d@fwd/np.linalg.norm(d))
    seed_view=options.get('seed_view')
    if seed_view is None:seed_view=max(ids,key=facing)
    if type(seed_view) is not int or seed_view not in ids:raise ValueError('Seed view must be an accepted static-expression photo')
    # Subject on transparent background: TripoSR places it on gray itself.
    with Image.open(io.BytesIO(base64.b64decode(photos[seed_view],validate=True))) as im:rgba=np.asarray(im.convert('RGBA')).copy()
    rgba[:,:,3]=np.where(rows[seed_view]['mask'],255,0)
    buf=io.BytesIO();Image.fromarray(rgba).save(buf,'PNG')
    import time;t0=time.perf_counter();prep={};seed_source='neural_triposr';seed_check=None;corr_receipt=None
    try:
        data,prep=photo_mesh(buf.getvalue(),allow_estimate=True,resolution=256,device=options.get('device','auto'),
                             return_preparation=True,remove_background=False,geometry_only=False)
        seed=trimesh.load(io.BytesIO(data),file_type='glb',force='mesh',process=False)
        corr,corr_receipt=seed_fit.find_correspondence(seed,detector)
        ok,seed_check=seed_fit.plausibility(seed,corr)
        if not ok:raise ValueError('neural seed is a relief, not a head')
    except (ValueError,RuntimeError,OSError) as exc:
        # Poor photographs or no engine: the anatomical model, warped to the
        # measured face points, is the base instead.
        seed,corr=seed_fit.anatomical_seed(X);seed_source='anatomical_fallback'
        seed_check={**(seed_check or {}),'fallback_reason':str(exc)[:300]}
    t_seed=time.perf_counter()-t0;t_corr=0.
    views=[{'projection':projections[i],'mask':rows[i]['mask']} for i in ids]
    mesh,receipt=seed_fit.fit(seed,corr,X,views)
    receipt.pop('correspondence',None)
    receipt['timing_s'].update(seed_engine=round(t_seed,2),seed_correspondence=round(t_corr,2))
    receipt.update(seed_source=seed_source,seed_check=seed_check,seed_view=seed_view,seed_correspondence=corr_receipt,seed_extraction=prep.get('extraction'),silhouette_views=ids)
    return mesh,{'seed_first':receipt}


def _upright(report):
    """Rotation from the evidence frame to upright (+Z up, face toward -Y),
    when the face prior supplied chin, forehead, cheek and nose points."""
    a=report.get('fixed_anchors',{})
    if 'face_prior' not in report or not all(str(k) in a for k in (1,10,67,109,152,234,297,338,454)):return None
    from .seed_fit import head_axes
    up,_,fwd=head_axes(np.array([a.get(str(k),[0.,0.,0.]) for k in range(468)],float))
    R=np.stack([np.cross(up,fwd),-fwd,up])
    return R if np.isclose(np.linalg.det(R),1,atol=1e-6) else None


def execute(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated reconstruction')
    method=req.get('method','reconstruction')
    if method not in ('reconstruction','seeded'):raise ValueError('Choose reconstruction or seeded method')
    if method=='seeded' and req.get('face_prior','auto') is False:raise ValueError('Seeded reconstruction needs the face prior')
    photos=req.get('images')
    if not isinstance(photos,list):raise ValueError('Choose photographs')
    photos,normalized=_normalize(photos)
    minimum=1 if method=='seeded' else 3
    rows=_load(photos,req.get('masks'),minimum)
    neutral=req.get('neutral_indices')
    if not isinstance(neutral,list) or len(neutral)<minimum or any(type(i) is not int or not 0<=i<len(rows) for i in neutral) or len(set(neutral))!=len(neutral):
        raise ValueError('Select at least three same-expression, static-shape views' if minimum==3 else 'Select at least one surface view')
    stable=req.get('stable_labels')
    if not isinstance(stable,list) or not 12<=len(stable)<=64 or any(not isinstance(k,str) or not k for k in stable) or len(set(stable))!=len(stable):
        raise ValueError('Supply 12–64 stable anatomical landmark labels')
    _segment(rows,photos,neutral)
    observations=req.get('observations');depths=req.get('observation_depths');full=None
    if observations is None:
        from .face_observations import detect
        detected=detect({'images':photos,'allow_estimate':True})['views']
        full=[v['candidates'] for v in detected];depths=[v.get('candidate_depths',{}) for v in detected]
        observations=[{k:p for k,p in v['candidates'].items() if k in stable} for v in detected]
        origin='automatic_local_landmark_candidates'
    else:
        origin='supplied_observations';full=observations
        if depths is not None and (not isinstance(depths,list) or len(depths)!=len(rows) or any(not isinstance(d,dict) for d in depths)):
            raise ValueError('Supply one landmark depth dictionary per image')
        observations=[{k:p for k,p in o.items() if k in stable} for o in observations] if isinstance(observations,list) and all(isinstance(o,dict) for o in observations) else observations
    face_prior=req.get('face_prior','auto')
    if face_prior not in ('auto',True,False):raise ValueError('Invalid face prior option')
    if not isinstance(observations,list) or len(observations)!=len(rows) or any(not isinstance(o,dict) for o in observations):
        raise ValueError('Supply one landmark dictionary per image')
    eligible=[i for i,o in enumerate(observations) if len(set(o)&set(stable))>=12]
    if len(eligible)<3 and method!='seeded':raise ValueError('Fewer than three views have adequate stable landmark evidence')
    views=[{**rows[i]['hint'],'observations':observations[i]} for i in eligible]
    from .auto_camera import auto_bootstrap
    report=None;landmark_failure=None if len(eligible)>=3 else 'fewer than three landmark views'
    if face_prior is not True and len(eligible)>=3:
        try:
            report=auto_bootstrap(views,stable,[j for j,i in enumerate(eligible) if i in neutral],[],req.get('max_error_px',2.))
            for v in report['views']:v['view']=eligible[v['view']]
            for v in report['camera_estimates']:v['view']=eligible[v['view']]
        except (ValueError,cv2.error) as exc:
            if face_prior is False:raise
            landmark_failure=str(exc)[:400]
    rejected=report is not None and any(not v['accepted'] for v in report['views'] if v['view'] in neutral)
    if face_prior is not False and (report is None or rejected or (method=='seeded' and 'face_prior' not in report)):
        # Sparse or uncontrolled captures: fit a subject face shape and
        # cameras from all 468 face-mesh points and monocular depth hints.
        prior=_face_prior_report(rows,full,depths,neutral)
        if prior is not None:
            if report is not None:prior['face_prior']['replaced_landmark_cameras']='landmark solve rejected a photo' if rejected else 'seeded method uses face-prior cameras'
            report=prior
        elif report is None:raise ValueError('Landmark camera estimation failed and the face prior is unavailable: '+(landmark_failure or ''))
    if landmark_failure and 'face_prior' in report:report['face_prior']['landmark_failure']=landmark_failure
    feature_receipt=None
    if req.get('feature_refinement',True) is True:
        feature_receipt=_feature_refine(rows,report,observations,neutral,stable)
    fusion=req.get('depth_fusion',True)
    if type(fusion) is not bool:raise ValueError('Invalid depth fusion option')
    dense=req.get('dense_detail',True)
    if dense not in (True,False,'force'):raise ValueError('Invalid dense detail option')
    seed_failure=None
    if method=='seeded':
        try:
            mesh,stage=_seeded_surface(rows,photos,report,neutral,{k:req[k] for k in ('seed_view','device') if k in req})
            stage.update(dense_status='not_applicable',hull_views=stage['seed_first']['silhouette_views'],method_used='seeded')
        except (ValueError,RuntimeError,OSError) as e:
            # A capture the seed cannot serve (no face on the seed render,
            # engine missing, no accepted silhouettes) still gets a model.
            if req.get('seed_fallback',True) is not True:raise
            seed_failure=str(e);mesh=None
    if seed_failure is not None and len(neutral)<3:
        raise ValueError('The seed could not be fitted and photo reconstruction needs three views: '+seed_failure)
    if method!='seeded' or seed_failure is not None:
        mesh,stage=build_surface(rows,report,neutral,req.get('resolution',128),dense,fusion)
        stage['method_used']='reconstruction'
        if seed_failure is not None:stage['seed_failure']=seed_failure
    if feature_receipt is not None:stage['feature_camera_refinement']=feature_receipt
    if normalized:stage['normalized_photos']=normalized
    if not mesh.is_volume:raise ValueError('No closed positive-volume model generated')
    from .generation import reconstruction_quality
    from .hybrid import MAX_MESH_BYTES
    upright=_upright(report)
    if upright is not None:
        # Face-prior captures: head up along +Z and face toward -Y, so the
        # CAD front view shows the face (rotation only; scale unchanged).
        T=np.eye(4);T[:3,:3]=upright;mesh.apply_transform(T)
        report['fixed_anchors']={k:(upright@np.asarray(p,float)).tolist() for k,p in report['fixed_anchors'].items()}
        stage['output_orientation']={'frame':'upright_face_minus_y','rotation':upright.tolist()}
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
        'reconstruction':{'method':'local_seed_first_neural_then_evidence' if stage.get('method_used')=='seeded' else 'local_photo_camera_hull_dense_pipeline','observation_origin':origin,
            'camera_estimates':report['camera_estimates'],'accepted_pose_views':[v['view'] for v in report['views'] if v['accepted']],
            'mask_sources':[row['mask_source'] for row in rows],**stage,
            **({'face_prior':report['face_prior']} if 'face_prior' in report else {}),
            # Stable anchors in the relative_bounds frame, so the mesh can be
            # checked against an independent reference (human_fidelity).
            'alignment_landmarks':{k:[float(x) for x in p] for k,p in report['fixed_anchors'].items()},
            'limitations':'Same static shape and expression for surface views; estimated intrinsics, no physical scale, no verified exact likeness. Silhouette-only unless dense evidence is accepted.'}}
