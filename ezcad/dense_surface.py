"""Dense metric surface patches from a calibrated, rectified stereo pair."""
import cv2
import numpy as np
import trimesh


def reconstruct(left,right,mask_left,mask_right,focal_px,baseline_mm,cx,cy,disparities=64,step=2):
    left,right=np.asarray(left),np.asarray(right)
    if left.ndim!=2 or left.shape!=right.shape or left.dtype!=np.uint8 or right.dtype!=np.uint8 or min(left.shape)<64 or max(left.shape)>2048:
        raise ValueError('Use equal-size rectified grayscale images, 64–2048 pixels')
    h,w=left.shape
    if type(disparities) is not int or disparities not in (16,32,64,96,128,192,256) or w<=2*disparities+16 or type(step) is not int or step not in (1,2,3,4):raise ValueError('Invalid disparity range or sampling step')
    if any(type(x) not in (float,int) or not np.isfinite(x) for x in (focal_px,baseline_mm,cx,cy)) or not 1<=focal_px<=1e6 or not .1<=baseline_mm<=10000 or not 0<=cx<w or not 0<=cy<h:raise ValueError('Invalid rectified metric calibration')
    masks=[]
    for mask in (mask_left,mask_right):
        m=np.asarray(mask)
        if m.shape!=left.shape or not np.isin(m,[0,1]).all():raise ValueError('Use matched binary subject masks')
        masks.append(cv2.erode(m.astype(np.uint8),np.ones((5,5),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool))
    def matcher(minimum):
        return cv2.StereoSGBM_create(minDisparity=minimum,numDisparities=disparities,blockSize=5,P1=200,P2=800,uniquenessRatio=12,speckleWindowSize=40,speckleRange=2,disp12MaxDiff=1,mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
    dl=matcher(0).compute(left,right).astype(np.float32)/16
    dr=matcher(-disparities).compute(right,left).astype(np.float32)/16
    yy,xx=np.indices(left.shape);xr=np.rint(xx-dl).astype(np.int32);inside=(xr>=0)&(xr<w);xr=np.clip(xr,0,w-1)
    gray=left.astype(np.float32);mean=cv2.blur(gray,(7,7));var=np.maximum(0,cv2.blur(gray*gray,(7,7))-mean*mean)
    valid=masks[0]&masks[1][yy,xr]&inside&(dl>=1)&(dl<disparities)&(dr[yy,xr]>-disparities-1)&(np.abs(dl+dr[yy,xr])<=1)&(var>=25)
    y,x=np.mgrid[0:h:step,0:w:step];good=valid[y,x];d=dl[y,x]
    # No interpolation of missing depths, no cross-discontinuity triangles.
    ids=np.full(good.shape,-1,np.int32);ids[good]=np.arange(good.sum())
    z=focal_px*baseline_mm/d[good];vertices=np.column_stack(((x[good]-cx)*z/focal_px,(y[good]-cy)*z/focal_px,z))
    if len(vertices)<100 or len(vertices)>250000:raise ValueError('Insufficient or over-budget dense depth samples')
    tris=np.concatenate([np.stack([ids[:-1,:-1],ids[1:,:-1],ids[:-1,1:]],axis=-1).reshape(-1,3),np.stack([ids[1:,:-1],ids[1:,1:],ids[:-1,1:]],axis=-1).reshape(-1,3)])
    tris=tris[(tris>=0).all(axis=1)];depth=vertices[tris,2];span=np.ptp(depth,axis=1)
    # Allow modest local slopes, not jumps across occlusions or missing areas.
    keep=span<=np.maximum(.5,2.5*step*depth.min(axis=1)/focal_px)
    tris=tris[keep]
    if not 100<=len(tris)<=250000:raise ValueError('Insufficient or over-budget connected depth patch; adjust sampling')
    mesh=trimesh.Trimesh(vertices=vertices,faces=tris,process=False);mesh.remove_unreferenced_vertices()
    return mesh,{'method':'rectified_stereo_dense_surface','valid_depth_pixels':int(valid.sum()),'mask_pixels':int(masks[0].sum()),'vertices':len(mesh.vertices),'triangles':len(mesh.faces),'median_depth_mm':float(np.median(mesh.vertices[:,2])),'sampling_step_px':step,'watertight':bool(mesh.is_watertight),'physical_scale_verified':False,'limitations':'Rectified calibrated stereo, static expression and matched masks required. Open visible surface only; no inferred hidden geometry or automatic prior fusion.'}


def prepare_pair(req):
    import base64,hashlib,io
    from PIL import Image
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    if req.get('neutral_pair_confirmed') is not True:raise ValueError('Confirm both images show the same static neutral expression')
    images=[];hashes=[];total=0
    for key in ('left','right','mask_left','mask_right'):
        encoded=req.get(key)
        if not isinstance(encoded,str) or len(encoded)>13_333_336:raise ValueError('Image exceeds byte budget')
        raw=base64.b64decode(encoded,validate=True);total+=len(raw)
        if total>32_000_000:raise ValueError('Stereo capture exceeds byte budget')
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG') or min(im.size)<64 or max(im.size)>2048 or im.getexif().get(274,1)!=1:raise ValueError('Use bounded orientation-normalized rectified images')
            is_mask=key.startswith('mask')
            if is_mask and (im.format!='PNG' or im.mode not in ('1','L')):raise ValueError('Use binary PNG masks')
            pixels=np.array(im.convert('L'))
            if is_mask:
                if not np.isin(pixels,[0,255]).all():raise ValueError('Masks must contain only black and white')
                pixels=pixels==255
            images.append(pixels)
        hashes.append(hashlib.sha256(raw).hexdigest())
    rectification=None
    if 'stereo_calibration' in req:
        from .stereo_rectify import rectify
        if any(k in req for k in ('focal_px','baseline_mm','cx','cy','camera_to_world')):
            raise ValueError('Supply either unrectified stereo calibration or existing rectified geometry, not both')
        images,geometry,rectification=rectify(*images,req['stereo_calibration'])
        req={**req,**geometry}
    mesh,report=reconstruct(*images,req.get('focal_px'),req.get('baseline_mm'),req.get('cx'),req.get('cy'),req.get('disparities',64),req.get('step',2))
    if rectification is not None:report['rectification']=rectification
    # Explicit world placement for later fusion; no guessed camera transforms.
    world=np.asarray(req.get('camera_to_world'),dtype=float)
    if world.shape!=(4,4) or not np.isfinite(world).all() or not np.allclose(world[3],[0,0,0,1]) or np.max(abs(world[:3,3]))>1e6:raise ValueError('Supply a calibrated camera-to-world rigid transform')
    R=world[:3,:3]
    if not np.allclose(R.T@R,np.eye(3),atol=1e-6) or not np.isclose(np.linalg.det(R),1,atol=1e-6):raise ValueError('Camera transform must preserve metric scale and handedness')
    return mesh,report,world,hashes,req


def execute(req):
    import base64,hashlib
    mesh,report,world,hashes,req=prepare_pair(req)
    if req.get('operation')=='human_dense_refine':
        from .dense_fusion import fuse
        from .hybrid import load_body,MAX_MESH_BYTES
        from .generation import reconstruction_quality
        prior=req.get('prior')
        if req.get('prior_alignment_confirmed') is not True or not isinstance(prior,dict) or any(k not in prior for k in ('source','format','size_mm','tx','ty','tz','rx','ry','rz')):
            raise ValueError('Confirm prior alignment and explicit metric placement')
        if any(type(prior[k]) not in (int,float) or not np.isfinite(prior[k]) for k in ('size_mm','tx','ty','tz','rx','ry','rz')):
            raise ValueError('Invalid prior placement')
        body,digest=load_body(prior);body.apply_transform(np.linalg.inv(world))
        adaptive=None
        if 'adaptive_detail' in req:
            from .adaptive_detail import adapt
            opts=req['adaptive_detail']
            if not isinstance(opts,dict) or set(opts)-{'passes','face_budget','residual_mm'}:raise ValueError('Invalid adaptive detail options')
            body,adaptive=adapt(body,mesh,req['focal_px'],req['cx'],req['cy'],req.get('max_shift_mm'),req.get('step',2),**opts)
        result,receipt=fuse(body,mesh,req['focal_px'],req['cx'],req['cy'],req.get('max_shift_mm'),req.get('step',2))
        if adaptive is not None:
            receipt['adaptive_detail']=adaptive
            receipt['faces_unchanged_relative_to_input']=adaptive['original_triangles']==adaptive['refined_triangles']
        result.apply_transform(world);bounds=result.bounds.tolist();extent=float(max(result.extents))
        result.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
        data=result.export(file_type='glb')
        if len(data)>MAX_MESH_BYTES:raise ValueError('Refined geometry exceeds native byte budget')
        quality=reconstruction_quality(data)
        if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Refinement failed native round trip')
        receipt.update(prior_source_sha256=digest,actual_neural_inference=False,stereo=report)
        return {'kind':'human_dense_refine','glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
                'source_hashes':hashes,'estimated':True,'native_import':True,'calibrated_longest_extent_mm':extent,
                'calibrated_bounds_mm':bounds,'quality':quality,'reconstruction':receipt}
    mesh.apply_transform(world)
    bounds=mesh.bounds.tolist()
    # GLB is Y-up; CAD works Z-up. Export patch only, do not label as solid.
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=mesh.export(file_type='glb')
    if len(data)>8_000_000:raise ValueError('Depth patch exceeds native byte budget')
    return {'kind':'human_dense_patch','glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'source_hashes':hashes,'calibrated_bounds_mm':bounds,'native_import':False,'estimated':True,
            'reconstruction':report,'surface_only':True}
