"""Real upstream inference acceptance. No substitute geometry or mocked weights."""
import argparse,base64,hashlib,json,os,time
from pathlib import Path
import trimesh
import numpy as np
from PIL import Image
from ezcad.generation import execute

def main():
    p=argparse.ArgumentParser();p.add_argument('--engine',type=Path,required=True);p.add_argument('--image',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--device',default='cpu');a=p.parse_args()
    cfg=json.loads(a.engine.read_text())
    for key in ('root','python','weights'):os.environ['EZCAD_TRIPOSR_'+key.upper()]=cfg[key]
    raw=a.image.read_bytes();start=time.monotonic()
    result=execute({'operation':'photo_mesh','source':base64.b64encode(raw).decode(),'allow_estimate':True,'device':a.device,'resolution':128})
    data=base64.b64decode(result['glb'],validate=True)
    a.output.mkdir(parents=True,exist_ok=True);path=a.output/'reconstructed.glb';path.write_bytes(data)
    scene=trimesh.load_scene(path,process=False)
    parts=scene.dump()
    if not len(parts) or any(not isinstance(m,trimesh.Trimesh) for m in parts):raise ValueError('Invalid mesh output')
    mesh=trimesh.util.concatenate(parts)
    if len(mesh.faces)<100 or not np.isfinite(mesh.vertices).all() or min(mesh.extents)<=1e-6:raise ValueError('No meaningful 3D mesh')
    assert result['source_sha256']==hashlib.sha256(raw).hexdigest()
    assert result['artifact_sha256']==hashlib.sha256(data).hexdigest()
    receipt={'actual_neural_inference':True,'source_revision':cfg['source_revision'],'checkpoint_sha256':cfg['checkpoint_sha256'],'source_sha256':result['source_sha256'],'output_sha256':result['artifact_sha256'],'vertices':len(mesh.vertices),'triangles':len(mesh.faces),'bounds':mesh.extents.tolist(),'watertight':bool(mesh.is_watertight),'vertex_color':mesh.visual.kind=='vertex','elapsed_seconds':round(time.monotonic()-start,2),'device':a.device,'resolution':128,'estimated_geometry':True}
    (a.output/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
