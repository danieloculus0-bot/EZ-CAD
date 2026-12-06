"""Observed regional silhouette coverage for hands and feet.

This measures image agreement, not reconstructed finger/toe accuracy or
anatomical completeness. No geometry is inferred by the diagnostic.
"""
import cv2
import numpy as np

REGIONS={'left_hand':('b15','b17','b19','b21'),
         'right_hand':('b16','b18','b20','b22'),
         'left_foot':('b27','b29','b31'),
         'right_foot':('b28','b30','b32')}


def project(points,P):
    q=np.asarray(points,float)@P[:,:3].T+P[:,3]
    if np.any(q[:,2]<=1e-8):raise ValueError('Regional evidence behind camera')
    return q[:,:2]/q[:,2,None]


def raster(mesh,P,shape):
    """Union of projected triangles, using fixed-point subpixel coordinates."""
    uv=project(mesh.vertices,P)
    if not np.isfinite(uv).all() or np.max(abs(uv))>1e6:raise ValueError('Invalid regional projection')
    xy=np.rint(uv*16).astype(np.int32)
    canvas=np.zeros(shape,np.uint8)
    for tri in xy[mesh.faces]:
        cv2.fillConvexPoly(canvas,tri,1,lineType=cv2.LINE_8,shift=4)
    return canvas.astype(bool)


def evaluate(mesh,masks,projections,anchors):
    # Evaluate at most six views at 512 pixels maximum; this is a bounded
    # coverage check, not a new image synthesis or a high resolution renderer.
    if not isinstance(anchors,dict):raise ValueError('Invalid regional anchors')
    totals={k:{'observed_pixels':0,'covered_pixels':0,'views':0} for k in REGIONS}
    ids=np.linspace(0,len(masks)-1,min(6,len(masks)),dtype=int)
    for i in ids:
        mask=np.asarray(masks[i],bool);P=np.asarray(projections[i],float)
        if P.shape!=(3,4):continue
        h,w=mask.shape;s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        sx,sy=nw/w,nh/h
        if (nh,nw)!=(h,w):
            mask=cv2.resize(mask.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        y,x=np.nonzero(mask)
        if not len(x):continue
        radius=max(4.,.055*float(np.hypot(np.ptp(x),np.ptp(y))))
        windows={}
        for name,labels in REGIONS.items():
            keys=[k for k in labels if k in anchors]
            if len(keys)<2:continue
            uv=project([anchors[k] for k in keys],P)
            x0,y0=np.maximum(0,np.floor(uv.min(0)-radius).astype(int))
            x1,y1=np.minimum([nw,nh],np.ceil(uv.max(0)+radius).astype(int)+1)
            if x1<=x0 or y1<=y0:continue
            win=(slice(y0,y1),slice(x0,x1))
            if int(mask[win].sum())>=20:windows[name]=win
        if not windows:continue
        rendered=raster(mesh,P,mask.shape)
        for name,win in windows.items():
            row=totals[name];observed=mask[win]
            row['views']+=1;row['observed_pixels']+=int(observed.sum())
            row['covered_pixels']+=int((observed&rendered[win]).sum())
    for row in totals.values():
        row['recall']=row['covered_pixels']/row['observed_pixels'] if row['observed_pixels'] else None
        row['status']='observed' if row['views']>=2 else 'insufficient_evidence'
    return totals


def regressions(before,after,max_loss=.08):
    out=[]
    for name,a in before.items():
        b=after[name]
        if a['status']=='observed' and b['status']=='observed' and a['observed_pixels']==b['observed_pixels']:
            if a['recall']-b['recall']>max_loss and a['covered_pixels']-b['covered_pixels']>=20:
                out.append(name)
    return out
