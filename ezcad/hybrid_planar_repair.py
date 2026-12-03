"""Conservative planar boundary capping with deterministic triangulation."""
import numpy as np
import trimesh
from shapely.geometry import Polygon


def fill_planar_loop(mesh, ids):
    if (not isinstance(ids, list) or not 3 <= len(ids) <= 128
            or any(type(i) is not int or not 0 <= i < len(mesh.vertices) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('Select 3–128 distinct boundary vertices')
    if not mesh.is_winding_consistent:
        raise ValueError('Repair requires consistent winding')
    counts = np.bincount(mesh.edges_unique_inverse, minlength=len(mesh.edges_unique))
    if np.any(counts > 2):
        raise ValueError('Non-manifold edges prevent repair')
    boundary = np.asarray(mesh.edges)[counts[mesh.edges_unique_inverse] == 1]
    chosen = set(ids)
    incident = [(int(a), int(b)) for a,b in boundary if a in chosen or b in chosen]
    if len(incident) != len(ids) or any(a not in chosen or b not in chosen for a,b in incident):
        raise ValueError('Select the entire isolated boundary loop')
    # Reverse the existing boundary winding to orient the cap outward.
    successors = {b:a for a,b in incident}
    if len(successors) != len(ids) or len(set(successors.values())) != len(ids):
        raise ValueError('Invalid boundary orientation')
    order = [min(ids)]
    while len(order) < len(ids):
        nxt = successors.get(order[-1])
        if nxt is None or nxt in order:
            raise ValueError('Select one connected boundary loop')
        order.append(nxt)
    if successors.get(order[-1]) != order[0]:
        raise ValueError('Boundary is not closed')
    xyz = np.asarray(mesh.vertices)
    points = xyz[order] - xyz[order[0]]
    normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
    length = np.linalg.norm(normal)
    tol = max(1e-8, float(max(mesh.extents)) * 1e-9)
    if not np.isfinite(length) or length <= tol**2:
        raise ValueError('Degenerate hole boundary')
    normal /= length
    heights = (xyz - xyz[order[0]]) @ normal
    if np.max(np.abs(heights[order])) > tol or np.max(heights) > tol:
        raise ValueError('Repair requires an outward planar supporting boundary')
    axes = [i for i in range(3) if i != int(np.argmax(np.abs(normal)))]
    xy = points[:,axes]
    polygon = Polygon(xy)
    if not polygon.is_valid or polygon.area <= tol**2:
        raise ValueError('Boundary polygon is degenerate or self-intersecting')
    # Do not cap over any existing coplanar material.
    planar = np.all(np.abs(heights[mesh.faces]) <= tol, axis=1)
    for face in np.asarray(mesh.faces)[planar]:
        triangle = Polygon((xyz[face] - xyz[order[0]])[:,axes])
        if polygon.intersection(triangle).area > tol**2:
            raise ValueError('Cap overlaps existing surface')
    sign = 1 if polygon.exterior.is_ccw else -1
    def cross(a,b,c):
        u,v = xy[b]-xy[a], xy[c]-xy[a]
        return sign * (u[0]*v[1]-u[1]*v[0])
    active = list(range(len(order)))
    triangles = []
    while len(active) > 3:
        for j,b in enumerate(active):
            a,c = active[j-1],active[(j+1)%len(active)]
            if cross(a,b,c) <= tol**2:
                continue
            if any(min(cross(a,b,k),cross(b,c,k),cross(c,a,k)) >= -tol**2
                   for k in active if k not in (a,b,c)):
                continue
            triangles.append([order[a],order[b],order[c]])
            active.pop(j)
            break
        else:
            raise ValueError('Boundary cannot be triangulated without degeneracy')
    if cross(*active) <= tol**2:
        raise ValueError('Degenerate final cap triangle')
    triangles.append([order[i] for i in active])
    if len(mesh.faces) + len(triangles) > 250000:
        raise ValueError('Repair exceeds triangle budget')
    out = trimesh.Trimesh(vertices=xyz.copy(), faces=np.vstack((mesh.faces, triangles)), process=False)
    if not out.is_volume or np.any(out.area_faces <= 1e-12):
        raise ValueError('Repair does not produce a closed positive volume')
    return out
