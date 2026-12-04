"""Rectify calibrated stereo observations without changing original images."""
import cv2
import numpy as np


def rectify(left,right,mask_left,mask_right,calibration):
    left,right=np.asarray(left),np.asarray(right)
    if left.ndim!=2 or left.shape!=right.shape or left.dtype!=np.uint8 or right.dtype!=np.uint8 or min(left.shape)<64 or max(left.shape)>2048:
        raise ValueError('Use equal-sized grayscale stereo images')
    h,w=left.shape
    if not isinstance(calibration,dict):raise ValueError('Supply stereo calibration')
    def array(key,shape):
        a=np.asarray(calibration.get(key),dtype=float)
        if a.shape!=shape or not np.isfinite(a).all():raise ValueError('Invalid '+key)
        return a
    K1,K2=array('left_intrinsic',(3,3)),array('right_intrinsic',(3,3))
    for K in (K1,K2):
        if not np.allclose(K[2],[0,0,1]) or abs(K[0,1])+abs(K[1,0])>1e-8 or not all(1<=K[i,i]<=1e6 for i in (0,1)) or not (0<=K[0,2]<w and 0<=K[1,2]<h):raise ValueError('Invalid stereo intrinsics')
    def distortion(key):
        d=np.asarray(calibration.get(key),dtype=float)
        if d.shape not in ((4,),(5,),(8,)) or not np.isfinite(d).all() or np.max(abs(d))>10:raise ValueError('Invalid '+key)
        return d
    d1,d2=distortion('left_distortion'),distortion('right_distortion')
    R=array('right_from_left_rotation',(3,3));t=array('right_from_left_translation_mm',(3,))
    world=array('left_camera_to_world',(4,4))
    if not np.allclose(world[3],[0,0,0,1]) or np.max(abs(world[:3,3]))>1e6:raise ValueError('Invalid world transform')
    for A in (R,world[:3,:3]):
        if not np.allclose(A.T@A,np.eye(3),atol=1e-6) or not np.isclose(np.linalg.det(A),1,atol=1e-6):raise ValueError('Require proper rigid rotations')
    if not .1<=np.linalg.norm(t)<=10000:raise ValueError('Invalid stereo baseline')
    R1,R2,P1,P2,_,_,_=cv2.stereoRectify(K1,d1,K2,d2,(w,h),R,t,flags=cv2.CALIB_ZERO_DISPARITY,alpha=0)
    f=float(P1[0,0]);baseline=float(-P2[0,3]/f)
    if not np.isfinite([f,baseline]).all() or f<1 or baseline<.1 or abs(P2[1,3])>1e-6 or not np.isclose(baseline,np.linalg.norm(t),rtol=1e-6):raise ValueError('Require horizontal stereo with positive left-minus-right disparity; check camera ordering')
    outputs=[];coverage=[]
    for img,mask,K,d,A,P in ((left,mask_left,K1,d1,R1,P1),(right,mask_right,K2,d2,R2,P2)):
        mask=np.asarray(mask)
        if mask.shape!=img.shape or not np.isin(mask,[0,1]).all() or not mask.any():raise ValueError('Invalid stereo subject mask')
        x,y=cv2.initUndistortRectifyMap(K,d,A,P[:,:3],(w,h),cv2.CV_32FC1)
        valid=np.isfinite(x)&np.isfinite(y)&(x>=0)&(x<w-1)&(y>=0)&(y<h-1)
        rect=cv2.remap(img,x,y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        m=(cv2.remap(mask.astype(np.uint8),x,y,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT)>0)&valid
        if not m.any():raise ValueError('Rectification removed entire subject mask')
        outputs.append((rect,m));coverage.append(float(valid.mean()))
    unrotate=np.eye(4);unrotate[:3,:3]=R1.T
    geometry={'focal_px':f,'baseline_mm':baseline,'cx':float(P1[0,2]),'cy':float(P1[1,2]),'camera_to_world':(world@unrotate).tolist()}
    report={'method':'calibrated_stereo_rectification','left_rectification':R1.tolist(),'right_rectification':R2.tolist(),'left_projection':P1.tolist(),'right_projection':P2.tolist(),'valid_image_fractions':coverage,'metric_scale_verified':False}
    return (outputs[0][0],outputs[1][0],outputs[0][1],outputs[1][1]),geometry,report
