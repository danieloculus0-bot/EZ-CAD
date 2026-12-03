"""Run a locally installed TripoSG pipeline in an isolated subprocess."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import time


def main():
    p=argparse.ArgumentParser()
    for key in ('root','weights','input','output','receipt'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--steps',type=int,required=True);p.add_argument('--seed',type=int,required=True)
    p.add_argument('--ratio',type=float,required=True);p.add_argument('--remove-background',action='store_true')
    a=p.parse_args()
    from triposg_adapter import SOURCE_REVISION,WEIGHT_REVISION,parameters
    parameters(a.steps,a.seed)
    if not .55<=a.ratio<=.85:raise ValueError('Invalid foreground ratio')
    # Check the exact external source revision and reject tracked modifications.
    revision=subprocess.check_output(['git','-C',str(a.root),'rev-parse','HEAD'],text=True,timeout=20).strip()
    if revision!=SOURCE_REVISION or subprocess.check_output(['git','-C',str(a.root),'status','--porcelain','--untracked-files=no'],text=True,timeout=20).strip():
        raise ValueError('Unexpected external TripoSG source')
    sys.path.insert(0,str(a.root))
    import math
    import numpy as np
    import torch
    import trimesh
    from PIL import Image, ImageOps
    from triposg.pipelines.pipeline_triposg import TripoSGPipeline
    if not torch.cuda.is_available():raise ValueError('CUDA unavailable')
    if torch.cuda.get_device_properties(0).total_memory<8_000_000_000:raise ValueError('TripoSG requires approximately 8 GB VRAM')
    raw=a.input.read_bytes()
    with Image.open(io.BytesIO(raw)) as im:
        rgba=ImageOps.exif_transpose(im).convert('RGBA')
    alpha=rgba.getchannel('A')
    if alpha.getextrema()==(255,255) and a.remove_background:
        # Separately provisioned checksum-verified U2Net, no BRIA model.
        from rembg import new_session, remove
        rgba=remove(rgba,session=new_session('u2net')).convert('RGBA')
        alpha=rgba.getchannel('A')
        method='automatic_local_background_removal'
    else:method='supplied_alpha_on_white' if alpha.getextrema()!=(255,255) else 'aspect_preserved_rgb'
    box=alpha.getbbox()
    if box is None:raise ValueError('No visible foreground')
    rgba=rgba.crop(box);rgba.thumbnail((1024,1024),Image.Resampling.LANCZOS)
    side=math.ceil(max(rgba.size)/a.ratio) if method!='aspect_preserved_rgb' else max(rgba.size)
    image=Image.new('RGB',(side,side),'white')
    image.paste(rgba,((side-rgba.width)//2,(side-rgba.height)//2),rgba.getchannel('A'))
    buf=io.BytesIO();image.save(buf,format='PNG')
    start=time.monotonic()
    pipe=TripoSGPipeline.from_pretrained(str(a.weights),local_files_only=True).to('cuda',torch.float16)
    with torch.inference_mode():
        outputs=pipe(image=image,generator=torch.Generator(device='cuda').manual_seed(a.seed),
            num_inference_steps=a.steps,guidance_scale=7.0,num_tokens=2048,
            use_flash_decoder=True,flash_octree_depth=9).samples
    vertices,faces=outputs[0]
    vertices=np.asarray(vertices,dtype=np.float32);faces=np.asarray(faces)
    if vertices.ndim!=2 or vertices.shape[1]!=3 or faces.ndim!=2 or faces.shape[1]!=3 or not np.issubdtype(faces.dtype,np.integer) or not len(vertices) or not 100<=len(faces)<=250000 or not np.isfinite(vertices).all() or faces.min()<0 or faces.max()>=len(vertices):
        raise ValueError('Invalid or over-budget inferred geometry')
    mesh=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    if min(mesh.extents)<=1e-8:raise ValueError('No meaningful volume')
    data=mesh.export(file_type='glb')
    if len(data)>8_000_000:raise ValueError('Native GLB exceeds byte budget')
    a.output.write_bytes(data)
    sha=lambda b:hashlib.sha256(b).hexdigest()
    a.receipt.write_text(json.dumps({'engine':'TripoSG','actual_neural_inference':True,
        'source_revision':revision,'weight_revision':WEIGHT_REVISION,'weight_revision_verified':False,
        'source_sha256':sha(raw),'artifact_sha256':sha(data),'inference_sha256':sha(buf.getvalue()),
        'method':method,'original_unchanged':True,'inference_dimensions':list(image.size),
        'steps':a.steps,'seed':a.seed,'latent_tokens':2048,'flash_octree_depth':9,
        'triangles':len(mesh.faces),'vertices':len(mesh.vertices),'watertight':bool(mesh.is_watertight),
        'positive_volume':bool(mesh.is_volume),'elapsed_seconds':time.monotonic()-start,
        'device':'cuda:0','geometry_only':True,'physical_scale_verified':False},allow_nan=False),encoding='utf-8')


if __name__=='__main__':main()
