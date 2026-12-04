"""Non-destructive mesh body + parametric solid workflow. Units are millimetres."""
import base64
import hashlib
import io
import math
import struct
import json
import numpy as np
import trimesh

MAX_MESH_BYTES=8_000_000
MAX_FACES=250_000

def active(model):
    return any(f.get('type')=='mesh_body' and not f.get('suppressed') for f in model.get('features',[]))

def native(model):
    return {**model,'features':[f for f in model['features'] if f.get('type')!='mesh_body']}

def number(x):
    x=float(x)
    if not math.isfinite(x) or abs(x)>1e6:raise ValueError('Invalid mesh dimension')
    return x

def load_body(f,retain_scene=False):
    source=f['source']
    if not isinstance(source,str) or len(source)>((MAX_MESH_BYTES+2)//3)*4:raise ValueError('Mesh source exceeds 8 MB')
    raw=base64.b64decode(source,validate=True)
    if not raw or len(raw)>MAX_MESH_BYTES:raise ValueError('Invalid mesh source size')
    digest=hashlib.sha256(raw).hexdigest()
    if f.get('source_sha256') and f['source_sha256']!=digest:raise ValueError('Mesh source hash mismatch')
    fmt=f['format']
    if fmt not in ('glb','stl'):raise ValueError('Mesh Body accepts self-contained GLB or STL')
    if fmt=='glb':
        if len(raw)<20 or raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):raise ValueError('Invalid GLB')
        length,kind=struct.unpack_from('<I4s',raw,12)
        if kind!=b'JSON' or length>len(raw)-20:raise ValueError('Invalid GLB JSON')
        spec=json.loads(raw[20:20+length])
        if any('uri' in x for x in spec.get('buffers',[])+spec.get('images',[])):raise ValueError('Use a fully embedded GLB without external assets')
    scene=trimesh.load_scene(io.BytesIO(raw),file_type=fmt,allow_remote=False,process=False)
    parts=scene.dump()
    if not parts or any(not isinstance(p,trimesh.Trimesh) for p in parts):raise ValueError('Expected triangle mesh geometry')
    if sum(len(p.faces) for p in parts)>MAX_FACES:raise ValueError('Mesh exceeds 250,000 triangles')
    m=trimesh.util.concatenate(parts)
    colors=m.visual.vertex_colors.copy() if m.visual.kind=='vertex' else None
    m=trimesh.Trimesh(vertices=m.vertices,faces=m.faces,vertex_colors=colors,process=True)
    def transform(matrix):
        m.apply_transform(matrix)
        if retain_scene or (fmt=='glb' and f.get('mesh_edits')):scene.apply_transform(matrix)
    if not len(m.faces) or not np.isfinite(m.vertices).all():raise ValueError('Empty or invalid mesh')
    if fmt=='glb':
        # glTF Y-up to CAD Z-up, preserving handedness.
        transform(trimesh.transformations.rotation_matrix(math.pi/2,[1,0,0]))
    for key,axis in zip(('rx','ry','rz'),np.eye(3)):
        transform(trimesh.transformations.rotation_matrix(math.radians(number(f.get(key,0))),axis))
    size=number(f.get('size_mm',100));extent=float(max(m.extents))
    if size<=0 or extent<=1e-12:raise ValueError('Mesh size must be positive')
    transform(trimesh.transformations.scale_matrix(size/extent))
    center=m.bounds.mean(axis=0);center[2]=m.bounds[0,2]
    transform(trimesh.transformations.translation_matrix(-center+np.array([number(f.get(k,0)) for k in ('tx','ty','tz')])))
    if 'mesh_edits' in f:
        from .hybrid_edits import apply_edits, MAX_EDITS
        if not isinstance(f['mesh_edits'], list) or len(f['mesh_edits']) > MAX_EDITS:
            raise ValueError('Invalid mesh edit list')
        if any(not isinstance(edit, dict) for edit in f['mesh_edits']):
            raise ValueError('Invalid mesh edit record')
    if f.get('mesh_edits'):
        if fmt=='glb' and any(isinstance(e,dict) and e.get('type') in ('extrude_region','fill_triangle','fill_planar_loop','extract_component','reduce_planar','refine_region','plane_cut','emboss') for e in f['mesh_edits']):
            raise ValueError('Topology-changing edits support STL only; GLB materials are not remapped')
        edited=apply_edits(m,f['mesh_edits'])
        if fmt=='glb':
            from .hybrid_scene_edits import deform_scene
            scene=deform_scene(scene,m,edited)
        elif retain_scene:
            scene=trimesh.Scene(edited)
        m=edited
    return (m,digest,scene) if retain_scene else (m,digest)

def cad_mesh(shape):
    # STL export of OCCT solid welds the independently triangulated faces.
    from cadquery import exporters
    from pathlib import Path
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'part.stl'
        exporters.export(shape,str(path),exportType='STL',tolerance=.05,angularTolerance=.1)
        m=trimesh.load_mesh(str(path),process=True)
    if not isinstance(m,trimesh.Trimesh) or not m.is_volume:raise ValueError('CAD tessellation is not a closed positive volume')
    return m

def boolean_available(model, mesh, body_id):
    """Report eligibility for a selected body, not just engine presence."""
    from .kernel import rebuild
    if any(f.get('type') == 'mesh_body' and not f.get('suppressed')
           and f.get('id') != body_id and f.get('mesh_operation', 'separate') != 'separate'
           for f in model['features']):
        return False
    part = rebuild(native(model))
    return bool(part is not None and len(part.Solids()) == 1 and mesh.is_volume
                and ('manifold' in trimesh.boolean.engines_available or len(mesh.faces) <= 2000))


def require_single_boolean_operand(part):
    """Reject ambiguous native operands until stable body targeting exists."""
    if part is not None and len(part.Solids()) != 1:
        raise ValueError("Experimental mesh Boolean requires exactly one native solid")


def occt_boolean(mesh,part,operation):
    """Bounded faceted-solid fallback for low-poly watertight meshes."""
    from .hybrid_conversion import faceted_solid
    solid=faceted_solid(mesh)
    result={'union':solid.fuse,'difference':solid.cut,'intersection':solid.intersect}[operation](part).clean()
    if not result.isValid() or not result.Solids():raise ValueError('Faceted Boolean failed')
    return cad_mesh(result)

def evaluate(model):
    from .kernel import rebuild
    from .hybrid_targets import targeted
    if targeted(model):
        from .hybrid_bodies import evaluate_bodies
        results, residual, _ = evaluate_bodies(model)
        if len(results) != 1:
            raise ValueError('Use multi-body preview for multiple active meshes')
        _, mesh, out, digest, _, engine = results[0]
        return mesh,residual,out,digest,engine
    bodies=[f for f in model['features'] if f.get('type')=='mesh_body' and not f.get('suppressed')]
    if len(bodies)!=1:raise ValueError('Hybrid documents currently support one active mesh body')
    if any(f.get('type')=='component' and not f.get('suppressed') for f in model['features']):raise ValueError('Mesh bodies cannot be used in a motion assembly yet')
    f=bodies[0];m,digest=load_body(f)
    part=rebuild(native(model));solid=cad_mesh(part) if part is not None else None
    operation=f.get('mesh_operation','separate')
    if operation not in ('separate','union','difference','intersection'):raise ValueError('Invalid mesh operation')
    combined=None;engine=None
    if operation!='separate':
        require_single_boolean_operand(part)
        if solid is None:raise ValueError('Create a CAD solid before combining')
        if not m.is_volume:raise ValueError('Mesh Boolean requires a watertight, consistently oriented positive-volume mesh')
        if 'manifold' in trimesh.boolean.engines_available:
            fn={'union':trimesh.boolean.union,'difference':trimesh.boolean.difference,'intersection':trimesh.boolean.intersection}[operation]
            combined=fn([m,solid],engine='manifold',check_volume=True);engine='manifold3d'
        else:
            combined=occt_boolean(m,part,operation);engine='occt_faceted'
        if not isinstance(combined,trimesh.Trimesh) or not combined.is_volume:raise ValueError('Mesh Boolean did not produce a valid printable volume')
        if operation=='union' and len(combined.split(only_watertight=False))!=1:raise ValueError('Union did not connect the mesh and CAD body; increase overlap or reposition')
    return m,solid,combined,digest,engine

def preview(model):
    from .hybrid_bodies import active_bodies, preview_bodies
    bodies=active_bodies(model)
    from .hybrid_targets import targeted, options, for_mesh
    if len(bodies)>1 or targeted(model):return preview_bodies(model)
    m,c,joined,digest,engine=evaluate(model)
    from .hybrid_edits import selection_record
    body=bodies[0]
    out=joined if joined is not None else m
    record={**selection_record(body,m,out),
            'source_sha256':digest,
            'bounds':out.bounds.tolist(),
            'source_bounds':m.bounds.tolist(),
            'triangles':len(out.faces),
            'watertight':bool(out.is_watertight),
            'volume':float(out.volume) if out.is_volume else None,
            'mode':body.get('mesh_operation','separate'),
            'engine':engine,
            'native_target':None}
    record['mesh_boolean_available']=boolean_available(model,m,body['id'])
    record['native_targets']=for_mesh(model,m,body['id'],options(model))
    visible=joined if joined is not None else trimesh.util.concatenate([m,c]) if c is not None else m
    known=joined is not None or (c is None and m.is_volume)
    # Separate bodies may overlap: never label summed volumes as a fused solid.
    props={'volume':float(visible.volume) if known else None,'area':float(visible.area),'solids':len(visible.split(only_watertight=False)) if known else None,'bounds':visible.extents.tolist(),'center':visible.bounds.mean(axis=0).tolist()}
    colors=None
    if joined is None and m.visual.kind=='vertex':
        colors=m.visual.face_colors[:,:3].tolist()+([[154,179,188]]*len(c.faces) if c is not None else [])
    from .hybrid_native_selection import native_selection
    native_refs=native_selection(model,visible=c is not None and joined is None)
    from .hybrid_conversion import conversion_receipts
    return {**native_refs,'conversions':conversion_receipts(model),'face_colors':colors,'vertices':visible.vertices.tolist(),'triangles':visible.faces.tolist(),'properties':props,
            'hybrid':{'bodies':[record],'source_sha256':digest,'mesh_bounds':m.bounds.tolist(),'mesh_watertight':bool(m.is_watertight),'mesh_triangles':len(m.faces),'has_cad':c is not None,'cad_bounds':c.bounds.tolist() if c is not None else None,'combined':joined is not None,'mode':'mesh_boolean' if joined is not None else 'separate','mesh_boolean_engine':engine,'mesh_boolean_available':record['mesh_boolean_available']}}

def export(model,path,fmt):
    from .hybrid_bodies import active_bodies, export_bodies
    from .hybrid_targets import targeted
    if len(active_bodies(model))>1 or targeted(model):return export_bodies(model,path,fmt)
    from pathlib import Path
    m,c,joined,_,_=evaluate(model)
    if fmt not in ('STL','OBJ','GLB'):raise ValueError('Hybrid models export STL, OBJ or GLB; native STEP cannot represent this mesh')
    if joined is None and fmt=='GLB':
        body=next(f for f in model['features'] if f.get('type')=='mesh_body' and not f.get('suppressed'))
        _,_,scene=load_body(body,retain_scene=True)
        if c is not None:scene.add_geometry(c,geom_name='ezcad_cad_body',node_name='ezcad_cad_body')
        scene.apply_scale(.001)
        scene.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2,[1,0,0]))
        data=scene.export(file_type='glb')
    else:
        if c is not None and joined is None:raise ValueError('Combine mesh and CAD solid before exporting STL/OBJ, or export separate bodies as GLB')
        out=joined if joined is not None else m
        if fmt=='GLB':
            out=out.copy();out.apply_scale(.001);out.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2,[1,0,0]))
        data=out.export(file_type=fmt.lower())
    Path(path).write_bytes(data.encode() if isinstance(data,str) else data)
