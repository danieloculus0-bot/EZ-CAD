"""Conservative planar-only reduction; sharp edges and curved faces are untouched."""
import numpy as np
import trimesh
from .hybrid_planar_repair import fill_planar_loop

MAX_INPUT_FACES = 5000
MAX_REMOVALS = 32


def reduce_planar(mesh, max_removals):
    if type(max_removals) is not int or not 1 <= max_removals <= MAX_REMOVALS:
        raise ValueError('Choose 1–32 planar vertex removals')
    if not mesh.is_volume or len(mesh.faces) > MAX_INPUT_FACES:
        raise ValueError('Reduction requires a closed positive-volume mesh of at most 5000 triangles')
    out = mesh.copy()
    removed = attempts = 0
    # Keep vertex indices stable until all removals are complete.
    for vertex in range(len(out.vertices)):
        if removed >= max_removals or attempts >= 128:
            break
        incident = out.vertex_faces[vertex]
        incident = incident[incident >= 0]
        if not 3 <= len(incident) <= 128:
            continue
        normals = out.face_normals[incident]
        if np.any(normals @ normals[0] < 1 - 1e-12):
            continue
        ring = np.unique(out.faces[incident])
        ring = ring[ring != vertex]
        if len(ring) != len(incident):
            continue
        xyz = np.asarray(out.vertices)
        tol = max(1e-8, float(max(out.extents)) * 1e-9)
        if np.max(np.abs((xyz[ring] - xyz[vertex]) @ normals[0])) > tol:
            continue
        attempts += 1
        keep = np.ones(len(out.faces), dtype=bool)
        keep[incident] = False
        opened = trimesh.Trimesh(vertices=xyz.copy(), faces=out.faces[keep], process=False)
        try:
            candidate = fill_planar_loop(opened, ring.tolist())
        except ValueError:
            continue
        cap_area = candidate.area_faces[keep.sum():].sum()
        if (len(candidate.faces) != len(out.faces)-2
                or not np.isclose(cap_area, out.area_faces[incident].sum(), rtol=1e-9, atol=1e-9)
                or not np.isclose(candidate.volume, out.volume, rtol=1e-9, atol=1e-9)
                or not np.allclose(candidate.bounds, out.bounds, rtol=0, atol=tol)):
            continue
        out = candidate
        removed += 1
    if not removed:
        raise ValueError('No safely removable planar interior vertices found')
    out.remove_unreferenced_vertices()
    if not out.is_volume:
        raise ValueError('Reduced mesh is not a closed positive volume')
    return out
