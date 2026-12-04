"""Local multi-view photogrammetry, independent of single-image TripoSR."""
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading

MAX_VIDEO=64_000_000
MAX_PHOTOS=48_000_000
MAX_VIEWS=48
RUN_LOCK=threading.Lock()

def sha(raw):return hashlib.sha256(raw).hexdigest()

def decode(value,limit):
    if not isinstance(value,str) or len(value)>4*((limit+2)//3):raise ValueError('Source exceeds size limit')
    raw=base64.b64decode(value,validate=True)
    if not raw or len(raw)>limit:raise ValueError('Invalid source size')
    return raw

def engine():
    configured=os.environ.get('EZCAD_COLMAP')
    return shutil.which(configured or 'colmap')

def frame_extract(path,folder,count=32,start_seconds=0,end_seconds=None):
    """Uniformly sample candidate times; reject exact duplicate frames. No face or body editing."""
    import cv2
    if type(count) is not int or not 8<=count<=MAX_VIEWS:raise ValueError('Choose 8–48 frames')
    cap=cv2.VideoCapture(str(path));rows=[];seen=set()
    try:
        if not cap.isOpened():raise ValueError('Video could not be decoded')
        fps=float(cap.get(cv2.CAP_PROP_FPS));total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(fps) or fps<=0 or total<8 or total/fps>180:raise ValueError('Use a decodable video with 8+ frames, at most 3 minutes')
        duration=total/fps
        if end_seconds is None:end_seconds=duration
        if any(type(t) not in (int,float) or not math.isfinite(t) for t in (start_seconds,end_seconds)) or not 0<=start_seconds<end_seconds<=duration+1e-6:
            raise ValueError('Choose a valid video time range within the clip')
        first=max(0,math.ceil(start_seconds*fps-1e-8))
        last=min(total-1,math.floor(end_seconds*fps+1e-8))
        if last-first+1<8:raise ValueError('Video time range must contain at least eight frames')
        for i in sorted({first+round(j*(last-first)/(count-1)) for j in range(count)}):
            cap.set(cv2.CAP_PROP_POS_FRAMES,i);ok,frame=cap.read()
            if not ok:continue
            if frame.shape[0]*frame.shape[1]>24_000_000:raise ValueError('Frame exceeds 24 megapixels')
            h=sha(frame.tobytes())
            if h in seen:continue
            seen.add(h);name=f'view-{len(rows):03d}.png';p=folder/name
            if not cv2.imwrite(str(p),frame):raise ValueError('Frame extraction failed')
            rows.append({'name':name,'frame':i,'seconds':i/fps,'sha256':sha(p.read_bytes()),'sharpness':float(cv2.Laplacian(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),cv2.CV_64F).var())})
    finally:cap.release()
    if len(rows)<8:raise ValueError('Fewer than eight distinct usable video frames')
    return rows

def assess_views(folder,rows,thumbnails=False):
    """Bounded image diagnostics; overlap and camera coverage remain unverified."""
    import cv2
    import numpy as np
    for row in rows:
        im=cv2.imread(str(folder/row['name']),cv2.IMREAD_COLOR)
        if im is None:raise ValueError('View could not be decoded')
        h,w=im.shape[:2]
        scale=min(1,640/max(h,w))
        if scale<1:im=cv2.resize(im,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
        gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        dark=float(np.mean(gray<=10));bright=float(np.mean(gray>=245))
        sharp=float(cv2.Laplacian(gray,cv2.CV_64F).var())
        flags=[]
        if sharp<40:flags.append('low_detail_or_blur')
        if dark>.5:flags.append('predominantly_dark')
        if bright>.5:flags.append('predominantly_bright')
        row.update(width=w,height=h,sharpness=sharp,dark_fraction=dark,bright_fraction=bright,mean_luminance=float(gray.mean()),quality_flags=flags)
        if thumbnails:
            scale=min(1,160/max(im.shape[:2]))
            thumb=cv2.resize(im,(max(1,round(im.shape[1]*scale)),max(1,round(im.shape[0]*scale))),interpolation=cv2.INTER_AREA)
            ok,encoded=cv2.imencode('.jpg',thumb,[cv2.IMWRITE_JPEG_QUALITY,75])
            if ok:row['thumbnail_jpeg']=base64.b64encode(encoded.tobytes()).decode('ascii')
    return rows

def normalize_geometry_luminance(gray):
    """Suppress slow illumination changes without moving pixels or retaining color."""
    import cv2
    import numpy as np
    if gray.ndim!=2 or gray.dtype!=np.uint8:
        raise ValueError('Require grayscale uint8')
    if min(gray.shape)<32 or np.ptp(gray)<8:
        return gray.copy()
    src=gray.astype(np.float32)
    sigma=max(8,min(gray.shape)/16)
    base=cv2.GaussianBlur(src,(0,0),sigma)
    residual=(src+8)/(base+8)
    lo,hi=np.percentile(residual,[2,98])
    if hi-lo<.04:
        return gray.copy()
    return np.clip((residual-lo)*255/(hi-lo),0,255).astype(np.uint8)


def assess_overlap(folder, rows):
    """Measure tentative feature links, not camera poses or surface coverage."""
    import cv2
    import numpy as np
    orb = cv2.ORB_create(nfeatures=500)
    features = []
    for row in rows:
        gray = cv2.imread(str(folder / row['name']), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError('View could not be decoded')
        scale = min(1, 640 / max(gray.shape))
        if scale < 1:
            gray = cv2.resize(gray, (max(1, round(gray.shape[1]*scale)), max(1, round(gray.shape[0]*scale))), interpolation=cv2.INTER_AREA)
        kp, desc = orb.detectAndCompute(gray, None)
        nk, nd = orb.detectAndCompute(normalize_geometry_luminance(gray), None)
        features.append(((kp, desc), (nk, nd), gray.shape))
        row['feature_count'] = len(kp)
        row['illumination_normalized_feature_count'] = len(nk)
        row['linked_views'] = 0
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    edges = []
    parent = list(range(len(rows)))
    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    def candidate(a_features,b_features,sa,sb,mode):
        ka,da=a_features;kb,db=b_features
        if da is None or db is None or min(len(da),len(db))<12:
            return None
        matches=[m for m in matcher.match(da,db) if m.distance<=48]
        if len(matches)<12:
            return None
        a=np.float32([ka[m.queryIdx].pt for m in matches])
        b=np.float32([kb[m.trainIdx].pt for m in matches])
        candidates=[]
        for method in ('homography','fundamental'):
            try:
                if method=='homography':
                    matrix,mask=cv2.findHomography(a,b,cv2.RANSAC,3.0,maxIters=1000)
                else:
                    matrix,mask=cv2.findFundamentalMat(a,b,cv2.FM_RANSAC,2.0,.99,1000)
            except cv2.error:
                continue
            if matrix is None or mask is None or not np.isfinite(matrix).all():
                continue
            good=mask.ravel().astype(bool)
            n=int(good.sum())
            if n<12 or n/len(matches)<.45:
                continue
            def spread(points,shape):
                return float(cv2.contourArea(cv2.convexHull(points)))/(shape[0]*shape[1])
            area=min(spread(a[good],sa),spread(b[good],sb))
            if area>=.015:
                candidates.append((n,area,method))
        if not candidates:
            return None
        n,area,method=max(candidates)
        return {'matches':len(matches),'inliers':n,'inlier_fraction':n/len(matches),
                'image_hull_fraction_min':area,'model':method,'photometric_mode':mode}

    for i,(raw_a,norm_a,sa) in enumerate(features):
        for j in range(i+1,len(rows)):
            raw_b,norm_b,sb=features[j]
            candidates=[candidate(raw_a,raw_b,sa,sb,'raw_luminance'),
                        candidate(norm_a,norm_b,sa,sb,'local_illumination_normalized')]
            candidates=[v for v in candidates if v is not None]
            if not candidates:
                continue
            best=max(candidates,key=lambda v:(v['inliers'],v['inlier_fraction'],v['image_hull_fraction_min']))
            edges.append({'a':rows[i]['sha256'],'b':rows[j]['sha256'],**best})
            rows[i]['linked_views'] += 1
            rows[j]['linked_views'] += 1
            parent[find(j)] = find(i)
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(find(i), []).append(row['sha256'])
        if row['linked_views'] == 0:
            row['quality_flags'].append('no_verified_feature_link')
    return {'method': 'ORB raw/illumination-normalized mutual Hamming matches and RANSAC geometry', 'pairs_considered': len(rows)*(len(rows)-1)//2, 'links': edges, 'components': list(groups.values()), 'isolated_views': sum(r['linked_views']==0 for r in rows), 'coverage': 'unverified'}

def select_views(folder,rows,selected):
    """Select exact assessed source hashes, rejecting stale or ambiguous requests."""
    if selected is None:return rows
    if not isinstance(selected,list) or not 8<=len(selected)<=MAX_VIEWS or any(not isinstance(x,str) for x in selected) or len(set(selected))!=len(selected):
        raise ValueError('Select 8–48 distinct assessed view hashes')
    available={r['sha256'] for r in rows}
    if not set(selected)<=available:raise ValueError('Selected views no longer match the source; inspect again')
    keep=set(selected)
    for row in rows:
        if row['sha256'] not in keep:(folder/row['name']).unlink()
    return [row for row in rows if row['sha256'] in keep]

def prepare(req,root):
    from .generation import image_info
    folder=root/'images';folder.mkdir()
    source=req.get('source_kind')
    if source=='video':
        ext=req.get('extension','mp4').lower()
        if ext not in ('mp4','mov','avi','mkv','webm'):raise ValueError('Unsupported video container')
        raw=decode(req['video'],MAX_VIDEO);path=root/('original.'+ext);path.write_bytes(raw)
        rows=frame_extract(path,folder,req.get('frame_count',32),req.get('start_seconds',0),req.get('end_seconds'))
        original=[sha(raw)]
    elif source=='photos':
        images=req.get('images')
        if not isinstance(images,list) or not 8<=len(images)<=MAX_VIEWS:raise ValueError('Choose 8–48 overlapping PNG/JPEG photos')
        rows=[];original=[];seen=set();size=0
        for x in images:
            raw=decode(x,10_000_000);size+=len(raw)
            if size>MAX_PHOTOS:raise ValueError('Photo set exceeds 48 MB')
            meta=image_info(raw);h=sha(raw);original.append(h)
            if h in seen:continue
            seen.add(h);name=f'view-{len(rows):03d}'+('.png' if meta['mime']=='image/png' else '.jpg')
            (folder/name).write_bytes(raw);rows.append({'name':name,'sha256':h})
        if len(rows)<8:raise ValueError('Fewer than eight distinct source photos')
    else:raise ValueError('Select photos or video')
    rows=select_views(folder,rows,req.get('selected_views'))
    return folder,rows,original

def run(exe,root,stage,args,timeout=1200):
    env={**os.environ,'QT_QPA_PLATFORM':'offscreen'}
    path=root/(stage+'.log')
    with path.open('wb') as log:
        try:p=subprocess.run([exe,stage,*map(str,args)],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=timeout,check=False)
        except subprocess.TimeoutExpired as e:raise ValueError(stage+' timed out') from e
    if p.returncode:
        with path.open('rb') as f:
            f.seek(max(0,path.stat().st_size-65536));tail=f.read().decode('utf-8','replace').lower()
        hint='CUDA-enabled COLMAP is required for dense reconstruction' if any(x in tail for x in ('cuda','gpu','patchmatch requires')) else 'Review the local COLMAP installation and capture overlap'
        raise ValueError(f'{stage} failed (exit {p.returncode}). {hint}')

def option(exe,stage,old,new):
    try:
        r=subprocess.run([exe,stage,'-h'],capture_output=True,text=True,timeout=30,env={**os.environ,'QT_QPA_PLATFORM':'offscreen'})
    except subprocess.SubprocessError as e:raise ValueError('COLMAP capability probe failed') from e
    help=r.stdout+r.stderr
    for flag in (new,old):
        if flag in help:return flag
    raise ValueError('Unsupported COLMAP command-line version for '+stage)

def registered(path):
    p=path/'images.bin'
    if not p.is_file():return 0
    with p.open('rb') as f:
        header=f.read(8)
    return struct.unpack('<Q',header)[0] if len(header)==8 else 0

def sparse_register(exe,root,folder,req):
    """Run CPU sparse registration only, with all artifacts scoped to root."""
    db=root/'database.db';sparse=root/'sparse';sparse.mkdir()
    extraction=option(exe,'feature_extractor','--SiftExtraction.use_gpu','--FeatureExtraction.use_gpu')
    matching=option(exe,'exhaustive_matcher','--SiftMatching.use_gpu','--FeatureMatching.use_gpu')
    camera='1' if req.get('source_kind')=='video' else '0'
    run(exe,root,'feature_extractor',['--database_path',db,'--image_path',folder,'--ImageReader.single_camera',camera,extraction,'0'])
    run(exe,root,'exhaustive_matcher',['--database_path',db,matching,'0'])
    run(exe,root,'mapper',['--database_path',db,'--image_path',folder,'--output_path',sparse])
    candidates=[p for p in sparse.iterdir() if p.is_dir() and registered(p)>0]
    return max(candidates,key=registered) if candidates else None

def registration_assessment(req):
    if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
    try:
        exe=engine()
        if exe is None:raise ValueError('Install local COLMAP for sparse camera registration')
        with tempfile.TemporaryDirectory(prefix='ezcad-registration-') as tmp:
            root=Path(tmp);folder,rows,hashes=prepare(req,root)
            best=sparse_register(exe,root,folder,req)
            from .registration import registration_details
            details=registration_details(best,rows)
            n=details['registered_views']
            return {**details,'count':len(rows),'registered_fraction':n/len(rows),'dense_ready':n>=max(6,math.ceil(.6*len(rows))),'engine':'COLMAP sparse registration','source_hashes':hashes}
    finally:RUN_LOCK.release()

def reconstruct(req):
    if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view reconstruction is already running')
    try:
        exe=engine()
        if exe is None:raise ValueError('Install CUDA-enabled COLMAP or configure EZCAD_COLMAP')
        import trimesh
        import numpy as np
        with tempfile.TemporaryDirectory(prefix='ezcad-multiview-') as tmp:
            root=Path(tmp);folder,rows,hashes=prepare(req,root)
            best=sparse_register(exe,root,folder,req)
            if best is None:raise ValueError('Camera registration failed; use overlapping views of a static subject')
            n=registered(best);dense=root/'dense';dense.mkdir()
            if n<max(6,math.ceil(.6*len(rows))):raise ValueError(f'Only {n}/{len(rows)} views registered; capture more overlapping viewpoints')
            run(exe,root,'image_undistorter',['--image_path',folder,'--input_path',best,'--output_path',dense,'--output_type','COLMAP','--max_image_size','1600'])
            run(exe,root,'patch_match_stereo',['--workspace_path',dense,'--workspace_format','COLMAP','--PatchMatchStereo.geom_consistency','true'],1800)
            cloud=dense/'fused.ply';surface=dense/'surface.ply'
            run(exe,root,'stereo_fusion',['--workspace_path',dense,'--workspace_format','COLMAP','--input_type','geometric','--output_path',cloud])
            run(exe,root,'poisson_mesher',['--input_path',cloud,'--output_path',surface])
            if not surface.is_file() or surface.stat().st_size>200_000_000:raise ValueError('No bounded dense surface produced')
            m=trimesh.load_mesh(surface,process=True)
            if not isinstance(m,trimesh.Trimesh) or len(m.faces)<100 or not np.isfinite(m.vertices).all() or min(m.extents)<=1e-9:raise ValueError('Reconstruction produced no meaningful 3D surface')
            # CAD reconstruction returns the same geometry without sampled vertex colors.
            m.visual=trimesh.visual.ColorVisuals(mesh=m)
            data=m.export(file_type='glb')
            if len(data)>32_000_000:raise ValueError('Mesh exceeds 32 MB; reduce capture size or simplify in a separate workflow')
            return {'kind':'multiview','glb':base64.b64encode(data).decode(),'artifact_sha256':sha(data),'source_sha256':sha(json.dumps(hashes,separators=(',',':')).encode()),'source_hashes':hashes,'views':rows,'registered_views':n,'triangles':len(m.faces),'watertight':bool(m.is_watertight),'positive_volume':bool(m.is_volume),'native_import':len(data)<=8_000_000 and len(m.faces)<=250_000,'estimated':True,'scale_calibrated':False,'engine':'COLMAP dense photogrammetry','geometry_only':True}
    finally:RUN_LOCK.release()

def execute(req):
    op=req.get('operation')
    if op=='human_multi_dense_refine':
        from .multi_dense import execute as multi_dense
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return multi_dense(req)
        finally:RUN_LOCK.release()
    if op in ('human_dense_patch','human_dense_refine'):
        from .dense_surface import execute as dense
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return dense(req)
        finally:RUN_LOCK.release()
    if op=='human_provision':
        if req.get('confirm_download') is not True:raise ValueError('Confirm local model download')
        from .human_runtime import provision,runtime_status
        if not runtime_status()['can_provision']:raise ValueError('Local human runtime is not installed')
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:
            receipt=provision()
            return {'human':runtime_status(),'models':receipt}
        finally:RUN_LOCK.release()
    if op=='human_fit_reference':
        from .body_prior_fit import execute as fit_reference
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return fit_reference(req)
        finally:RUN_LOCK.release()
    if op=='human_body_detect':
        from .body_observations import detect
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return detect(req)
        finally:RUN_LOCK.release()
    if op=='human_landmark_review':
        from .landmark_review import execute as review
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return review(req)
        finally:RUN_LOCK.release()
    if op=='human_generate':
        from .human_generate import execute as generate
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return generate(req)
        finally:RUN_LOCK.release()
    if op=='human_auto_camera':
        from .auto_camera import execute as auto
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return auto(req)
        finally:RUN_LOCK.release()
    if op=='human_anchor_bootstrap':
        from .anchor_bootstrap import execute as bootstrap
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return bootstrap(req)
        finally:RUN_LOCK.release()
    if op=='human_canonical_fusion':
        from .canonical_photo_fusion import execute as canonical
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return canonical(req)
        finally:RUN_LOCK.release()
    if op=='human_expression':
        from .expression_geometry import execute as expression
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return expression(req)
        finally:RUN_LOCK.release()
    if op in ('human_detect','human_reviewed_landmarks','human_reviewed_bootstrap','human_reviewed_auto_camera'):
        from .face_observations import execute as face
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return face(req)
        finally:RUN_LOCK.release()
    if op in ('human_refine','human_expression_refine'):
        from .landmark_surface import execute as deform
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return deform(req)
        finally:RUN_LOCK.release()
    if op in ('human_landmarks','human_track'):
        from .human_geometry import execute as human
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return human(req)
        finally:RUN_LOCK.release()
    if op in ('marker_hull','marker_prior'):
        from .marker_reconstruction import execute as metric
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return metric(req)
        finally:RUN_LOCK.release()
    if op=='calibrate_markers':
        from .calibration import execute as calibrate
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return calibrate(req)
        finally:RUN_LOCK.release()
    if op in ('calibrated_hull','calibrated_prior'):
        from .visual_hull import execute as hull
        if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view job is already running')
        try:return hull(req)
        finally:RUN_LOCK.release()
    if op=='status':
        result={'configured':engine() is not None,'engine':'COLMAP','dense_requires_cuda':True,'inference_verified':False}
        if req.get('human') is True:
            from .human_runtime import runtime_status
            result['human']=runtime_status()
        return result
    if op=='inspect':
        with tempfile.TemporaryDirectory(prefix='ezcad-frames-') as tmp:
            folder,rows,hashes=prepare(req,Path(tmp))
            assess_views(folder,rows,thumbnails=req.get('thumbnails') is True)
            overlap=assess_overlap(folder,rows)
            recommendation='Feature links are tentative; camera registration is required to establish coverage.'
            if len(overlap['components'])>1:
                recommendation='Capture intermediate views to connect isolated or disconnected groups. '+recommendation
            return {'views':rows,'source_hashes':hashes,'count':len(rows),'flagged_views':sum(bool(r['quality_flags']) for r in rows),'coverage':'unverified','overlap':overlap,'recommendation':recommendation}
    if op=='register':return registration_assessment(req)
    if op=='reconstruct':
        if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated reconstruction; exact likeness and unseen surfaces are not guaranteed')
        return reconstruct(req)
    raise ValueError('Unsupported multi-view operation')
