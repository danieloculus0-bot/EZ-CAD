"""Evidence-weighted, volume-preserving surface refinement.

Global smoothing either leaves voxel staircases and seams or erases eyelids,
nostrils and lips. Here every vertex gets its own strength in [0, 1]:

* geometry supported by multi-view evidence (dense photo-consistency, a
  face fitted to many photographs) is barely touched;
* geometry that only silhouettes or anatomical envelopes shaped (voxel
  staircases, inferred cranium, seams between them) is smoothed strongly;
* strength is reduced where the surface is sharply curved and supported, so
  supported detail such as nostrils and lips survives.

Smoothing is Taubin lambda/mu (shrink then inflate), which keeps volume and
avoids the shrinkage of plain Laplacian smoothing; a final volume check
rejects the result if it changed volume by more than a set tolerance.
"""
import numpy as np
from scipy.sparse import coo_matrix, diags


def _laplacian(mesh):
    e = mesh.edges_unique; n = len(mesh.vertices)
    A = coo_matrix((np.ones(2*len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    deg = np.asarray(A.sum(1)).ravel()
    return diags(1/np.maximum(deg, 1))@A


def smooth(mesh, strength, iterations=20, lamb=.5, mu=-.53, max_volume_change=.01):
    """Return (mesh, receipt). ``strength`` is per vertex, 0 = keep, 1 = full."""
    s = np.clip(np.asarray(strength, float), 0, 1)
    if s.shape != (len(mesh.vertices),):raise ValueError('One strength per vertex required')
    if not mesh.is_volume:raise ValueError('Adaptive smoothing requires a closed volume')
    M = _laplacian(mesh); v0 = np.asarray(mesh.vertices, float).copy(); f = np.asarray(mesh.faces)
    n0 = mesh.face_normals.copy(); held = 0
    for _ in range(6):
        v = v0.copy()
        for _ in range(iterations):
            v += (lamb*s)[:, None]*(M@v-v)
            v += (mu*s)[:, None]*(M@v-v)
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]; n = np.cross(b-a, c-a)
        flipped = np.einsum('ij,ij->i', n, n0) <= 0
        if not flipped.any():break
        # Never change surface orientation: hold the vertices of faces that
        # would fold (typically marching-cubes slivers) and recompute.
        bad = np.unique(f[flipped]); held += len(bad); s = s.copy(); s[bad] = 0
    out = mesh.copy(); out.vertices = v
    change = abs(out.volume/mesh.volume-1)
    if not out.is_volume or change > max_volume_change:
        return mesh, {'accepted': False, 'reason': f'volume change {change:.4f}' if out.is_volume else 'not a closed volume'}
    moved = np.linalg.norm(v-v0, axis=1)
    return out, {'accepted': True, 'method': 'evidence_weighted_taubin', 'iterations': iterations, 'held_vertices': int(held),
                 'volume_change': float(change), 'mean_strength': float(s.mean()),
                 'max_displacement': float(moved.max()), 'mean_displacement_supported': float(moved[s < .3].mean()) if (s < .3).any() else 0.,
                 'mean_displacement_unsupported': float(moved[s >= .3].mean()) if (s >= .3).any() else 0.}


def strength_from_evidence(mesh, supported, curvature_scale=None, low=.08, high=1.):
    """Per-vertex strength: low where supported (lower still where curved), high elsewhere.

    ``supported``: boolean per vertex. Curvature is the length of the
    umbrella Laplacian relative to ``curvature_scale`` (default: mean edge).
    """
    M = _laplacian(mesh); v = np.asarray(mesh.vertices, float)
    curv = np.linalg.norm(M@v-v, axis=1)
    scale = curvature_scale or float(mesh.edges_unique_length.mean())
    detail = np.clip(curv/(.5*scale), 0, 1)
    supported = np.asarray(supported, bool).copy()
    # Close pinholes: a vertex mostly surrounded by supported vertices is
    # supported. Isolated strength jumps fold tiny triangles.
    for _ in range(3):supported |= (M@supported.astype(float)) > .5
    s = np.where(supported, low*(1-.7*detail), high)
    # Feather the boundary over several rings; no re-sharpening afterwards.
    for _ in range(4):s = .5*s+.5*(M@s)
    return s
