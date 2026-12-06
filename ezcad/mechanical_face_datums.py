"""Native component-local assembly datums with conservative face identity."""
import hashlib
import json
import numpy as np


def geometry(document, rebuild, resolve):
    if not isinstance(document,dict) or document.get('sheet_flat_view'):
        raise ValueError('Select native solid part document')
    if any(f.get('type')=='component' for f in document.get('features',[])):
        raise ValueError('Nested assembly face datums are unsupported')
    doc,_=resolve(document)
    shape=rebuild(doc)
    if shape is None or not shape.isValid() or len(shape.Solids())!=1:
        raise ValueError('Face datums require one valid native solid')
    from .topology import prism_context
    context=prism_context(doc.get('features',[]),shape)
    digest=hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return shape,context,digest


def native_frame(face):
    kind=face.geomType()
    if kind=='PLANE':
        point=np.array(face.Center().toTuple(),dtype=float)
        direction=np.array(face.normalAt().toTuple(),dtype=float)
    elif kind=='CYLINDER':
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        axis=BRepAdaptor_Surface(face.wrapped).Cylinder().Axis()
        point=np.array(axis.Location().Coord(),dtype=float)
        direction=np.array(axis.Direction().Coord(),dtype=float)
        # A cylinder defines a line, not a single surface point.
        direction/=np.linalg.norm(direction)
        point-=np.dot(point,direction)*direction
    else:raise ValueError('Assembly face datum must be planar or cylindrical')
    mag=np.linalg.norm(direction)
    if not np.isfinite(point).all() or not np.isfinite(direction).all() or mag<1e-9:
        raise ValueError('Invalid native face frame')
    return point,direction/mag


def catalog(document,rebuild,resolve):
    shape,context,digest=geometry(document,rebuild,resolve)
    from .topology import persistent_reference
    out=[]
    for face in shape.Faces():
        if face.geomType() not in ('PLANE','CYLINDER'):continue
        ref=persistent_reference(face,context)
        p,d=native_frame(face)
        selection={'face_ref':ref}
        if 'topology' not in ref:selection['document_sha256']=digest
        out.append({'kind':face.geomType(),'datum':selection,'point_mm':p.tolist(),
                    'direction':d.tolist(),'persistent': 'topology' in ref})
    return {'kind':'mechanical_face_datums','faces':out,'document_sha256':digest}


def circular_frame(edge):
    """Exact center and axis of a full native circular rim, not a sampled fit."""
    import math
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    if edge.geomType() != 'CIRCLE':
        raise ValueError('Insert requires a circular edge')
    circle = BRepAdaptor_Curve(edge.wrapped).Circle()
    if not math.isclose(edge.Length(), 2*math.pi*circle.Radius(), rel_tol=1e-7, abs_tol=1e-7):
        raise ValueError('Insert requires a complete circular rim')
    point = np.array(circle.Location().Coord(), dtype=float)
    normal = np.array(circle.Axis().Direction().Coord(), dtype=float)
    return point, normal / np.linalg.norm(normal)


def select(g,selection,kind):
    shape,context,digest=g
    if kind == 'insert':
        if not isinstance(selection,dict) or set(selection) not in ({'edge_ref'},{'edge_ref','document_sha256'}):
            raise ValueError('Insert requires a native circular edge selection')
        ref = selection['edge_ref']
        if not isinstance(ref,dict) or ref.get('kind') != 'CIRCLE':
            raise ValueError('Insert requires a circular edge')
        if ('topology' not in ref or 'document_sha256' in selection) and selection.get('document_sha256') != digest:
            raise ValueError('Circular edge document changed; reselect')
        from .topology import resolve_persistent
        try:
            edge = resolve_persistent(shape.Edges(),ref,context)
        except (KeyError,TypeError,ValueError,OverflowError) as exc:
            raise ValueError('Native circular rim changed or is ambiguous; reselect') from exc
        return circular_frame(edge)
    if not isinstance(selection,dict) or set(selection) not in ({'face_ref'},{'face_ref','document_sha256'}):
        raise ValueError('Invalid native face selection')
    ref=selection['face_ref']
    if not isinstance(ref,dict) or ref.get('kind') not in ('PLANE','CYLINDER'):
        raise ValueError('Select planar or cylindrical face reference')
    if kind in ('mate','flush') and ref['kind']!='PLANE':raise ValueError('Planar mate requires planar face')
    if kind=='coaxial' and ref['kind']!='CYLINDER':raise ValueError('Coaxial mate requires cylindrical face')
    if kind=='point':raise ValueError('Face center is not a native point datum')
    if 'topology' not in ref and selection.get('document_sha256')!=digest:
        raise ValueError('Exact face document changed; reselect')
    if 'document_sha256' in selection and selection['document_sha256']!=digest:
        raise ValueError('Face document changed; reselect')
    from .topology import resolve_persistent
    try:face=resolve_persistent(shape.Faces(),ref,context)
    except (KeyError,TypeError,ValueError,OverflowError) as exc:
        raise ValueError('Native face reference changed or is ambiguous; reselect') from exc
    if face.geomType()!=ref['kind']:raise ValueError('Native face type changed; reselect')
    return native_frame(face)
