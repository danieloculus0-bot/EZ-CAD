"""Metric camera pose recovery from known fixed 3D calibration targets."""
import cv2
import numpy as np


def recover_pose(world, pixels, intrinsic, distortion, image_size):
    world=np.asarray(world,dtype=np.float64);pixels=np.asarray(pixels,dtype=np.float64)
    K=np.asarray(intrinsic,dtype=np.float64);d=np.asarray(distortion,dtype=np.float64)
    if world.ndim!=2 or world.shape[1]!=3 or not 8<=len(world)<=256 or pixels.shape!=(len(world),2) or not np.isfinite(world).all() or not np.isfinite(pixels).all() or np.max(abs(world))>1e6:
        raise ValueError('Require 8–256 finite matched calibration points')
    if np.linalg.matrix_rank(world-world.mean(axis=0),tol=1e-6)<3:raise ValueError('Require noncoplanar calibration points')
    if K.shape!=(3,3) or not np.isfinite(K).all() or not np.allclose(K[2],[0,0,1]) or not 1<=K[0,0]<=1e6 or not 1<=K[1,1]<=1e6 or abs(K[0,1])+abs(K[1,0])>1e-8:
        raise ValueError('Invalid camera intrinsics')
    if d.shape not in ((4,),(5,),(8,)) or not np.isfinite(d).all() or np.max(abs(d))>10:raise ValueError('Invalid camera distortion coefficients')
    w,h=image_size
    if not 16<=w<=4096 or not 16<=h<=4096 or np.any(pixels<0) or np.any(pixels>=[w,h]):raise ValueError('Calibration points outside image')
    ok,r,t,inliers=cv2.solvePnPRansac(world,pixels,K,d,iterationsCount=300,reprojectionError=2.,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
    if not ok or inliers is None or len(inliers)<max(8,int(np.ceil(.8*len(world)))):raise ValueError('Insufficient calibration inliers')
    ids=inliers.ravel()
    if np.linalg.matrix_rank(world[ids]-world[ids].mean(axis=0),tol=1e-6)<3:raise ValueError('Calibration inliers are coplanar')
    r,t=cv2.solvePnPRefineLM(world[ids],pixels[ids],K,d,r,t)
    R=cv2.Rodrigues(r)[0];t=t.reshape(3)
    if np.any((world@R.T+t)[:,2]<=0):raise ValueError('Calibration points behind camera')
    projected=cv2.projectPoints(world,r,t,K,d)[0].reshape(-1,2)
    errors=np.linalg.norm(projected-pixels,axis=1)
    rms=float(np.sqrt(np.mean(errors[ids]**2)))
    if rms>1 or errors[ids].max()>2:raise ValueError('Calibration reprojection error too high')
    # Square-pixel undistortion output matches the hull solver's contract.
    focal=min(K[0,0],K[1,1]);newK=np.array([[focal,0,K[0,2]],[0,focal,K[1,2]],[0,0,1.]])
    return {'projection':(newK@np.column_stack((R,t))).tolist(),'undistorted_intrinsic':newK.tolist(),
            'camera_center_mm':(-R.T@t).tolist(),'rotation_world_to_camera':R.tolist(),
            'translation_mm':t.tolist(),'inliers':int(len(ids)),'points':len(world),'inlier_rms_px':rms,
            'max_inlier_error_px':float(errors[ids].max()),'physical_scale_from_target':True,
            'limitations':'Metric scale depends on supplied target coordinates and camera intrinsics; no independent physical verification.'}


def detect_pose(gray, marker_map, intrinsic, distortion):
    gray=np.asarray(gray)
    if gray.ndim!=2 or gray.dtype!=np.uint8 or min(gray.shape)<16 or max(gray.shape)>4096:raise ValueError('Expected bounded grayscale image')
    if not isinstance(marker_map,dict) or not 2<=len(marker_map)<=64:raise ValueError('Supply fixed target marker corner coordinates')
    targets={}
    for key,corners in marker_map.items():
        if not isinstance(key,str) or not key.isdecimal() or str(int(key))!=key or not 0<=int(key)<50:raise ValueError('Invalid DICT_4X4_50 marker ID')
        xyz=np.asarray(corners,dtype=float)
        if xyz.shape!=(4,3) or not np.isfinite(xyz).all() or np.max(abs(xyz))>1e6:raise ValueError('Invalid marker corner coordinates')
        targets[int(key)]=xyz
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    params=cv2.aruco.DetectorParameters();params.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_SUBPIX
    corners,ids,_=cv2.aruco.ArucoDetector(dictionary,params).detectMarkers(gray)
    if ids is None:raise ValueError('No calibration markers detected')
    world=[];pixels=[];matched=[]
    for corner,ident in zip(corners,ids.ravel()):
        ident=int(ident)
        if ident not in targets:continue
        if ident in matched:raise ValueError('Duplicate target marker in image')
        matched.append(ident);world.extend(targets[ident]);pixels.extend(corner.reshape(4,2))
    report=recover_pose(world,pixels,intrinsic,distortion,(gray.shape[1],gray.shape[0]))
    report['marker_ids']=matched
    return report


def execute(req):
    """Recover calibrated projection matrices in memory; optional matched masks."""
    import base64,hashlib,io
    from PIL import Image
    images=req.get('images');masks=req.get('masks')
    # Up to 24 candidates only when the hull will select a coherent subset of at most 12.
    limit=24 if req.get('view_selection') is not None else 12
    if not isinstance(images,list) or not 3<=len(images)<=limit:raise ValueError(f'Choose 3–{limit} calibration photographs')
    if masks is not None and (not isinstance(masks,list) or len(masks)!=len(images)):raise ValueError('Masks must match photographs in order')
    total=0;views=[];undistorted=[]
    def decode(encoded):
        nonlocal total
        if not isinstance(encoded,str) or len(encoded)>14_000_000:raise ValueError('Image exceeds byte budget')
        raw=base64.b64decode(encoded,validate=True);total+=len(raw)
        if not raw or total>48_000_000:raise ValueError('Calibration source byte budget exceeded')
        return raw
    for i,encoded in enumerate(images):
        raw=decode(encoded)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG') or min(im.size)<16 or max(im.size)>4096:raise ValueError('Use bounded PNG/JPEG photographs')
            if im.getexif().get(274,1)!=1:raise ValueError('Normalize photo orientation and calibrate intrinsics in the same image frame')
            gray=np.array(im.convert('L'))
        report=detect_pose(gray,req.get('marker_map'),req.get('intrinsic'),req.get('distortion'))
        report['source_sha256']=hashlib.sha256(raw).hexdigest()
        views.append(report)
        if masks is not None:
            mask_raw=decode(masks[i])
            with Image.open(io.BytesIO(mask_raw)) as im:
                if im.format!='PNG' or im.mode not in ('1','L') or im.size!=(gray.shape[1],gray.shape[0]) or max(im.size)>2048:raise ValueError('Use matched binary PNG masks within hull limits')
                mask=np.asarray(im.convert('L'))
            if not np.isin(mask,[0,255]).all():raise ValueError('Masks must be binary')
            K=np.asarray(req['intrinsic'],dtype=float);d=np.asarray(req['distortion'],dtype=float);newK=np.asarray(report['undistorted_intrinsic'])
            x,y=cv2.initUndistortRectifyMap(K,d,None,newK,(gray.shape[1],gray.shape[0]),cv2.CV_32FC1)
            out=cv2.remap(mask,x,y,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT,borderValue=0)
            if not out.any() or out[0].any() or out[-1].any() or out[:,0].any() or out[:,-1].any():raise ValueError('Undistorted silhouette is empty or clipped')
            buf=io.BytesIO();Image.fromarray(out).save(buf,format='PNG')
            undistorted.append(base64.b64encode(buf.getvalue()).decode())
            report['mask_source_sha256']=hashlib.sha256(mask_raw).hexdigest()
    result={'method':'fixed_3d_marker_pose_recovery','views':views,'cameras':[v['projection'] for v in views],
            'physical_scale_verified':False,'requires_known_intrinsics':True,'estimated':True}
    if masks is not None:result['masks']=undistorted
    return result
