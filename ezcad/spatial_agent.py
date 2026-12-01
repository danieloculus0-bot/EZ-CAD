"""Headless local capture inspection. Raw media stays outside Core orchestration logs."""
import base64
import json
import os
import re
from pathlib import Path
from . import multiview

CAPTURE_ROOT=Path('/var/lib/bean/spatial-captures')
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')
FILE=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')

def status():
    from .generation import engine_config
    return {'single_view':{'engine':'TripoSR','configured':engine_config() is not None,'inference_verified':False},
            'multi_view':{'engine':'COLMAP','configured':multiview.engine() is not None,'dense_requires_cuda':True,'inference_verified':False},
            'local_capture_inspection':True,'capture_root_present':CAPTURE_ROOT.is_dir(),
            'reconstruction_enabled_in_core':False,'raw_media_in_receipts':False}

def read_capture(capture_id):
    if not isinstance(capture_id,str) or not ID.fullmatch(capture_id):raise ValueError('Invalid owner-staged capture ID')
    root=CAPTURE_ROOT.resolve(strict=True)
    folder=root/capture_id
    if folder.is_symlink() or not folder.is_dir() or folder.resolve()!=folder:raise ValueError('Capture is unavailable')
    manifest=folder/'capture.json'
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size>16384:raise ValueError('Invalid owner-staged capture manifest')
    spec=json.loads(manifest.read_text(encoding='utf-8'))
    if not isinstance(spec,dict) or set(spec)-{'source_kind','files','frame_count'}:raise ValueError('Invalid capture manifest')
    kind=spec.get('source_kind');files=spec.get('files')
    if not isinstance(files,list) or (kind=='photos' and not 8<=len(files)<=48) or (kind=='video' and len(files)!=1) or kind not in ('photos','video'):
        raise ValueError('Invalid capture source count')
    if any(not isinstance(f,str) or not FILE.fullmatch(f) or f=='capture.json' for f in files) or len(set(files))!=len(files):raise ValueError('Invalid capture filenames')
    total=0;encoded=[]
    for name in files:
        path=folder/name
        if path.is_symlink() or not path.is_file() or path.resolve().parent!=folder:raise ValueError('Capture file unavailable')
        limit=multiview.MAX_VIDEO if kind=='video' else 10_000_000
        with path.open('rb') as stream:raw=stream.read(limit+1)
        total+=len(raw)
        if not 0<len(raw)<=limit or total>(multiview.MAX_VIDEO if kind=='video' else multiview.MAX_PHOTOS):raise ValueError('Capture exceeds bounded media size')
        encoded.append(base64.b64encode(raw).decode())
    req={'operation':'inspect','source_kind':kind}
    if kind=='photos':req['images']=encoded
    else:req.update(video=encoded[0],extension=Path(files[0]).suffix.lstrip('.').lower(),frame_count=spec.get('frame_count',32))
    result=multiview.execute(req)
    # No original filenames, raw media, or filesystem locations in the durable result.
    return {'capture_id':capture_id,'source_kind':kind,'count':result['count'],'source_hashes':result['source_hashes'],'views':result['views'],
            'reconstructed':False,'scale_calibrated':False,'raw_media_in_receipts':False}

