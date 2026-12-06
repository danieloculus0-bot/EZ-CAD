"""Calibration-preserving stereo inputs and angularly diverse pair scheduling."""
from itertools import combinations
import cv2
import numpy as np


def normalize_pair(left,right,K1,K2,limit=2048):
    """Scale down, never upsample; pad both images to one canvas.

    Intrinsics follow the exact pixel-center resize and pad transform.
    The original photos, camera poses and masks remain unmodified.
    """
    rows=(left,right)
    if type(limit) is not int or not 64<=limit<=2048:raise ValueError('Invalid stereo image limit')
    arrays=[]
    for row,K in zip(rows,(K1,K2)):
        gray=np.asarray(row['gray']);mask=np.asarray(row['mask'])
        K=np.asarray(K,dtype=float)
        if gray.ndim!=2 or gray.dtype!=np.uint8 or mask.shape!=gray.shape or min(gray.shape)<64 or max(gray.shape)>4096:
            raise ValueError('Invalid stereo photograph')
        if K.shape!=(3,3) or not np.isfinite(K).all() or not np.allclose(K[2],[0,0,1]):
            raise ValueError('Invalid stereo intrinsics')
        if not np.isin(mask,[0,1]).all() or not mask.any():raise ValueError('Invalid stereo silhouette')
        arrays.append((gray,mask,K))
    target=min(limit,*(max(gray.shape) for gray,_,_ in arrays))
    sizes=[]
    for gray,_,_ in arrays:
        h,w=gray.shape;scale=min(1.,target/max(h,w))
        nw,nh=max(1,round(w*scale)),max(1,round(h*scale))
        if min(nw,nh)<64:raise ValueError('Stereo image is too narrow after normalization')
        sizes.append((nh,nw))
    H,W=max(x[0] for x in sizes),max(x[1] for x in sizes)
    out=[];receipt=[]
    for (gray,mask,K),(nh,nw) in zip(arrays,sizes):
        h,w=gray.shape;sx,sy=nw/w,nh/h;dx,dy=(W-nw)//2,(H-nh)//2
        if (nh,nw)!=(h,w):
            gray=cv2.resize(gray,(nw,nh),interpolation=cv2.INTER_AREA)
            mask=cv2.resize(mask.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
        canvas=np.zeros((H,W),np.uint8);fg=np.zeros((H,W),bool)
        canvas[dy:dy+nh,dx:dx+nw]=gray;fg[dy:dy+nh,dx:dx+nw]=mask
        A=np.array([[sx,0,dx+(sx-1)/2],[0,sy,dy+(sy-1)/2],[0,0,1.]])
        out.append((canvas,fg,A@K))
        receipt.append({'source_dimensions':[w,h],'canvas_dimensions':[W,H],
                        'pixel_transform':A.tolist(),'resampled':(nw,nh)!=(w,h)})
    return out,receipt


def pair_candidates(ids,cameras,center):
    """Rank viable pairs by useful baseline and diverse camera coverage.

    Prefer fresh camera observations and diverse directions rather than
    repeatedly selecting the first cluster of near-identical photographs.
    """
    center=np.asarray(center,dtype=float)
    rays={}
    for i in sorted(set(ids)):
        v=np.asarray(cameras[i],dtype=float)[:3,3]-center;n=np.linalg.norm(v)
        if np.isfinite(n) and n>1e-9:rays[i]=v/n
    options=[]
    for i,j in combinations(rays,2):
        angle=float(np.degrees(np.arccos(np.clip(rays[i]@rays[j],-1,1))))
        if 4<=angle<=25:
            direction=rays[i]+rays[j];direction/=np.linalg.norm(direction)
            options.append((i,j,angle,direction))
    return options


def next_pair(options,used,accepted):
    if not options:return None
    def rank(item):
        i,j,angle,direction=item
        fresh=int(i not in used)+int(j not in used)
        separation=min((1-float(direction@v) for v in accepted),default=0.)
        return (fresh,separation,-abs(angle-12),-i,-j)
    return max(options,key=rank)
