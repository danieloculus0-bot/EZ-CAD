"""Real upstream inference acceptance. No substitute geometry or mocked weights."""
import argparse,base64,hashlib,json,os,time
from pathlib import Path
import trimesh
import numpy as np
from PIL import Image
from ezcad.generation import execute, engine_config, probe_device

def main():
    p=argparse.ArgumentParser();p.add_argument('--engine',type=Path,required=True);p.add_argument('--image',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--device',default='cpu');p.add_argument('--resolution',type=int,choices=(128,192,256),default=128);p.add_argument('--prepare',choices=('original','auto','alpha','framed'),default='original');a=p.parse_args()
    cfg=json.loads(a.engine.read_text())
    for key in ('root','python','weights'):os.environ['EZCAD_TRIPOSR_'+key.upper()]=cfg[key]
    raw=a.image.read_bytes();start=time.monotonic()
    with (Path(cfg['weights'])/'model.ckpt').open('rb') as f:actual_sha=hashlib.file_digest(f,'sha256').hexdigest()
    if actual_sha!=cfg['checkpoint_sha256']:raise ValueError('Checkpoint digest mismatch')
    actual_device=probe_device(engine_config(),a.device)
    result=execute({'operation':'photo_mesh','source':base64.b64encode(raw).decode(),'allow_estimate':True,'device':actual_device,'resolution':a.resolution,'preparation':a.prepare})
    data=base64.b64decode(result['glb'],validate=True)
    a.output.mkdir(parents=True,exist_ok=True);path=a.output/'reconstructed.glb';path.write_bytes(data)
    scene=trimesh.load_scene(path,process=False)
    parts=scene.dump()
    if not len(parts) or any(not isinstance(m,trimesh.Trimesh) for m in parts):raise ValueError('Invalid mesh output')
    mesh=trimesh.util.concatenate(parts)
    mesh.merge_vertices()
    if len(mesh.faces)<100 or not np.isfinite(mesh.vertices).all() or min(mesh.extents)<=1e-6:raise ValueError('No meaningful 3D mesh')
    assert result['source_sha256']==hashlib.sha256(raw).hexdigest()
    assert result['artifact_sha256']==hashlib.sha256(data).hexdigest()
    receipt={'actual_neural_inference':True,'source_revision':cfg['source_revision'],'checkpoint_sha256':cfg['checkpoint_sha256'],'source_sha256':result['source_sha256'],'output_sha256':result['artifact_sha256'],'vertices':len(mesh.vertices),'triangles':len(mesh.faces),'bounds':mesh.extents.tolist(),'watertight':bool(mesh.is_watertight),'vertex_color':mesh.visual.kind=='vertex','elapsed_seconds':round(time.monotonic()-start,2),'device':actual_device,'resolution':a.resolution,'estimated_geometry':True,'fits_native_mesh_limits':len(data)<=8_000_000 and len(mesh.faces)<=250_000,'positive_volume':bool(mesh.is_volume),'connected_components':len(mesh.split(only_watertight=False))}
    receipt['preparation_mode']=a.prepare
    receipt['inference_input_sha256']=result.get('inference_input_sha256',result['source_sha256'])
    if a.prepare!='original':
        prepared=base64.b64decode(result['prepared_png'],validate=True)
        if hashlib.sha256(prepared).hexdigest()!=receipt['inference_input_sha256']:raise ValueError('Prepared image digest mismatch')
        (a.output/'prepared.png').write_bytes(prepared)
        (a.output/'preparation-receipt.json').write_text(json.dumps(result['preparation'],indent=2))
    (a.output/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
    # Export real inferred geometry, not a substitute mesh. STL is geometry-only.
    mesh.export(a.output/'reconstructed.stl')
    if not receipt['fits_native_mesh_limits']:raise ValueError('Reconstruction exceeds native EZ-CAD mesh import limits')
    if not mesh.is_volume:print('Inference succeeded; topology repair required in separate acceptance stage.')
if __name__=='__main__':main()
