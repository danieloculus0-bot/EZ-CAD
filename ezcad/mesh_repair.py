"""Bounded, source-preserving repair of inferred triangle meshes."""
import hashlib
import io
import numpy as np
import trimesh

MAX_BYTES=32_000_000
MAX_FACES=500_000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def metrics(m):
    counts=np.bincount(m.edges_unique_inverse,minlength=len(m.edges_unique))
    return {'vertices':len(m.vertices),'triangles':len(m.faces),
            'boundary_edges':int(np.sum(counts==1)),
            'nonmanifold_edges':int(np.sum(counts>2)),
            'components':len(m.split(only_watertight=False,repair=False)),
            'watertight':bool(m.is_watertight),'winding_consistent':bool(m.is_winding_consistent),
            'positive_volume':bool(m.is_volume),'bounds':m.bounds.tolist(),
            'vertex_color':m.visual.kind=='vertex'}


def load(raw):
    if not isinstance(raw,bytes) or not 20<=len(raw)<=MAX_BYTES or raw[:4]!=b'glTF':
        raise ValueError('Expected bounded GLB source')
    import json,struct
    if struct.unpack_from('<II',raw,4)!=(2,len(raw)):raise ValueError('Invalid GLB header')
    n,kind=struct.unpack_from('<I4s',raw,12)
    if kind!=b'JSON' or n>len(raw)-20:raise ValueError('Invalid GLB JSON')
    spec=json.loads(raw[20:20+n])
    if any('uri' in x for x in spec.get('buffers',[])+spec.get('images',[])):raise ValueError('External GLB assets forbidden')
    parts=trimesh.load_scene(io.BytesIO(raw),file_type='glb',process=False,allow_remote=False).dump()
    if len(parts)!=1 or not isinstance(parts[0],trimesh.Trimesh):raise ValueError('Repair currently requires one mesh geometry')
    m=parts[0]
    if not 1<=len(m.faces)<=MAX_FACES or not np.isfinite(m.vertices).all():raise ValueError('Invalid or oversized mesh')
    if m.visual.kind=='texture':raise ValueError('Textured repair not supported; original GLB preserved')
    return m


def repair(raw):
    original=load(raw); m=original.copy()
    # Measure the physical topology rather than UV/normal vertex seams.
    m.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
    before=metrics(m)
    m.update_faces(m.nondegenerate_faces() & m.unique_faces())
    m.remove_unreferenced_vertices()
    if not len(m.faces):raise ValueError('No valid triangles after cleanup')
    trimesh.repair.fix_normals(m,multibody=True)
    # Trimesh fills only triangular and quadrilateral holes. No invented
    # large surfaces, smoothing, component deletion or vertex relocation.
    # Work component-wise to avoid mixing independent boundaries.
    pieces=m.split(only_watertight=False,repair=False)
    repaired=[]
    for part in pieces:
        if not part.is_watertight:
            trimesh.repair.fill_holes(part)
        trimesh.repair.fix_normals(part,multibody=True)
        repaired.append(part)
    out=trimesh.util.concatenate(repaired)
    after=metrics(out)
    if not np.allclose(out.bounds,m.bounds,rtol=0,atol=1e-8):raise ValueError('Repair changed cleaned mesh bounds')
    if after['components']!=len(pieces):raise ValueError('Repair unexpectedly changed component count')
    if m.visual.kind=='vertex' and out.visual.kind!='vertex':raise ValueError('Repair lost vertex colors')
    data=out.export(file_type='glb')
    # Validate serialized output, not merely in-memory flags.
    reopened=load(data);reopened.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
    final=metrics(reopened)
    if final['components']!=after['components'] or final['vertex_color']!=after['vertex_color']:
        raise ValueError('Repair serialization changed components or colors')
    passed=(final['positive_volume'] and final['boundary_edges']==0 and final['nonmanifold_edges']==0)
    return data,{'schema':'ezcad.mesh-repair.v1','source_sha256':digest(raw),'output_sha256':digest(data),
                 'before':before,'after':final,'passed':passed,'method':'weld_cleanup_small_holes_normals',
                 'removed_degenerate_or_duplicate_triangles':before['triangles']-len(m.faces),
                 'added_faces':len(out.faces)-len(m.faces),'components_deliberately_removed':0,
                 'vertex_color_conflicts_may_be_merged':True,'native_import':len(data)<=8_000_000 and final['triangles']<=250_000,
                 'self_intersection_independently_checked':False,'geometry_fidelity_independently_checked':False}
