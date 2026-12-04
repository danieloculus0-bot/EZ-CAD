"""Exact native solid interchange; no mesh conversion or feature-history inference."""
import base64
import hashlib
import math
import tempfile
from pathlib import Path
import cadquery as cq
import numpy as np

MAX_SOURCE=8_000_000
MAX_EMBEDDED=10_000_000
FORMATS={'step':'step','stp':'step','iges':'iges','igs':'iges','brep':'brep'}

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
    if any(not s.isValid() or s.Volume()<=1e-9 for s in shape.Solids()):
        raise ValueError('Every imported solid must be valid and positive-volume')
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
    if original is None or sha(decode(original))!=feature.get('original_sha256'):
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
    if req.get('operation','import') != 'import':
        raise ValueError('Unsupported native import operation')
    fmt=FORMATS.get(str(req.get('format','')).lower())
    if fmt is None:
        raise ValueError('Choose STEP, IGES or BREP')
    raw=decode(req.get('source'))
    if req.get('mode','auto') not in ('auto','solid'):
        raise ValueError('Unsupported import mode')
    if fmt=='step' and req.get('mode','auto')=='auto':
        from .step_assembly import read_assembly
        assembly=read_assembly(raw)
        if assembly is not None:return assembly
    return solid_feature(read_brep(raw,fmt),raw,fmt,False)
