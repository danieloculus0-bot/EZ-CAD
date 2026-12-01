"""Image-to-editable profile. Derived masks never replace original pixels."""
import base64, io, math
import cv2
import numpy as np
from PIL import Image
from .generation import image_info, positive, sha
from .contour_fit import fit_loop

def trace(raw, width_mm, plane='XY', offset=0, foreground='dark', threshold=128, simplify_px=1, minimum_area=16, smooth=True):
    info=image_info(raw); width=positive(width_mm); offset=float(offset)
    if plane not in ('XY','XZ','YZ') or not math.isfinite(offset) or abs(offset)>1e6:raise ValueError('Invalid sketch plane or offset')
    if foreground not in ('dark','light','alpha') or not 0<=float(threshold)<=255 or not .1<=float(simplify_px)<=20 or not 1<=float(minimum_area)<=1e7:raise ValueError('Invalid trace settings')
    threshold,simplify_px,minimum_area=map(float,(threshold,simplify_px,minimum_area))
    with Image.open(io.BytesIO(raw)) as im:rgba=np.array(im.convert('RGBA'))
    if foreground=='alpha':mask=(rgba[:,:,3]>threshold).astype('uint8')*255
    else:
        rgb=rgba[:,:,:3].astype(float);a=rgba[:,:,3:4].astype(float)/255;bg=255 if foreground=='dark' else 0
        gray=cv2.cvtColor(np.uint8(rgb*a+bg*(1-a)),cv2.COLOR_RGB2GRAY)
        mask=(gray<threshold if foreground=='dark' else gray>threshold).astype('uint8')*255
    contours,h=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_NONE)
    if h is None:raise ValueError('No closed foreground contours found')
    h=h[0];height,w=mask.shape;scale=width/w;out=[]
    fits={}
    def loop(i):
        p=cv2.approxPolyDP(contours[i],simplify_px,True).reshape(-1,2)
        if not 3<=len(p)<=500:raise ValueError('Contour needs 3–500 vertices; adjust simplification')
        def mm(vertices):return [[round((float(x)-w/2)*scale,8),round((height/2-float(y))*scale,8)] for x,y in vertices]
        anchors=mm(p)
        fits[i]=fit_loop(mm(contours[i].reshape(-1,2)),anchors,simplify_px*scale) if smooth is True and len(contours[i])<=20000 else None
        return anchors
    roots=sorted((i for i,c in enumerate(contours) if h[i][3]==-1 and cv2.contourArea(c)>=minimum_area),key=lambda i:-cv2.contourArea(contours[i]))
    if len(roots)>50:raise ValueError('Too many disconnected profiles; increase minimum area or crop the input')
    for i in roots:
        holes=[];hole_ids=[];j=int(h[i][2]);ignored=0
        while j!=-1:
            if cv2.contourArea(contours[j])>=minimum_area:holes.append(loop(j));hole_ids.append(j)
            else:ignored+=1
            j=int(h[j][0])
        if len(holes)>30:raise ValueError('Too many internal contours')
        outer=loop(i)
        out.append({'points':outer,'holes':holes,'curve_loops':[fits[i]]+[fits[j] for j in hole_ids],'area_px2':float(cv2.contourArea(contours[i])),'ignored_small_holes':ignored})
    if not out:raise ValueError('No profiles above minimum area')
    return {'profiles':out,'reference':{'source_sha256':sha(raw),'mime':info['mime'],'width_mm':width,'height_mm':width*height/w,'source':base64.b64encode(raw).decode() if len(raw)<=1_000_000 else None},'plane':plane,'offset':offset,'review_required':True,'method':'native_curve_fit' if smooth is True else 'threshold_contour_trace'}
