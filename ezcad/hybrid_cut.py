"""Conservative axis-aligned plane cuts with shared intersections and closed caps."""
import numpy as np
import trimesh
from .hybrid_planar_repair import fill_planar_loop


def cut_parts(mesh, axis, offset):
    if type(axis) is not int or axis not in (0, 1, 2):
        raise ValueError('Choose X, Y or Z plane normal')
    offset = float(offset)
    if not np.isfinite(offset) or abs(offset) > 1e6:
        raise ValueError('Invalid plane offset')
    if not mesh.is_volume or len(mesh.faces) > 20000:
        raise ValueError('Plane cut requires a closed positive-volume mesh with at most 20000 triangles')
    if len(trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)), engine='scipy')) != 1:
        raise ValueError('Separate disconnected shells before cutting')
    xyz = np.asarray(mesh.vertices)
    heights = xyz[:, axis] - offset
    tol = max(1e-8, float(max(mesh.extents))*1e-9)
    if heights.min() >= -tol or heights.max() <= tol:
        raise ValueError('Plane must cross the interior of the mesh')
    if np.any(np.abs(heights) <= tol):
        raise ValueError('Plane passes through existing vertices; adjust the offset')
    vertices = xyz.tolist()
    crossings = {}
    def intersection(a,b):
        a,b = sorted((a,b))
        key = (a,b)
        if key not in crossings:
            p = xyz[a] + (xyz[b]-xyz[a]) * (heights[a]/(heights[a]-heights[b]))
            p[axis] = offset
            crossings[key] = len(vertices)
            vertices.append(p.tolist())
        return crossings[key]
    halves = [[], []]
    for face in mesh.faces.tolist():
        for side, sign in enumerate((-1, 1)):
            polygon = []
            for a,b in zip(face, face[1:]+face[:1]):
                if sign*heights[a] > 0:
                    polygon.append(a)
                if (heights[a] > 0) != (heights[b] > 0):
                    polygon.append(intersection(a,b))
            for i in range(1,len(polygon)-1):
                halves[side].append([polygon[0],polygon[i],polygon[i+1]])
    parts = []
    for faces in halves:
        if not faces:
            raise ValueError('Cut has an empty side')
        opened = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
        opened.remove_unreferenced_vertices()
        ids = np.flatnonzero(np.abs(opened.vertices[:,axis]-offset) <= tol).tolist()
        part = fill_planar_loop(opened, ids)
        if len(trimesh.graph.connected_components(part.face_adjacency, nodes=np.arange(len(part.faces)), engine='scipy')) != 1:
            raise ValueError('Cut must produce one connected solid on each side')
        parts.append(part)
    if (not np.isclose(sum(p.volume for p in parts), mesh.volume, rtol=1e-8, atol=1e-8)
            or not np.allclose(np.vstack([np.min([p.bounds[0] for p in parts],axis=0),np.max([p.bounds[1] for p in parts],axis=0)]), mesh.bounds, rtol=0, atol=tol)):
        raise ValueError('Cut failed volume or bounds conservation')
    return tuple(parts)


def cut_side(mesh, axis, offset, side):
    if side not in ('negative', 'positive'):
        raise ValueError('Invalid cut side')
    return cut_parts(mesh, axis, offset)[int(side == 'positive')]
