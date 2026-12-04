"""Tessellated export of native B-rep parts (STL, 3MF, OBJ, GLB).

Every format is written in millimetres from the same exact-solid
tessellation, one closed mesh per solid body, so a multi-body part keeps its
bodies separate in 3MF, OBJ and GLB. ``quality`` selects the chord
(linear) and angular deviation of the tessellation.
"""
import math

import numpy as np

# (linear deviation mm, angular deviation rad)
QUALITY = {'draft': (0.2, 0.5), 'standard': (0.05, 0.1), 'fine': (0.01, 0.05)}
FORMATS = ('STL', '3MF', 'OBJ', 'GLB')


def tolerances(quality):
    if quality is None:
        quality = 'standard'
    if quality not in QUALITY:
        raise ValueError('Mesh quality must be draft, standard or fine')
    return QUALITY[quality]


def solid_meshes(shape, quality='standard'):
    """One welded, closed trimesh per solid of ``shape``."""
    import trimesh
    linear, angular = tolerances(quality)
    solids = shape.Solids()
    if not solids:
        raise ValueError('No solid to export')
    out = []
    for i, solid in enumerate(solids, 1):
        vertices, triangles = solid.tessellate(linear, angular)
        v = np.array([p.toTuple() for p in vertices], dtype=np.float64)
        f = np.array(triangles, dtype=np.int64).reshape(-1, 3)
        mesh = trimesh.Trimesh(v, f, process=True)
        mesh.merge_vertices()
        mesh.remove_unreferenced_vertices()
        if not mesh.is_watertight:
            raise ValueError(f'Body {i} tessellation is not closed; try another mesh quality')
        if mesh.volume < 0:
            mesh.invert()
        if not math.isfinite(mesh.volume) or mesh.volume <= 0:
            raise ValueError(f'Body {i} tessellation has no positive volume')
        out.append(mesh)
    return out


def export_native_mesh(shape, path, fmt, quality='standard', name='Part'):
    import trimesh
    if fmt not in FORMATS:
        raise ValueError('Unsupported mesh format')
    meshes = solid_meshes(shape, quality)
    names = [name] if len(meshes) == 1 else [f'{name} body {i}' for i in range(1, len(meshes) + 1)]
    if fmt == '3MF':
        from .threemf import write_3mf
        write_3mf([(m.vertices, m.faces) for m in meshes], path, names=names)
    elif fmt == 'STL':
        trimesh.util.concatenate(meshes).export(str(path), file_type='stl')
    else:
        scene = trimesh.Scene()
        for mesh, label in zip(meshes, names):
            scene.add_geometry(mesh, node_name=label, geom_name=label)
        data = scene.export(file_type=fmt.lower())
        with open(path, 'wb') as fh:
            fh.write(data if isinstance(data, bytes) else data.encode())
    return {'objects': len(meshes), 'triangles': int(sum(len(m.faces) for m in meshes)),
            'unit': 'millimeter', 'quality': quality or 'standard',
            'volumes_mm3': [float(m.volume) for m in meshes]}
