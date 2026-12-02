"""Preserve closed triangle mesh topology across binary STL quantization."""
import io
import math
import numpy as np
import trimesh


def reopen(data):
    return trimesh.load_mesh(io.BytesIO(data),file_type='stl',process=True)


def checked_stl(mesh):
    """Cancel only exact opposite coincident face pairs introduced by serialization.

    No smoothing, vertex displacement beyond STL precision, or arbitrary hole
    filling. Reject any remaining topology or volume defect.
    """
    raw=mesh.export(file_type='stl')
    if not mesh.is_volume:
        return raw  # existing open-surface export; not a printable-solid claim
    m=reopen(raw)
    if m.is_volume:
        return raw
    # A rounded thin sliver may become a double-sided zero-thickness triangle.
    # Only remove an isolated pair with exactly the same vertices and opposite
    # orientation. Same-winding duplicates or triple faces remain failures.
    faces=m.faces
    _,inverse,counts=np.unique(np.sort(faces,axis=1),axis=0,return_inverse=True,return_counts=True)
    remove=np.zeros(len(faces),dtype=bool)
    ids=np.flatnonzero(counts[inverse]==2)
    groups={}
    for i in ids:
        groups.setdefault(int(inverse[i]),[]).append(i)
    for a,b in groups.values():
        f,g=faces[a],faces[b]
        if np.array_equal(f,g[::-1]) or np.array_equal(f,np.roll(g[::-1],1)) or np.array_equal(f,np.roll(g[::-1],2)):
            remove[[a,b]]=True
    if not remove.any():
        raise ValueError('STL quantization damaged closed mesh topology')
    m.update_faces(~remove)
    m.remove_unreferenced_vertices()
    if not m.is_volume:
        raise ValueError('STL quantization defect cannot be repaired by cancelling coincident opposite faces')
    out=m.export(file_type='stl')
    final=reopen(out)
    if (not final.is_volume or
        not np.allclose(final.bounds,mesh.bounds,rtol=1e-6,atol=1e-5) or
        not math.isclose(float(final.volume),float(mesh.volume),rel_tol=1e-5,abs_tol=1e-8) or
        len(final.split(only_watertight=False,repair=False))!=len(mesh.split(only_watertight=False,repair=False))):
        raise ValueError('STL repair changed dimensions, volume or component count')
    return out
