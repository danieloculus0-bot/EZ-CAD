"""Optional external TripoSG adapter. Never downloads weights during inference."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import threading

SOURCE_REVISION='fc5c40990181e2a756c4e0b1c2f4d6b5202faf8c'
WEIGHT_REVISION='e397cc27a0b3e464258e31fdfdfc4b736018b25f'
LOCK=threading.Lock()


def config():
    # External installation only; do not ship third-party code or weights.
    path=Path(os.environ.get('EZCAD_TRIPOSG_CONFIG',str(Path.home()/'.ezcad'/'triposg'/'engine.json')))
    try:
        if path.stat().st_size>65536:return None
        cfg=json.loads(path.read_text(encoding='utf-8'))
        if cfg.get('license_reviewed') is not True or cfg.get('source_revision')!=SOURCE_REVISION or cfg.get('weight_revision')!=WEIGHT_REVISION:return None
        root,python,weights=(Path(cfg[k]) for k in ('root','python','weights'))
        if not all(p.is_absolute() for p in (root,python,weights)):return None
        if not python.is_file() or not (root/'triposg'/'pipelines'/'pipeline_triposg.py').is_file() or not (weights/'model_index.json').is_file():return None
        return root,python,weights
    except (OSError,ValueError,KeyError,TypeError):return None


def parameters(steps,seed):
    if type(steps) is not int or not 20<=steps<=100:raise ValueError('Choose 20–100 TripoSG inference steps')
    if type(seed) is not int or not 0<=seed<=2**32-1:raise ValueError('Choose a 32-bit unsigned seed')
    return steps,seed


def run(raw,*,allow_estimate=False,steps=50,seed=42,device='auto',remove_background=True,foreground_ratio=.85):
    from .generation import image_info, engine_env, sha
    from .hybrid import MAX_MESH_BYTES
    from .photo_conditioning import prepare_photo_input
    if allow_estimate is not True:raise ValueError('Confirm estimated 3D geometry')
    if device not in ('auto','cuda:0'):raise ValueError('TripoSG requires a CUDA GPU; use TripoSR for CPU')
    steps,seed=parameters(steps,seed)
    image_info(raw)
    cfg=config()
    if cfg is None:raise ValueError('External TripoSG is not configured and license-reviewed')
    root,python,weights=cfg
    if not LOCK.acquire(blocking=False):raise ValueError('A TripoSG job is already running')
    try:
        # Keep the original bytes untouched. For alpha images, the worker uses
        # supplied mask; opaque inputs use optional local U2Net, never BRIA.
        prepared,prep=prepare_photo_input(raw,foreground_ratio,remove_background)
        with tempfile.TemporaryDirectory(prefix='ezcad-triposg-') as tmp:
            t=Path(tmp);source=t/'source';source.write_bytes(raw)
            out=t/'mesh.glb';receipt=t/'receipt.json'
            mask=weights.parent/'u2net.onnx'
            if remove_background:
                from PIL import Image
                import io
                with Image.open(io.BytesIO(raw)) as im:
                    opaque=im.convert('RGBA').getchannel('A').getextrema()==(255,255)
                if opaque:
                    if not mask.is_file():raise ValueError('TripoSG opaque input needs local U2Net weights or disable background removal')
                    with mask.open('rb') as h:
                        if hashlib.file_digest(h,lambda:hashlib.md5(usedforsecurity=False)).hexdigest()!='60024c5c889badc19c04ad937298a77b':
                            raise ValueError('Local U2Net checkpoint failed verification')
            cmd=[str(python),str(Path(__file__).with_name('triposg_worker.py').resolve()),'--root',str(root),'--weights',str(weights),'--input',str(source),'--output',str(out),'--receipt',str(receipt),'--steps',str(steps),'--seed',str(seed),'--ratio',str(foreground_ratio)]
            if remove_background:cmd.append('--remove-background')
            env={**engine_env(),'HF_HUB_DISABLE_TELEMETRY':'1','U2NET_HOME':str(weights.parent)}
            with (t/'worker.log').open('wb') as log:
                try:
                    result=subprocess.run(cmd,cwd=t,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=1800,check=False)
                except (OSError,subprocess.TimeoutExpired) as exc:raise ValueError('TripoSG runtime failed or timed out') from exc
            if result.returncode:raise ValueError('External TripoSG inference failed; check CUDA, dependencies, local weights and mesh budget')
            if not out.is_file() or not 20<=out.stat().st_size<=MAX_MESH_BYTES or not receipt.is_file() or receipt.stat().st_size>65536:
                raise ValueError('TripoSG returned no bounded native GLB and receipt')
            data=out.read_bytes()
            if data[:4]!=b'glTF' or struct.unpack_from('<II',data,4)!=(2,len(data)):raise ValueError('Invalid TripoSG GLB')
            report=json.loads(receipt.read_text(encoding='utf-8'))
            if report.get('source_sha256')!=sha(raw) or report.get('artifact_sha256')!=sha(data) or report.get('actual_neural_inference') is not True or report.get('source_revision')!=SOURCE_REVISION or report.get('weight_revision')!=WEIGHT_REVISION:
                raise ValueError('TripoSG receipt mismatch')
            if source.read_bytes()!=raw:raise ValueError('Original source changed')
            return data,report
    finally:LOCK.release()
