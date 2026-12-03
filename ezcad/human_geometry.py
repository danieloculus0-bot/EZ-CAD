"""Subject-specific landmarks from calibrated views; no identity classification or template face."""
import numpy as np
from itertools import combinations
from scipy.optimize import least_squares


def triangulate(cameras, observations, max_error_px=2.):
    """Matched visible landmark IDs, undistorted pixel coordinates, world-mm projections."""
    if not isinstance(cameras,list) or not isinstance(observations,list) or not 3<=len(cameras)==len(observations)<=12:
        raise ValueError('Require 3–12 calibrated landmark views')
    if type(max_error_px) not in (int,float) or not np.isfinite(max_error_px) or not .25<=max_error_px<=4:
        raise ValueError('Choose a reprojection tolerance from 0.25 to 4 pixels')
    matrices=[];centers=[];matches={}
    for i,(P,view) in enumerate(zip(cameras,observations)):
        P=np.asarray(P,dtype=float)
        if P.shape!=(3,4) or not np.isfinite(P).all() or np.linalg.matrix_rank(P[:,:3])!=3:
            raise ValueError('Require finite calibrated perspective projections')
        P=P/np.linalg.norm(P[2,:3]);matrices.append(P);centers.append(-np.linalg.solve(P[:,:3],P[:,3]))
        if not isinstance(view,dict) or not 1<=len(view)<=512:raise ValueError('Invalid landmark view')
        for key,p in view.items():
            if not isinstance(key,str) or not key or len(key)>64:raise ValueError('Invalid landmark label')
            p=np.asarray(p,dtype=float)
            if p.shape!=(2,) or not np.isfinite(p).all() or np.any(p<0) or np.any(p>8192):raise ValueError('Invalid landmark pixel')
            matches.setdefault(key,[]).append((i,p))
    if len(matches)>512:raise ValueError('Too many distinct landmarks')
    centers=np.asarray(centers)
    def project(P,x):
        q=P[:,:3]@x+P[:,3]
        return q[:2]/max(q[2],1e-9),q[2]
    def solve(items):
        rows=[]
        for i,p in items:
            P=matrices[i]
            for axis in range(2):
                row=p[axis]*P[2]-P[axis];rows.append(row/max(np.linalg.norm(row[:3]),1e-12))
        _,_,vh=np.linalg.svd(rows,full_matrices=False);h=vh[-1]
        return h[:3]/h[3] if abs(h[3])>1e-10 else None
    def classify(x,items):
        return [(i,p) for i,p in items if project(matrices[i],x)[1]>0 and np.linalg.norm(project(matrices[i],x)[0]-p)<=max_error_px]
    def angle(x,items):
        dirs=np.asarray([x-centers[i] for i,_ in items]);norm=np.linalg.norm(dirs,axis=1)
        if np.any(norm<1e-9):return 0.
        dirs/=norm[:,None]
        return max((np.degrees(np.arccos(np.clip(abs(a@b),0,1))) for a,b in combinations(dirs,2)),default=0.)
    accepted={};rejected={}
    for key,items in matches.items():
        minimum=max(3,int(np.ceil(len(items)*2/3)))
        best=[];best_score=np.inf
        for pair in combinations(items,2):
            x=solve(pair)
            if x is None or not np.isfinite(x).all() or np.max(abs(x))>1e6 or angle(x,pair)<3:continue
            inliers=classify(x,items)
            score=sum(np.linalg.norm(project(matrices[i],x)[0]-p)**2 for i,p in inliers)
            if len(inliers)>len(best) or (len(inliers)==len(best) and score<best_score):best,best_score=inliers,score
        if len(best)<minimum:rejected[key]='insufficient consistent views or parallax';continue
        x=solve(best)
        if x is None:rejected[key]='unstable triangulation';continue
        def residual(z):return np.concatenate([project(matrices[i],z)[0]-p for i,p in best])
        fit=least_squares(residual,x,loss='soft_l1',f_scale=max_error_px,max_nfev=50)
        x=fit.x;good=classify(x,items);spread=angle(x,good)
        if not np.isfinite(x).all() or np.max(abs(x))>1e6 or len(good)<minimum or spread<3:
            rejected[key]='refinement failed geometric gate';continue
        errors=[np.linalg.norm(project(matrices[i],x)[0]-p) for i,p in good]
        accepted[key]={'xyz_mm':x.tolist(),'inlier_views':[i for i,_ in good],'rms_px':float(np.sqrt(np.mean(np.square(errors)))),'parallax_deg':float(spread),'observed_views':len(items)}
    return {'landmarks':accepted,'rejected':rejected,'method':'robust_multiview_landmark_triangulation','estimated':True,'physical_scale_verified':False,'limitations':'Requires matched visible landmarks on a static subject and accurate calibrated cameras. No identity matching, hidden geometry, automatic semantic landmark detection or surface reconstruction.'}


def track_gray(frames, seed, max_fb_px=1.):
    """Adjacent-frame tracking of user-selected visible points; lost points never resurrect."""
    import cv2
    if not 2<=len(frames)<=48:raise ValueError('Choose 2–48 adjacent frames')
    images=[np.asarray(f) for f in frames];shape=images[0].shape
    if len(shape)!=2 or min(shape)<32 or max(shape)>2048 or any(f.shape!=shape or f.dtype!=np.uint8 for f in images):raise ValueError('Use equal-sized grayscale frames')
    if not isinstance(seed,dict) or not 1<=len(seed)<=512 or any(not isinstance(k,str) or not k or len(k)>64 for k in seed):raise ValueError('Invalid seed landmarks')
    if type(max_fb_px) not in (int,float) or not np.isfinite(max_fb_px) or not .25<=max_fb_px<=2:raise ValueError('Invalid tracking tolerance')
    keys=list(seed);p=np.asarray(list(seed.values()),dtype=np.float32)
    if p.shape!=(len(keys),2) or not np.isfinite(p).all() or np.any(p<0) or np.any(p>=[shape[1],shape[0]]):raise ValueError('Seed points outside frame')
    result=[{k:v.tolist() for k,v in zip(keys,p)}];reports=[]
    for a,b in zip(images,images[1:]):
        if not keys:result.append({});reports.append({'tracked':0,'lost':0});continue
        q,st,_=cv2.calcOpticalFlowPyrLK(a,b,p.reshape(-1,1,2),None,winSize=(21,21),maxLevel=3)
        if q is None or st is None:reports.append({'tracked':0,'lost':len(keys)});keys=[];result.append({});continue
        q=q.reshape(-1,2);finite=np.isfinite(q).all(axis=1);safe=q.copy();safe[~finite]=p[~finite]
        back,bs,_=cv2.calcOpticalFlowPyrLK(b,a,safe.reshape(-1,1,2),None,winSize=(21,21),maxLevel=3)
        keep=np.zeros(len(keys),bool) if back is None or bs is None else st.ravel().astype(bool)&bs.ravel().astype(bool)&finite&(np.linalg.norm(back.reshape(-1,2)-p,axis=1)<=max_fb_px)&np.all(q>=0,axis=1)&np.all(q<[shape[1],shape[0]],axis=1)
        reports.append({'tracked':int(keep.sum()),'lost':int((~keep).sum())});keys=[k for k,ok in zip(keys,keep) if ok];p=q[keep];result.append({k:v.tolist() for k,v in zip(keys,p)})
    return {'observations':result,'frames':reports,'method':'forward_backward_optical_flow','limitations':'Local image correspondence only; inspect for occlusion, expression changes, viewpoint drift and mismatched landmarks.'}


def execute(req):
    """Transient geometry operations, never a stored biometric profile."""
    if req.get('operation')=='human_landmarks':
        return triangulate(req.get('cameras'),req.get('observations'),req.get('max_error_px',2.))
    if req.get('operation')!='human_track':raise ValueError('Unsupported human geometry operation')
    import base64,hashlib,io
    from PIL import Image
    encoded=req.get('images')
    if not isinstance(encoded,list) or not 2<=len(encoded)<=48:raise ValueError('Choose 2–48 adjacent images')
    frames=[];hashes=[];total=0;pixels=0
    for item in encoded:
        if not isinstance(item,str) or len(item)>5_600_000:raise ValueError('Frame exceeds byte budget')
        raw=base64.b64decode(item,validate=True);total+=len(raw)
        if total>48_000_000:raise ValueError('Capture exceeds byte budget')
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG') or min(im.size)<32 or max(im.size)>2048 or im.getexif().get(274,1)!=1:raise ValueError('Use bounded, orientation-normalized images')
            pixels+=im.width*im.height
            if pixels>64_000_000:raise ValueError('Capture exceeds decoded pixel budget')
            frames.append(np.array(im.convert('L')))
        hashes.append(hashlib.sha256(raw).hexdigest())
    result=track_gray(frames,req.get('seed'),req.get('max_fb_px',1.))
    result['source_hashes']=hashes
    return result
