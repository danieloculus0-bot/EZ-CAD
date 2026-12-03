"""Explicit high-detail STL export, independent of the editable CAD body limit."""
import hashlib
import io
import json
import math
import struct

import numpy as np
import trimesh

MAX_EXPORT_FACES = 1_000_000
MAX_EXPORT_BYTES = 32_000_000


def export_stl(data, size_mm):
    """Validate an embedded geometry-only GLB and export every triangle in mm."""
    if type(size_mm) not in (int, float) or not math.isfinite(size_mm) or not 0 < size_mm <= 1e6:
        raise ValueError('Specify a positive longest extent in mm')
    if not isinstance(data, bytes) or not 20 <= len(data) <= MAX_EXPORT_BYTES or data[:4] != b'glTF' or struct.unpack_from('<II', data, 4) != (2, len(data)):
        raise ValueError('Invalid or over-budget GLB')
    length, kind = struct.unpack_from('<I4s', data, 12)
    if kind != b'JSON' or length > len(data)-20:
        raise ValueError('Invalid GLB JSON')
    spec = json.loads(data[20:20+length])
    if any('uri' in x for x in spec.get('buffers', [])+spec.get('images', [])):
        raise ValueError('External GLB assets are not supported')
    if spec.get('images') or spec.get('textures'):
        raise ValueError('Use geometry-only high-detail output')
    scene = trimesh.load_scene(io.BytesIO(data), file_type='glb', allow_remote=False, process=False)
    parts = scene.dump()
    if not parts or any(not isinstance(p, trimesh.Trimesh) for p in parts):
        raise ValueError('Expected triangle geometry')
    count = sum(len(p.faces) for p in parts)
    if not 4 <= count <= MAX_EXPORT_FACES:
        raise ValueError('Export triangle budget exceeded')
    mesh = trimesh.util.concatenate(parts)
    if not np.isfinite(mesh.vertices).all() or not mesh.is_volume or np.any(mesh.area_faces <= 0):
        raise ValueError('Export requires a closed, consistently wound positive-volume mesh')
    mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2, [1,0,0]))
    extent = float(max(mesh.extents))
    if not math.isfinite(extent) or extent <= 1e-12:
        raise ValueError('Invalid geometry extent')
    mesh.apply_scale(size_mm/extent)
    center = mesh.bounds.mean(axis=0); center[2] = mesh.bounds[0,2]
    mesh.apply_translation(-center)
    # STL is float32. Validate the exact quantized coordinates before export.
    q = mesh.vertices.astype(np.float32)
    if not np.isfinite(q).all() or len(np.unique(q,axis=0)) != len(q):
        raise ValueError('STL precision would merge distinct vertices')
    quantized = trimesh.Trimesh(vertices=q, faces=mesh.faces, process=False)
    if not quantized.is_volume or np.any(quantized.area_faces <= 0):
        raise ValueError('STL precision would invalidate geometry')
    stl = quantized.export(file_type='stl')
    if len(stl) != 84+50*count or struct.unpack_from('<I',stl,80)[0] != count:
        raise ValueError('STL triangle count changed')
    # Verify serialized coordinates, not just the header count.
    records = np.frombuffer(stl, offset=84, dtype=np.dtype([('normal','<f4',(3,)),('vertices','<f4',(3,3)),('attribute','<u2')]))
    for start in range(0,count,65536):
        end=min(start+65536,count)
        if not np.array_equal(records['vertices'][start:end],q[mesh.faces[start:end]]):
            raise ValueError('STL serialization changed triangle coordinates')
    return stl, {'method':'full_resolution_binary_stl','triangles':count,'vertices':len(q),
        'source_sha256':hashlib.sha256(data).hexdigest(),'artifact_sha256':hashlib.sha256(stl).hexdigest(),
        'bytes':len(stl),'bounds_mm':quantized.bounds.tolist(),'volume_mm3':float(quantized.volume),
        'watertight':bool(quantized.is_watertight),'components':int(quantized.body_count),
        'euler_number':int(quantized.euler_number),'native_import':False,'decimated':False,
        'size_mm_user_selected':float(size_mm),'physical_scale_verified':False,
        'limitations':'Scale is user-selected; STL coordinates are in mm. Export-only geometry; no independent reconstruction accuracy or self-intersection certification.'}
