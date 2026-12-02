"""Acceptance gate: import the exact neural output into native CAD, then reopen STL."""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, export


def sha(data):
    return hashlib.sha256(data).hexdigest()


def accept(directory):
    receipt = json.loads((directory/'receipt.json').read_text())
    raw = (directory/'reconstructed.glb').read_bytes()
    if receipt.get('actual_neural_inference') is not True or receipt.get('output_sha256') != sha(raw):
        raise ValueError('Missing or mismatched inference receipt')
    repair_receipt = json.loads((directory/'repair-receipt.json').read_text())
    repaired = (directory/'repaired.glb').read_bytes()
    if repair_receipt.get('passed') is not True or repair_receipt.get('source_sha256') != sha(raw) or repair_receipt.get('output_sha256') != sha(repaired):
        raise ValueError('Missing or mismatched repair provenance')
    body = {'id':'generated','type':'mesh_body','format':'glb',
            'source':base64.b64encode(repaired).decode(),'source_sha256':sha(repaired),
            'size_mm':100,'mesh_operation':'separate'}
    mesh, digest = load_body(body)
    if digest != sha(repaired) or not mesh.is_volume:
        raise ValueError('Native import failed integrity or closed-volume gate')
    if not math.isclose(float(max(mesh.extents)),100,abs_tol=1e-6):
        raise ValueError('Native physical scaling failed')
    if not math.isclose(float(mesh.bounds[0,2]),0,abs_tol=1e-6):
        raise ValueError('Native grounding failed')
    model = {'version':1,'features':[body]}
    target = directory/'cad-scaled-100mm.stl'
    export(model,target,'STL')
    reopened = trimesh.load_mesh(target,process=True)
    if not isinstance(reopened,trimesh.Trimesh) or not reopened.is_volume:
        raise ValueError('Reopened CAD STL is not a closed positive volume')
    if not np.allclose(reopened.extents,mesh.extents,rtol=1e-6,atol=1e-4):
        raise ValueError('Export changed physical dimensions')
    if not math.isclose(reopened.volume,mesh.volume,rel_tol=1e-5,abs_tol=1e-5):
        raise ValueError('Export changed volume')
    if (directory/'reconstructed.glb').read_bytes()!=raw:
        raise ValueError('CAD import modified the generated source')
    result={'passed':True,'source_glb_sha256':digest,'original_inference_sha256':sha(raw),'stl_sha256':sha(target.read_bytes()),
            'triangles':len(reopened.faces),'bounds_mm':reopened.extents.tolist(),
            'volume_mm3':float(reopened.volume),'watertight':True,
            'scale_mm':100,'scale_is_user_selected_not_recovered':True,
            'independent_likeness_validated':False}
    (directory/'cad-import-receipt.json').write_text(json.dumps(result,indent=2))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--directory',type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(accept(a.directory),indent=2))
