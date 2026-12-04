"""Explicit, checksum-pinned local human model provisioning. No photo IO."""
import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import urllib.request

from .makehuman_reference import ASSET,URL,SIZE,SHA256

MODELS={
    ASSET:(URL,SIZE,SHA256),
    'pose_landmarker_full.task':('https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task',9398198,'5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1'),
    'face_landmarker.task':('https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',3758596,'64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff'),
    'u2net.onnx':('https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx',175997641,'8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491'),
}


def directory():
    return Path.home()/'.ezcad'/'human-models-v1'


def verified(name,root=None):
    p=(directory() if root is None else Path(root))/name
    _,size,digest=MODELS[name]
    try:
        if not p.is_file() or p.stat().st_size!=size:return None
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:return None
        return p
    except OSError:return None


def available(module):
    try:return importlib.util.find_spec(module) is not None
    except (ImportError,ValueError):return False


def runtime_status():
    from .face_observations import configured_model
    return {'landmarks_ready':configured_model() is not None,
            'anatomical_reference_ready':verified(ASSET) is not None,
            'body_landmarks_ready':available('mediapipe') and verified('pose_landmarker_full.task') is not None,
            'foreground_ready':available('onnxruntime') and verified('u2net.onnx') is not None,
            'can_provision':available('mediapipe') and available('onnxruntime'),
            'download_bytes':sum(spec[1] for name,spec in MODELS.items() if verified(name) is None),
            'supplied_masks_supported':True,'supplied_observations_supported':True}


def provision(root=None):
    root=directory() if root is None else Path(root)
    root.mkdir(parents=True,exist_ok=True)
    for name,(url,size,digest) in MODELS.items():
        if verified(name,root) is not None:continue
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=root,prefix='.download-',delete=False) as out:
                tmp=Path(out.name);count=0;sha=hashlib.sha256();start=time.monotonic()
                with urllib.request.urlopen(url,timeout=30) as response:
                    if not response.geturl().startswith('https://'):
                        raise ValueError('Model download did not use HTTPS')
                    while True:
                        if time.monotonic()-start>600:raise ValueError('Model download exceeded time limit')
                        chunk=response.read(1024*1024)
                        if not chunk:break
                        count+=len(chunk)
                        if count>size:raise ValueError('Model download exceeds expected size')
                        sha.update(chunk);out.write(chunk)
                if count!=size or sha.hexdigest()!=digest:raise ValueError('Model checksum or size mismatch: '+name)
                out.flush();os.fsync(out.fileno())
            os.replace(tmp,root/name)
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    return {name:spec[2] for name,spec in MODELS.items()}


def foreground_session():
    path=verified('u2net.onnx')
    if path is None:raise ValueError('Install the local human foreground model first')
    try:import onnxruntime as ort
    except ImportError as exc:raise ValueError('Local foreground runtime unavailable') from exc
    opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
    return ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider'])


def foreground_mask(session,image):
    import numpy as np
    from PIL import Image
    rgb=np.asarray(image.convert('RGB').resize((320,320),Image.Resampling.LANCZOS),dtype=np.float32)
    rgb/=max(float(rgb.max()),1e-6)
    rgb=(rgb-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
    value=session.run(None,{session.get_inputs()[0].name:np.ascontiguousarray(rgb.transpose(2,0,1)[None])})[0]
    pred=np.asarray(value[0,0],np.float32)
    if pred.shape!=(320,320) or not np.isfinite(pred).all() or float(np.ptp(pred))<=1e-8:
        raise ValueError('Foreground segmentation returned no usable mask')
    alpha=Image.fromarray(np.uint8(np.clip((pred-pred.min())/np.ptp(pred),0,1)*255))
    return np.asarray(alpha.resize(image.size,Image.Resampling.LANCZOS))>=128
