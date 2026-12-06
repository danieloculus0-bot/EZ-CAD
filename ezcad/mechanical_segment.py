"""Bounded visible mechanical silhouettes, not inferred hidden 3D parts."""
import io
import math
import cv2
import numpy as np
from PIL import Image


def inspect(raw,foreground='auto',threshold=None,minimum_area_px=64):
    from .generation import image_info
    info=image_info(raw)
    if foreground not in ('auto','alpha','dark','light','color'):
        raise ValueError('Invalid foreground mode')
    if threshold is not None and (type(threshold) not in (int,float) or not math.isfinite(threshold) or not 0<threshold<255):
        raise ValueError('Threshold must be between zero and 255')
    if type(minimum_area_px) not in (int,float) or not math.isfinite(minimum_area_px) or not 16<=minimum_area_px<=1e7:
        raise ValueError('Invalid minimum component area')
    with Image.open(io.BytesIO(raw)) as im:
        if im.getexif().get(274,1)!=1:
            raise ValueError('Use orientation-normalized image coordinates')
        rgba=np.asarray(im.convert('RGBA'))
    height,width=rgba.shape[:2]
    alpha=rgba[:,:,3]
    gray=cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2GRAY)
    border=np.concatenate((gray[0],gray[-1],gray[:,0],gray[:,-1]))
    if foreground=='auto':
        if np.mean(alpha<16)>.02 and np.any(alpha>128):
            foreground='alpha'
        elif threshold is None:
            foreground='color'
        elif np.std(border)<=20:
            foreground='dark' if np.median(border)>=128 else 'light'
        else:
            raise ValueError('Background is not uniform; select foreground mode or supply an isolated image')
    background=None
    if foreground=='color':
        from .mechanical_background import color_mask
        used,mask,background=color_mask(rgba,threshold)
    elif foreground=='alpha':
        used=float(threshold if threshold is not None else 128)
        mask=(alpha>used).astype(np.uint8)*255
    else:
        a=alpha.astype(np.float32)/255
        bg=255 if foreground=='dark' else 0
        gray=np.rint(gray*a+bg*(1-a)).astype(np.uint8)
        mode=cv2.THRESH_BINARY_INV if foreground=='dark' else cv2.THRESH_BINARY
        used,mask=cv2.threshold(gray,float(threshold or 0),255,mode|(cv2.THRESH_OTSU if threshold is None else 0))
    if np.mean(mask>0)>.85:
        raise ValueError('Foreground covers most of image; choose correct foreground or isolate subject')
    contours,hierarchy=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        raise ValueError('No component silhouettes found')
    hierarchy=hierarchy[0]
    roots=[i for i,c in enumerate(contours) if hierarchy[i][3]==-1 and cv2.contourArea(c)>=minimum_area_px]
    if not roots:
        raise ValueError('No component silhouettes above minimum area')
    if len(roots)>50:
        raise ValueError('Too many disconnected silhouettes; isolate or increase minimum area')
    roots.sort(key=lambda i:(cv2.boundingRect(contours[i])[1],cv2.boundingRect(contours[i])[0]))
    result=[]
    def metrics(c):
        area=float(cv2.contourArea(c)); perimeter=float(cv2.arcLength(c,True))
        (cx,cy),(w,h),angle=cv2.minAreaRect(c)
        if min(w,h)<=0 or perimeter<=0:
            return None
        return {'area_px2':area,'circularity':4*math.pi*area/perimeter**2,
                'rectangularity':area/(w*h),'aspect_ratio':max(w,h)/min(w,h),
                'oriented_size_px':[float(max(w,h)),float(min(w,h))],
                'center_px':[float(cx),float(cy)],
                'corners_px':cv2.boxPoints(((cx,cy),(w,h),angle)).astype(float).tolist(),
                'vertices':len(cv2.approxPolyDP(c,.02*perimeter,True))}
    for i in roots:
        c=contours[i]; m=metrics(c)
        if m is None:
            continue
        x,y,w,h=cv2.boundingRect(c)
        holes=[]; ignored_small_holes=0; child=int(hierarchy[i][2])
        while child!=-1:
            hc=contours[child]
            if cv2.contourArea(hc)>=minimum_area_px:
                hm=metrics(hc)
                if hm is not None:
                    holes.append(hm)
                else:
                    ignored_small_holes+=1
            else:
                ignored_small_holes+=1
            child=int(hierarchy[child][0])
        if len(holes)>30:
            raise ValueError('Too many interior silhouettes; simplify the input')
        clipped=x==0 or y==0 or x+w==width or y+h==height
        shape='unclassified'; candidates=[]
        if m['vertices']==6 and m['aspect_ratio']<=1.3 and cv2.isContourConvex(cv2.approxPolyDP(c,.02*cv2.arcLength(c,True),True)):
            shape='hexagonal_outline'; candidates=['hex_fastener','hex_stock']
        elif m['circularity']>=.82 and m['aspect_ratio']<=1.15:
            shape='round_outline'; candidates=['cylinder','disc']
            if len(holes)==1 and holes[0]['circularity']>=.8:
                offset=math.dist(m['center_px'],holes[0]['center_px'])
                if offset<=.05*m['oriented_size_px'][0]:
                    shape='annular_outline'; candidates=['tube','washer']
        elif m['vertices']==4 and m['rectangularity']>=.93:
            shape='rectangular_outline'; candidates=['plate','block']
            if m['aspect_ratio']>=3 and not holes:
                candidates.append('shaft_side_view')
        if clipped:
            candidates=[]
        result.append({'id':'region-'+str(len(result)+1),'bounds_px':[x,y,x+w,y+h],
                       'outline_class':shape,'primitive_candidates':candidates,
                       'metrics':m,'interior_contours':holes,'ignored_small_holes':ignored_small_holes,'clipped':clipped,
                       'review_required':True,'depth_known':False})
    if not result:
        raise ValueError('No usable component silhouettes')
    return {'kind':'mechanical_component_candidates','source_sha256':info['source_sha256'],
            'image_size_px':[width,height],'foreground':foreground,'threshold':float(used),'background_rgb':background,
            'regions':result,'review_required':True,
            'limitations':'Disconnected visible silhouette candidates only. Touching, occluded or overlapping parts may be merged. Round or hexagonal outlines do not prove 3D shape, threads, depth or component identity. No physical dimensions or placements inferred.'}
