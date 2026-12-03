"""Bounded outward planar-region extrusion for closed STL bodies."""
import numpy as np
import trimesh


def extrude_region(mesh, ids, distance):
    if not mesh.is_volume:
        raise ValueError('Extrusion requires a closed positive-volume mesh')
    if not isinstance(ids, list) or not ids or len(ids) > len(mesh.faces) or any(type(i) is not int or not 0 <= i < len(mesh.faces) for i in ids):
        raise ValueError('Select valid mesh faces')
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate selected faces')
    distance = float(distance)
    if not np.isfinite(distance) or not 0 < distance <= 1e6:
        raise ValueError('Extrusion distance must be positive and finite')
    faces = np.asarray(mesh.faces)
    vertices = np.asarray(mesh.vertices)
    selected = faces[ids]
    normal = mesh.face_normals[ids[0]]
    tol = max(1e-8, float(max(mesh.extents)) * 1e-9)
    origin = vertices[selected[0, 0]]
    heights = (vertices - origin) @ normal
    if np.any(np.abs(heights[np.unique(selected)]) > tol) or np.any(mesh.face_normals[ids] @ normal < 1 - 1e-9):
        raise ValueError('Select one consistently oriented planar region')
    if np.max(heights) > tol:
        raise ValueError('Extrusion requires an outward supporting plane')
    # Boundary edges must form exactly one simple directed cycle.
    edges = {}
    for a, b, c in selected.tolist():
        for u, v in ((a,b),(b,c),(c,a)):
            key = tuple(sorted((u,v)))
            edges.setdefault(key, []).append((u,v))
    if any(len(e) > 2 or (len(e) == 2 and e[0] != e[1][::-1]) for e in edges.values()):
        raise ValueError('Selected region is non-manifold')
    boundary = [e[0] for e in edges.values() if len(e) == 1]
    successors = dict(boundary)
    if not boundary or len(successors) != len(boundary) or len(set(successors.values())) != len(boundary):
        raise ValueError('Select one simple boundary loop')
    start = boundary[0][0]
    current = start
    visited = set()
    while current in successors and current not in visited:
        visited.add(current)
        current = successors[current]
    if current != start or len(visited) != len(boundary):
        raise ValueError('Select one connected region without holes')
    old_ids = np.unique(selected)
    new_ids = {int(i): len(vertices) + j for j, i in enumerate(old_ids)}
    raised = vertices[old_ids] + distance * normal
    if not np.isfinite(raised).all() or np.any(np.abs(raised) > 1e6):
        raise ValueError('Extrusion exceeds model bounds')
    top = [[new_ids[i] for i in f] for f in selected.tolist()]
    walls = []
    for a,b in boundary:
        walls.extend([[a,b,new_ids[b]],[a,new_ids[b],new_ids[a]]])
    keep = np.ones(len(faces), dtype=bool)
    keep[ids] = False
    if len(faces) + len(walls) > 250000:
        raise ValueError('Extrusion exceeds mesh triangle budget')
    out = trimesh.Trimesh(vertices=np.vstack((vertices, raised)),
                          faces=np.vstack((faces[keep], top, walls)), process=False)
    out.remove_unreferenced_vertices()
    expected = float(mesh.volume + mesh.area_faces[ids].sum() * distance)
    if not out.is_volume or np.any(out.area_faces <= 1e-12) or not np.isclose(out.volume, expected, rtol=1e-8, atol=1e-8):
        raise ValueError('Extrusion failed closed-volume validation')
    return out
