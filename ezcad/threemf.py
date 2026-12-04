"""Geometry-only 3MF (3D Manufacturing Format) package writer.

Standalone helper for mesh and hybrid export. A 3MF file is an OPC zip with:

* ``[Content_Types].xml`` declaring the ``rels`` and ``model`` content types,
* ``_rels/.rels`` with the 3D-model start-part relationship,
* ``3D/3dmodel.model``: core-spec XML (namespace
  ``http://schemas.microsoft.com/3dmanufacturing/core/2015/02``) with
  ``unit="millimeter"``, one ``<object type="model">`` per mesh and one build
  item per object.

Coordinates are written with Python's shortest round-trip float repr, so a
reader recovers the exact float64 vertex values. Output bytes are
deterministic (fixed zip timestamps and member order). No colors, materials,
textures, slicer settings or OrcaSlicer/AMS extensions are written; this is the
ordinary geometry-only 3MF from the roadmap's deferred 3MF item.

:func:`read_3mf` is a small stdlib reader used to verify EZ-CAD's own output.
It is bounded but is not offered as a general untrusted 3MF import path.
"""
import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

import numpy as np

CORE_NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
MODEL_REL = 'http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel'
MODEL_PATH = '3D/3dmodel.model'
MAX_OBJECTS = 64
MAX_TRIANGLES = 2_000_000
MAX_PART_BYTES = 512_000_000
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    '</Types>')
RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/' + MODEL_PATH + '" Id="rel0" Type="' + MODEL_REL + '"/>'
    '</Relationships>')


def _arrays(mesh):
    if isinstance(mesh, tuple) and len(mesh) == 2:
        vertices, faces = mesh
    else:
        vertices, faces = mesh.vertices, mesh.faces
    v = np.asarray(vertices, dtype=np.float64)
    f = np.asarray(faces)
    if v.ndim != 2 or v.shape[1] != 3 or f.ndim != 2 or f.shape[1] != 3:
        raise ValueError('3MF meshes need (n,3) vertices and (m,3) triangles')
    if not len(v) or not len(f):
        raise ValueError('3MF meshes must not be empty')
    if not np.issubdtype(f.dtype, np.integer):
        raise ValueError('3MF triangle indices must be integers')
    if not np.isfinite(v).all() or np.abs(v).max() > 1e9:
        raise ValueError('3MF vertices must be finite')
    if f.min() < 0 or f.max() >= len(v):
        raise ValueError('3MF triangle index out of range')
    if np.any((f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 0] == f[:, 2])):
        # Core spec: the three vertex indices of a triangle must differ.
        raise ValueError('3MF triangles must reference three distinct vertices')
    return v, f.astype(np.int64)


def _num(x):
    text = repr(float(x))
    return '0' if text == '-0.0' else text


def model_xml(meshes, names=None, title=None):
    """Return the 3D model part as UTF-8 bytes."""
    arrays = [_arrays(m) for m in meshes]
    if not 1 <= len(arrays) <= MAX_OBJECTS:
        raise ValueError('3MF export needs 1-%d objects' % MAX_OBJECTS)
    if sum(len(f) for _, f in arrays) > MAX_TRIANGLES:
        raise ValueError('3MF export exceeds the triangle budget')
    if names is not None and len(names) != len(arrays):
        raise ValueError('One name per 3MF object')
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n',
           '<model unit="millimeter" xml:lang="en-US" xmlns="', CORE_NS, '">',
           '<metadata name="Application">EZ-CAD</metadata>']
    if title:
        out.append('<metadata name="Title">' + _escape(str(title)) + '</metadata>')
    out.append('<resources>')
    for i, (v, f) in enumerate(arrays, 1):
        name = names[i - 1] if names else 'Body %d' % i
        out.append('<object id="%d" type="model" name=%s><mesh><vertices>' % (i, quoteattr(str(name))))
        out.extend('<vertex x="%s" y="%s" z="%s"/>' % (_num(a), _num(b), _num(c)) for a, b, c in v.tolist())
        out.append('</vertices><triangles>')
        out.extend('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(t) for t in f.tolist())
        out.append('</triangles></mesh></object>')
    out.append('</resources><build>')
    out.extend('<item objectid="%d"/>' % i for i in range(1, len(arrays) + 1))
    out.append('</build></model>')
    return ''.join(out).encode('utf-8')


def _escape(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def write_3mf(meshes, path=None, names=None, title=None):
    """Write a mesh or a list of meshes / (vertices, faces) pairs; return bytes.

    Coordinates are taken as millimetres.
    """
    if hasattr(meshes, 'faces'):
        meshes = [meshes]
    if not isinstance(meshes, (list, tuple)):
        raise ValueError('Provide a mesh or a list of meshes / (vertices, faces) pairs')
    parts = [('[Content_Types].xml', CONTENT_TYPES.encode('utf-8')),
             ('_rels/.rels', RELS.encode('utf-8')),
             (MODEL_PATH, model_xml(meshes, names, title))]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in parts:
            info = zipfile.ZipInfo(name, date_time=_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    data = buf.getvalue()
    if path is not None:
        Path(path).write_bytes(data)
    return data


def read_3mf(data):
    """Read EZ-CAD-style 3MF bytes into a list of (vertices, faces) arrays.

    Applies build-item order, requires millimetre units, and rejects
    component objects and transforms (EZ-CAD never writes them).
    """
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.file_size > MAX_PART_BYTES:
                raise ValueError('3MF part too large')
        rels = ElementTree.fromstring(z.read('_rels/.rels'))
        targets = [r.get('Target') for r in rels
                   if r.get('Type') == MODEL_REL]
        if len(targets) != 1:
            raise ValueError('3MF package needs exactly one 3D model relationship')
        root = ElementTree.fromstring(z.read(targets[0].lstrip('/')))
    ns = {'m': CORE_NS}
    if root.tag != '{%s}model' % CORE_NS:
        raise ValueError('Not a 3MF core model')
    if root.get('unit', 'millimeter') != 'millimeter':
        raise ValueError('Only millimetre 3MF is supported')
    objects = {}
    for obj in root.findall('m:resources/m:object', ns):
        mesh = obj.find('m:mesh', ns)
        if mesh is None:
            raise ValueError('3MF component objects are not supported')
        v = np.array([[float(x.get('x')), float(x.get('y')), float(x.get('z'))]
                      for x in mesh.findall('m:vertices/m:vertex', ns)], dtype=np.float64).reshape(-1, 3)
        f = np.array([[int(t.get('v1')), int(t.get('v2')), int(t.get('v3'))]
                      for t in mesh.findall('m:triangles/m:triangle', ns)], dtype=np.int64).reshape(-1, 3)
        if not len(v) or not len(f) or not np.isfinite(v).all() or f.min() < 0 or f.max() >= len(v):
            raise ValueError('Invalid 3MF mesh object')
        objects[obj.get('id')] = (v, f)
    result = []
    for item in root.findall('m:build/m:item', ns):
        if item.get('transform') is not None:
            raise ValueError('3MF build transforms are not supported')
        if item.get('objectid') not in objects:
            raise ValueError('3MF build item references a missing object')
        result.append(objects[item.get('objectid')])
    if not result:
        raise ValueError('3MF package has no build items')
    return result


# ---------------------------------------------------------------------------
# EZ-CAD document export (proposed dispatch target for kernel.export_model)
# ---------------------------------------------------------------------------

def model_meshes(model, body_id=None):
    """Evaluate an EZ-CAD document into named millimetre meshes for 3MF.

    Mirrors the GLB export rules: separate mesh bodies and the native CAD body
    become separate objects; a combined (Boolean) result is one object. Source
    bytes and the document are not modified.
    """
    import trimesh
    from .parameters import resolve
    from .hybrid import active, evaluate, cad_mesh
    from .hybrid_bodies import active_bodies, evaluate_bodies
    from .hybrid_targets import targeted
    from .kernel import rebuild
    model, _ = resolve(model)
    if body_id is not None:
        results, _, _ = evaluate_bodies(model)
        found = [(f, out) for f, _, out, _, _, _ in results if f['id'] == body_id]
        if len(found) != 1:
            raise ValueError('Selected mesh body is missing or suppressed')
        f, out = found[0]
        return [out], [f.get('name') or body_id]
    if not active(model):
        shape = rebuild(model)
        if shape is None:
            raise ValueError('No solid to export')
        return [cad_mesh(shape)], ['Native CAD body']
    if len(active_bodies(model)) > 1 or targeted(model):
        results, cad, consumed = evaluate_bodies(model)
        meshes = [out for _, _, out, _, _, _ in results]
        names = [f.get('name') or f['id'] for f, _, _, _, _, _ in results]
        if cad is not None and (not consumed or targeted(model)):
            meshes.append(cad)
            names.append('Native CAD body')
        return meshes, names
    m, c, joined, _, _ = evaluate(model)
    body = next(f for f in model['features'] if f.get('type') == 'mesh_body' and not f.get('suppressed'))
    if joined is not None:
        return [joined], [(body.get('name') or body['id']) + ' (combined)']
    meshes, names = [m], [body.get('name') or body['id']]
    if c is not None:
        meshes.append(c)
        names.append('Native CAD body')
    for mesh in meshes:
        if not isinstance(mesh, trimesh.Trimesh):
            raise ValueError('Expected triangle mesh geometry')
    return meshes, names


def export_model_3mf(model, path, body_id=None):
    """Export an EZ-CAD document to a geometry-only millimetre 3MF file."""
    meshes, names = model_meshes(model, body_id)
    clean = []
    for mesh in meshes:
        # Drop index-degenerate triangles (spec-invalid) without moving vertices.
        f = np.asarray(mesh.faces)
        keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
        clean.append((np.asarray(mesh.vertices, dtype=np.float64), f[keep]))
    data = write_3mf(clean, path, names=names)
    return {'objects': len(clean), 'triangles': int(sum(len(f) for _, f in clean)),
            'unit': 'millimeter', 'bytes': len(data),
            'closed_volumes': [bool(getattr(m, 'is_volume', False)) for m in meshes]}
