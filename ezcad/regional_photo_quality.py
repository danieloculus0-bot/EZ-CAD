"""Geometry-local photo quality proxies; not calibrated accuracy estimates."""
import cv2
import numpy as np


def assess(gray,mask,P,a,b):
    gray=np.asarray(gray);mask=np.asarray(mask,bool);P=np.asarray(P,float)
    a,b=np.asarray(a,float),np.asarray(b,float)
    if gray.ndim!=2 or gray.dtype!=np.uint8 or gray.shape!=mask.shape or P.shape!=(3,4) or not np.isfinite(P).all():
        raise ValueError('Invalid regional photograph')
    span=float(np.linalg.norm(b-a));out={'score':0.,'usable':False,'reason':'insufficient_region_pixels'}
    if not np.isfinite(span) or span<=1e-8:return out
    axis=(b-a)/span;helper=np.eye(3)[np.argmin(abs(axis))]
    u=np.cross(axis,helper);u/=np.linalg.norm(u);v=np.cross(axis,u)
    theta=np.arange(16)*2*np.pi/16
    ring=.5*span*(np.cos(theta)[:,None]*u+np.sin(theta)[:,None]*v)
    # This cylinder is only a broad anatomical search region, not a surface.
    points=np.vstack((a-.1*span*axis+ring,b+.1*span*axis+ring))
    q=points@P[:,:3].T+P[:,3]
    if np.any(q[:,2]<=1e-8):return {**out,'reason':'region_behind_camera'}
    uv=q[:,:2]/q[:,2,None]
    if not np.isfinite(uv).all() or np.max(abs(uv))>1e6:return out
    hull=cv2.convexHull(uv.astype(np.float32));area=float(cv2.contourArea(hull))
    if area<64:return out
    h,w=gray.shape;region=np.zeros((h,w),np.uint8)
    cv2.fillConvexPoly(region,np.rint(hull[:,0]).astype(np.int32),1)
    inside=region.astype(bool);visible=inside&mask
    count=int(visible.sum());in_frame=min(1.,float(inside.sum())/area)
    coverage=count/max(1,int(inside.sum()))
    # Foreground occupancy is an occlusion/crop proxy, not true visibility.
    interior=cv2.erode(visible.astype(np.uint8),np.ones((5,5),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool)
    if interior.sum()<64:return {**out,'foreground_pixels':count,'in_frame_fraction':in_frame,'foreground_occupancy':coverage}
    pixels=gray[interior].astype(float)
    clipping=float(np.mean((pixels<=5)|(pixels>=250)))
    contrast=float(np.percentile(pixels,90)-np.percentile(pixels,10))
    lap=cv2.Laplacian(gray,cv2.CV_32F,ksize=1)[interior]
    sharp=float(np.var(lap)/(np.var(pixels)+1.))
    center=-np.linalg.solve(P[:,:3],P[:,3]);ray=(a+b)/2-center
    norm=np.linalg.norm(ray)
    if norm<=1e-8:return out
    side_on=float(np.sqrt(max(0.,1.-float(axis@(ray/norm))**2)))
    resolution=min(1.,np.sqrt(count)/96.)
    factors=[min(1.,sharp/.12),min(1.,contrast/40.),1-clipping,
             min(1.,coverage/.45),in_frame,resolution,.35+.65*side_on]
    score=float(np.prod(np.clip(factors,.01,1.))**(1/len(factors)))
    return {'score':score,'usable':True,'reason':'regional_quality_proxy',
            'foreground_pixels':count,'in_frame_fraction':in_frame,'foreground_occupancy':coverage,
            'clipped_fraction':clipping,'contrast_p90_p10':contrast,'normalized_laplacian':sharp,
            'side_on_factor':side_on,'resolution_factor':resolution,'true_visibility_verified':False}


def pair_score(angle,left,right):
    """Preserve feasible baselines; rank by weaker view and baseline suitability."""
    return min(float(left),float(right))*(1.-.3*min(1.,abs(angle-12.)/13.))
