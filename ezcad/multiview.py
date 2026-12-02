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

def frame_extract(path,folder,count=32):
    """Uniformly sample candidate times; reject exact duplicate frames. No face or body editing."""
    import cv2
    if type(count) is not int or not 8<=count<=MAX_VIEWS:raise ValueError('Choose 8–48 frames')
    cap=cv2.VideoCapture(str(path));rows=[];seen=set()
    try:
        if not cap.isOpened():raise ValueError('Video could not be decoded')
        fps=float(cap.get(cv2.CAP_PROP_FPS));total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(fps) or fps<=0 or total<8 or total/fps>180:raise ValueError('Use a decodable video with 8+ frames, at most 3 minutes')
        for i in sorted({round(j*(total-1)/(count-1)) for j in range(count)}):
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
        rows=frame_extract(path,folder,req.get('frame_count',32))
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

def reconstruct(req):
    if not RUN_LOCK.acquire(blocking=False):raise ValueError('A multi-view reconstruction is already running')
    try:
        exe=engine()
        if exe is None:raise ValueError('Install CUDA-enabled COLMAP or configure EZCAD_COLMAP')
        import trimesh
        import numpy as np
        with tempfile.TemporaryDirectory(prefix='ezcad-multiview-') as tmp:
            root=Path(tmp);folder,rows,hashes=prepare(req,root)
            db=root/'database.db';sparse=root/'sparse';sparse.mkdir();dense=root/'dense';dense.mkdir()
            extraction=option(exe,'feature_extractor','--SiftExtraction.use_gpu','--FeatureExtraction.use_gpu')
            matching=option(exe,'exhaustive_matcher','--SiftMatching.use_gpu','--FeatureMatching.use_gpu')
            camera='1' if req.get('source_kind')=='video' else '0'
            run(exe,root,'feature_extractor',['--database_path',db,'--image_path',folder,'--ImageReader.single_camera',camera,extraction,'0'])
            run(exe,root,'exhaustive_matcher',['--database_path',db,matching,'0'])
            run(exe,root,'mapper',['--database_path',db,'--image_path',folder,'--output_path',sparse])
            candidates=[p for p in sparse.iterdir() if p.is_dir() and registered(p)>0]
            if not candidates:raise ValueError('Camera registration failed; use overlapping views of a static subject')
            best=max(candidates,key=registered);n=registered(best)
            if n<max(6,math.ceil(.6*len(rows))):raise ValueError(f'Only {n}/{len(rows)} views registered; capture more overlapping viewpoints')
            run(exe,root,'image_undistorter',['--image_path',folder,'--input_path',best,'--output_path',dense,'--output_type','COLMAP','--max_image_size','1600'])
            run(exe,root,'patch_match_stereo',['--workspace_path',dense,'--workspace_format','COLMAP','--PatchMatchStereo.geom_consistency','true'],1800)
            cloud=dense/'fused.ply';surface=dense/'surface.ply'
            run(exe,root,'stereo_fusion',['--workspace_path',dense,'--workspace_format','COLMAP','--input_type','geometric','--output_path',cloud])
            run(exe,root,'poisson_mesher',['--input_path',cloud,'--output_path',surface])
            if not surface.is_file() or surface.stat().st_size>200_000_000:raise ValueError('No bounded dense surface produced')
            m=trimesh.load_mesh(surface,process=True)
            if not isinstance(m,trimesh.Trimesh) or len(m.faces)<100 or not np.isfinite(m.vertices).all() or min(m.extents)<=1e-9:raise ValueError('Reconstruction produced no meaningful 3D surface')
            data=m.export(file_type='glb')
            if len(data)>32_000_000:raise ValueError('Mesh exceeds 32 MB; reduce capture size or simplify in a separate workflow')
            return {'kind':'multiview','glb':base64.b64encode(data).decode(),'artifact_sha256':sha(data),'source_sha256':sha(json.dumps(hashes,separators=(',',':')).encode()),'source_hashes':hashes,'views':rows,'registered_views':n,'triangles':len(m.faces),'watertight':bool(m.is_watertight),'positive_volume':bool(m.is_volume),'native_import':len(data)<=8_000_000 and len(m.faces)<=250_000,'estimated':True,'scale_calibrated':False,'engine':'COLMAP dense photogrammetry'}
    finally:RUN_LOCK.release()

def execute(req):
    op=req.get('operation')
    if op=='status':return {'configured':engine() is not None,'engine':'COLMAP','dense_requires_cuda':True,'inference_verified':False}
    if op=='inspect':
        with tempfile.TemporaryDirectory(prefix='ezcad-frames-') as tmp:
            folder,rows,hashes=prepare(req,Path(tmp))
            assess_views(folder,rows,thumbnails=req.get('thumbnails') is True)
            return {'views':rows,'source_hashes':hashes,'count':len(rows),'flagged_views':sum(bool(r['quality_flags']) for r in rows),'coverage':'unverified','recommendation':'Review flagged views and retain overlapping views of a static subject; camera registration is required to establish coverage.'}
    if op=='reconstruct':
        if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated reconstruction; exact likeness and unseen surfaces are not guaranteed')
        return reconstruct(req)
    raise ValueError('Unsupported multi-view operation')
