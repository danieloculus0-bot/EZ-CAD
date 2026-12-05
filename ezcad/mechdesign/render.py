"""Screenshots rendered from the actual B-rep tessellation (no AI imagery).

Flat Lambert shading with painter's-order triangle sorting via matplotlib.
Every pixel comes from OCCT-tessellated CAD geometry of the posed assembly.
"""
import math

import numpy as np

PALETTE = ['#d9dde2', '#9fb8cf', '#e8c07d', '#8fc1a9', '#c9a3d6', '#e39a8f', '#a8c66c', '#7fb0e0', '#d7b98e',
           '#b5b5b5', '#f2d16b', '#90d0d0', '#c0a080', '#a0a0d0']


def tessellate(shape, tol=0.08):
    verts, tris = shape.tessellate(tol, 0.3)
    v = np.array([p.toTuple() for p in verts], dtype=float)
    f = np.array(tris, dtype=int)
    return v, f


def subdivide(tri, max_edge, limit=400000):
    """Split long triangles so painter's ordering stays correct."""
    for _ in range(8):
        e = np.stack([np.linalg.norm(tri[:, 1] - tri[:, 0], axis=1), np.linalg.norm(tri[:, 2] - tri[:, 1], axis=1),
                      np.linalg.norm(tri[:, 0] - tri[:, 2], axis=1)], 1).max(1)
        big = e > max_edge
        if not big.any() or len(tri) > limit:
            return tri
        t = tri[big]
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        new = np.concatenate([np.stack(x, 1) for x in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
        tri = np.concatenate([tri[~big], new])
    return tri


def view_matrix(azim, elev):
    a, e = math.radians(azim), math.radians(elev)
    # camera looks toward the origin from direction d
    d = np.array([math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e)])
    up = np.array([0, 0, 1.0])
    right = np.cross(up, d)
    if np.linalg.norm(right) < 1e-9:
        right = np.array([1.0, 0, 0])
    right /= np.linalg.norm(right)
    upv = np.cross(d, right)
    return right, upv, d


def render(shapes, path, title=None, azim=-35, elev=22, size=(9, 7), colors=None, dpi=110, labels=None):
    """``shapes``: dict name -> cq.Shape (already posed)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection

    right, upv, d = view_matrix(azim, elev)
    light = d * 0.6 + upv * 0.5 + right * 0.3
    light /= np.linalg.norm(light)
    polys, cols, depth = [], [], []
    names = list(shapes)
    import cadquery as cq
    bb = cq.Compound.makeCompound(list(shapes.values())).BoundingBox()
    max_edge = 0.025 * max(bb.xlen, bb.ylen, bb.zlen)
    for i, name in enumerate(names):
        v, f = tessellate(shapes[name])
        if not len(f):
            continue
        base = np.array(matplotlib.colors.to_rgb((colors or {}).get(name, PALETTE[i % len(PALETTE)])))
        tri = subdivide(v[f], max_edge)
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-12
        tri, n = tri[ok], n[ok] / ln[ok][:, None]
        facing = n @ d
        tri, n, facing = tri[facing > -1e-6], n[facing > -1e-6], facing[facing > -1e-6]
        shade = 0.35 + 0.65 * np.clip(n @ light, 0, 1)
        p2 = np.stack([tri @ right, tri @ upv], axis=-1)
        polys.extend(p2)
        cols.extend(np.clip(base[None, :] * shade[:, None], 0, 1))
        depth.extend((tri @ d).mean(axis=1))
    order = np.argsort(depth)
    fig, ax = plt.subplots(figsize=size)
    pc = PolyCollection([polys[k] for k in order], facecolors=[cols[k] for k in order], edgecolors='none', antialiaseds=False)
    ax.add_collection(pc)
    allp = np.concatenate(polys) if polys else np.zeros((1, 2))
    lo, hi = allp.min(0), allp.max(0)
    pad = 0.06 * (hi - lo).max()
    ax.set_xlim(lo[0] - pad, hi[0] + pad)
    ax.set_ylim(lo[1] - pad, hi[1] + pad)
    ax.set_aspect('equal')
    ax.axis('off')
    if title:
        ax.set_title(title, fontsize=11)
    fig.text(0.01, 0.01, 'Rendered from EZ-CAD B-rep tessellation', fontsize=7, color='#666')
    fig.tight_layout()
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    return path


def exploded(posed, parents, factor=0.6):
    """Offset each component away from the assembly centre along its centroid direction."""
    import cadquery as cq
    centers = {k: np.array(s.Center().toTuple()) for k, s in posed.items()}
    c0 = np.mean(list(centers.values()), axis=0)
    out = {}
    for k, s in posed.items():
        v = centers[k] - c0
        out[k] = s.translate(cq.Vector(*(v * factor)))
    return out
