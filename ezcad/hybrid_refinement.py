"""Conforming midpoint refinement of selected STL triangles."""
import numpy as np
import trimesh

MAX_FACES = 250000


def refine_region(mesh, ids):
    if (not isinstance(ids, list) or not ids or len(ids) > len(mesh.faces)
            or any(type(i) is not int or not 0 <= i < len(mesh.faces) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('Select distinct valid mesh faces')
    if not mesh.is_winding_consistent or np.any(mesh.area_faces <= 1e-12):
        raise ValueError('Refinement requires consistent nondegenerate triangles')
    counts = np.bincount(mesh.edges_unique_inverse, minlength=len(mesh.edges_unique))
    if np.any(counts > 2):
        raise ValueError('Refinement requires manifold edges')
    faces = np.asarray(mesh.faces)
    xyz = np.asarray(mesh.vertices)
    def key(a, b):
        return (min(a, b), max(a, b))
    marked = set()
    for a,b,c in faces[ids].tolist():
        marked.update((key(a,b),key(b,c),key(c,a)))
    # Every incident triangle shares exactly the same midpoint index.
    edge_ids = {e:len(xyz)+i for i,e in enumerate(sorted(marked))}
    growth = sum(int(counts[i]) for i,e in enumerate(mesh.edges_unique.tolist()) if tuple(e) in marked)
    if len(faces)+growth > MAX_FACES:
        raise ValueError('Refinement exceeds triangle budget')
    vertices = np.vstack((xyz, [(xyz[a]+xyz[b])*0.5 for a,b in edge_ids]))
    result = []
    for a,b,c in faces.tolist():
        mids = [edge_ids.get(key(a,b)),edge_ids.get(key(b,c)),edge_ids.get(key(c,a))]
        n = sum(m is not None for m in mids)
        if n == 0:
            result.append([a,b,c])
        elif n == 3:
            u,v,w = mids
            result.extend([[a,u,w],[u,b,v],[w,v,c],[u,v,w]])
        else:
            # Rotate the original winding to put the split edge(s) first.
            verts = [a,b,c]
            start = next(i for i in range(3) if mids[i] is not None and
                         (n == 1 or mids[(i+1)%3] is not None))
            a,b,c = (verts[(start+i)%3] for i in range(3))
            u,v = mids[start],mids[(start+1)%3]
            if n == 1:
                result.extend([[a,u,c],[u,b,c]])
            else:
                result.extend([[a,u,c],[u,v,c],[u,b,v]])
    out = trimesh.Trimesh(vertices=vertices,faces=result,process=False)
    tol = max(1e-8,float(max(mesh.extents))*1e-9)
    if (len(out.faces) != len(faces)+growth or not out.is_winding_consistent
            or out.is_watertight != mesh.is_watertight
            or np.any(out.area_faces <= 1e-12)
            or not np.isclose(out.area,mesh.area,rtol=1e-9,atol=1e-9)
            or not np.allclose(out.bounds,mesh.bounds,rtol=0,atol=tol)
            or (mesh.is_volume and (not out.is_volume or not np.isclose(out.volume,mesh.volume,rtol=1e-9,atol=1e-9)))):
        raise ValueError('Refinement failed topology or shape validation')
    return out
