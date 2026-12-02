"""Local interchange: native B-rep imports and bounded mesh-to-solid conversion."""
import base64
import hashlib
import io
import json
import math
import struct
import tempfile
from pathlib import Path
import cadquery as cq
import numpy as np
import trimesh

MAX_SOURCE=8_000_000
MAX_EMBEDDED=10_000_000
MAX_FACETS=2000
FORMATS={'step':'step','stp':'step','iges':'iges','igs':'iges','brep':'brep',
         'stl':'stl','obj':'obj','ply':'ply','off':'off','glb':'glb'}
UNITS={'mm':1.,'cm':10.,'in':25.4,'m':1000.}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def decode(value):
    if not isinstance(value,str) or len(value)>((MAX_SOURCE+2)//3)*4:
        raise ValueError('Source exceeds 8 MB')
    data=base64.b64decode(value,validate=True)
    if not 0<len(data)<=MAX_SOURCE:raise ValueError('Invalid source size')
    return data

def validate(shape):
    if not shape.isValid() or not shape.Solids() or shape.Volume()<=1e-9:
        raise ValueError('Import requires valid closed positive-volume solids')
    if len(shape.Faces())>20_000:
        raise ValueError('Imported B-rep exceeds 20,000 faces')
    # Reject mixed solids and free faces/wires instead of silently dropping them.
    solids=shape.Solids()
    if sum(len(s.Faces()) for s in solids)!=len(shape.Faces()):
        raise ValueError('Free or overlapping surface topology in imported shape')
    return shape

def stats(shape):
    b=shape.BoundingBox()
    return {'solid_count':len(shape.Solids()),'faces':len(shape.Faces()),
            'volume_mm3':float(shape.Volume()),'bounds_mm':[b.xlen,b.ylen,b.zlen],
            'center_mm':list(b.center.toTuple())}

def read_brep(raw,fmt):
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Reader
    from OCP.Interface import Interface_Static
    with tempfile.TemporaryDirectory(prefix='ezcad-import-') as d:
        p=Path(d)/('source.'+fmt);p.write_bytes(raw)
        if fmt=='step':
            if not raw.lstrip().startswith(b'ISO-10303-21;'):raise ValueError('Invalid STEP header')
            shapes=cq.importers.importStep(str(p),unit='MM').vals()
            shape=shapes[0] if len(shapes)==1 else cq.Compound.makeCompound(shapes)
        elif fmt=='iges':
            reader=IGESControl_Reader()
            Interface_Static.SetCVal_s('xstep.cascade.unit','MM')
            if reader.ReadFile(str(p))!=IFSelect_RetDone or not reader.TransferRoots():
                raise ValueError('IGES transfer failed')
            shape=cq.Shape.cast(reader.OneShape())
            # IGES commonly represents one solid as a sewn set of surfaces.
            if not shape.Solids():
                from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
                sewing=BRepBuilderAPI_Sewing(1e-6)
                for face in shape.Faces():sewing.Add(face.wrapped)
                sewing.Perform()
                sewn=cq.Shape.cast(sewing.SewedShape())
                shells=sewn.Shells()
                if len(shells)!=1 or not shells[0].Closed() or not shells[0].isValid():
                    raise ValueError('IGES surfaces did not form one closed shell')
                shape=cq.Solid.makeSolid(shells[0])
        elif fmt=='brep':
            shape=cq.Shape.importBrep(str(p))
        else:raise ValueError('Unsupported B-rep format')
    return validate(shape)

def read_mesh(raw,fmt,unit):
    if unit not in UNITS:raise ValueError('Select mesh input units')
    if fmt=='glb':
        if len(raw)<20 or raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):
            raise ValueError('Invalid GLB header')
        n,k=struct.unpack_from('<I4s',raw,12)
        if k!=b'JSON' or n>len(raw)-20:raise ValueError('Invalid GLB JSON')
        spec=json.loads(raw[20:20+n])
        if any('uri' in x for x in spec.get('buffers',[])+spec.get('images',[])):
            raise ValueError('GLB must contain all its assets')
    if fmt=='obj' and any(line.strip().lower().startswith(b'mtllib ') for line in raw.splitlines()):
        raise ValueError('OBJ external material files unsupported; use embedded GLB')
    scene=trimesh.load_scene(io.BytesIO(raw),file_type=fmt,allow_remote=False,process=False)
    parts=scene.dump()
    if not len(parts) or any(not isinstance(p,trimesh.Trimesh) for p in parts):
        raise ValueError('Expected triangle geometry')
    if sum(len(p.faces) for p in parts)>250_000:raise ValueError('Mesh exceeds 250,000 triangles')
    mesh=trimesh.util.concatenate(parts)
    mesh.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
    if not len(mesh.faces) or not np.isfinite(mesh.vertices).all():raise ValueError('Invalid mesh')
    mesh.apply_scale(UNITS[unit])
    if fmt=='glb':mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2,[1,0,0]))
    return mesh

def mesh_to_solid(mesh):
    if len(mesh.faces)>MAX_FACETS:
        raise ValueError('Faceted STEP conversion is limited to 2,000 triangles; retain detailed organic geometry as a native mesh body')
    if (not mesh.is_volume or not mesh.nondegenerate_faces().all() or
        len(mesh.split(only_watertight=False,repair=False))!=1):
        raise ValueError('Faceted STEP requires one closed, consistently oriented shell')
    faces=[cq.Face.makeFromWires(cq.Wire.makePolygon([cq.Vector(*v) for v in tri],close=True))
           for tri in mesh.triangles]
    shell=cq.Shell.makeShell(faces)
    if not shell.Closed() or not shell.isValid():raise ValueError('Mesh sewing did not form a valid closed shell')
    solid=validate(cq.Solid.makeSolid(shell))
    # Merge true coplanar neighboring facets, without fitting invented curves.
    clean=solid.clean()
    b=clean.BoundingBox()
    if (not clean.isValid() or len(clean.Solids())!=1 or
        not math.isclose(clean.Volume(),mesh.volume,rel_tol=1e-6,abs_tol=1e-7) or
        not np.allclose([b.xlen,b.ylen,b.zlen],mesh.extents,rtol=1e-6,atol=1e-6) or
        not np.allclose(b.center.toTuple(),mesh.bounds.mean(axis=0),rtol=1e-6,atol=1e-6)):
        raise ValueError('Faceted solid failed dimensional or volume verification')
    return clean

def step_bytes(shape):
    with tempfile.TemporaryDirectory(prefix='ezcad-step-') as d:
        p=Path(d)/'part.step';cq.exporters.export(shape,str(p),exportType='STEP')
        raw=p.read_bytes()
    if len(raw)>MAX_SOURCE:raise ValueError('Converted STEP exceeds native embedded size limit')
    check=read_brep(raw,'step')
    a,b=stats(shape),stats(check)
    if (a['solid_count']!=b['solid_count'] or
        not math.isclose(a['volume_mm3'],b['volume_mm3'],rel_tol=1e-6,abs_tol=1e-7) or
        not np.allclose(a['bounds_mm']+a['center_mm'],b['bounds_mm']+b['center_mm'],rtol=1e-6,atol=1e-6)):
        raise ValueError('STEP round trip failed geometry verification')
    return raw

def imported_shape(feature):
    raw=decode(feature['source'])
    if feature.get('source_sha256')!=sha(raw):raise ValueError('Imported STEP checksum mismatch')
    original=feature.get('original_source')
    if original is not None and sha(decode(original))!=feature.get('original_sha256'):
        raise ValueError('Original import checksum mismatch')
    return read_brep(raw,'step')

def solid_feature(shape,original,fmt,faceted):
    step=step_bytes(shape)
    if len(step)+len(original)>MAX_EMBEDDED:raise ValueError('Combined embedded source and STEP exceed 10 MB')
    feature={'type':'imported_solid','source':base64.b64encode(step).decode(),
             'source_sha256':sha(step),'original_format':fmt,'original_sha256':sha(original),
             'original_source':base64.b64encode(original).decode(),'faceted':faceted}
    return {'feature':feature,'receipt':{**stats(shape),'source_sha256':sha(original),
            'step_sha256':sha(step),'source_format':fmt,'faceted_brep':faceted,
            'original_feature_history_recovered':False,'step_roundtrip_verified':True}}

def execute(req):
    op=req.get('operation','import')
    if op=='convert_mesh_body':
        from .hybrid import load_body
        f=req['body'];original=decode(f['source']);mesh,_=load_body(f)
        return solid_feature(mesh_to_solid(mesh),original,f['format'],True)
    if op!='import':raise ValueError('Unsupported interchange operation')
    raw=decode(req['source']);fmt=FORMATS.get(str(req['format']).lower())
    if fmt is None:raise ValueError('Unsupported import format')
    if fmt in ('step','iges','brep'):
        return solid_feature(read_brep(raw,fmt),raw,fmt,False)
    unit=req.get('unit')
    mesh=read_mesh(raw,fmt,unit)
    if req.get('mode')=='solid':return solid_feature(mesh_to_solid(mesh),raw,fmt,True)
    if req.get('mode')!='mesh':raise ValueError('Choose mesh body or faceted solid')
    # Preserve original GLB materials and geometry when possible. Existing mesh
    # placement centers XY and grounds Z; user-selected physical size is exact.
    if fmt in ('glb','stl'):
        data=raw;target=fmt
    else:
        normalized=mesh.copy()
        normalized.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2,[1,0,0]))
        data=normalized.export(file_type='glb');target='glb'
    if len(data)>MAX_SOURCE:raise ValueError('Normalized mesh exceeds 8 MB')
    feature={'type':'mesh_body','format':target,'source':base64.b64encode(data).decode(),
             'source_sha256':sha(data),'size_mm':float(max(mesh.extents)),'mesh_operation':'separate',
             'original_format':fmt,'original_sha256':sha(raw)}
    if data!=raw:
        if len(data)+len(raw)>MAX_EMBEDDED:raise ValueError('Combined mesh and source exceed 10 MB')
        feature['original_source']=base64.b64encode(raw).decode()
    return {'feature':feature,'receipt':{'source_sha256':sha(raw),'mesh_sha256':sha(data),
            'triangles':len(mesh.faces),'bounds_mm':mesh.extents.tolist(),'watertight':bool(mesh.is_watertight),
            'positive_volume':bool(mesh.is_volume),'placement':'center_xy_ground_z','source_format':fmt}}
