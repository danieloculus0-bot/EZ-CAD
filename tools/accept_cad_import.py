"""Qualify exact real-inference artifacts through the current CAD export pipeline."""
import argparse
import base64
import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np
import trimesh


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def roundtrip(raw, digest, output):
    from ezcad.hybrid import load_body
    from ezcad.kernel import export_model

    if sha(raw) != digest:
        raise ValueError('Generated GLB digest mismatch')
    body = {'id': 'generated', 'type': 'mesh_body', 'format': 'glb',
            'source': base64.b64encode(raw).decode(), 'source_sha256': digest,
            'size_mm': 100, 'mesh_operation': 'separate'}
    model = {'version': 1, 'units': 'mm', 'features': [body]}
    saved = json.dumps(model, sort_keys=True)
    mesh, actual = load_body(body)
    if actual != digest or not mesh.is_volume:
        raise ValueError('CAD insertion failed source integrity or closed volume')
    if not math.isclose(float(max(mesh.extents)), 100, abs_tol=1e-6):
        raise ValueError('CAD insertion failed requested scale')
    if not math.isclose(float(mesh.bounds[0, 2]), 0, abs_tol=1e-6):
        raise ValueError('CAD insertion failed grounding')
    export_model(model, output, 'STL')
    data = output.read_bytes()
    reopened = trimesh.load_mesh(io.BytesIO(data), file_type='stl', process=True)
    if not isinstance(reopened, trimesh.Trimesh) or not reopened.is_volume:
        raise ValueError('Reopened CAD STL is not a closed positive volume')
    if not np.allclose(reopened.bounds, mesh.bounds, rtol=1e-6, atol=1e-4):
        raise ValueError('CAD STL changed placement or dimensions')
    if not math.isclose(float(reopened.volume), float(mesh.volume), rel_tol=1e-5, abs_tol=1e-5):
        raise ValueError('CAD STL changed volume')
    components = len(mesh.split(only_watertight=False, repair=False))
    if len(reopened.split(only_watertight=False, repair=False)) != components:
        raise ValueError('CAD STL changed component count')
    if json.dumps(model, sort_keys=True) != saved:
        raise ValueError('CAD export mutated the source document')
    return {'passed': True, 'source_glb_sha256': digest, 'stl_sha256': sha(data),
            'bounds_mm': reopened.bounds.tolist(), 'volume_mm3': float(reopened.volume),
            'triangles': len(reopened.faces), 'components': components,
            'scale_mm': 100, 'scale_is_user_selected_not_recovered': True,
            'independent_likeness_validated': False}


def accept(directory):
    receipt = json.loads((directory / 'receipt.json').read_text())
    if receipt.get('actual_neural_inference') is not True:
        raise ValueError('Missing real inference receipt')
    path = directory / 'reconstructed.glb'
    raw = path.read_bytes()
    result = roundtrip(raw, receipt.get('output_sha256'), directory / 'cad-scaled-100mm.stl')
    if path.read_bytes() != raw:
        raise ValueError('CAD export changed the original inference artifact')
    result.update(inference_receipt_sha256=sha((directory / 'receipt.json').read_bytes()),
                  checkpoint_sha256=receipt.get('checkpoint_sha256'),
                  evidence_origin='same_job_inference_receipt')
    (directory / 'cad-import-receipt.json').write_text(json.dumps(result, indent=2, allow_nan=False))
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(accept(args.directory), indent=2, allow_nan=False))
