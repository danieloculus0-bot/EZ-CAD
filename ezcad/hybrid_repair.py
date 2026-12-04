"""Conservative single triangular boundary repair; no source replacement."""
import numpy as np
import trimesh


def fill_triangle(mesh, ids):
    if not isinstance(ids, list) or len(ids) != 3 or any(type(i) is not int or not 0 <= i < len(mesh.vertices) for i in ids) or len(set(ids)) != 3:
        raise ValueError("Select exactly three distinct boundary vertices")
    if not mesh.is_winding_consistent:
        raise ValueError("Repair requires consistent winding")
    edges = np.asarray(mesh.edges)
    counts = np.bincount(mesh.edges_unique_inverse, minlength=len(mesh.edges_unique))
    if np.any(counts > 2):
        raise ValueError("Non-manifold edges prevent repair")
    boundary = edges[counts[mesh.edges_unique_inverse] == 1]
    chosen = set(ids)
    loop = [(int(a), int(b)) for a,b in boundary if a in chosen and b in chosen]
    incident = [(a,b) for a,b in boundary if a in chosen or b in chosen]
    if len(loop) != 3 or len(incident) != 3:
        raise ValueError("Selection must be an isolated triangular boundary")
    next_vertex = dict(loop)
    a = min(ids)
    b = next_vertex.get(a)
    c = next_vertex.get(b)
    if len(next_vertex) != 3 or c is None or next_vertex.get(c) != a or len({a,b,c}) != 3:
        raise ValueError("Invalid boundary orientation")
    if len(mesh.faces) >= 250000:
        raise ValueError("Repair exceeds triangle budget")
    out = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=np.vstack((mesh.faces, [a,c,b])), process=False)
    if out.area_faces[-1] <= 1e-12 or not out.is_winding_consistent:
        raise ValueError("Repair creates a degenerate or reversed face")
    # Only accept a complete closed positive volume, not a partially repaired shell.
    if not out.is_volume:
        raise ValueError("Repair does not produce a closed positive volume")
    return out
