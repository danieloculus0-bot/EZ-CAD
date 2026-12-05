"""Accessories and anatomical details as separate bodies with shape priors.

Segmentation separates skin from accessories, so accessories need not be
carved into the head as unexplained lumps. Each starts from a structural
prior and takes from the photographs only what the photographs determine:

* Cap = crown + brim. The crown is the fitted cranium offset by fabric and
  hair thickness above a band through the forehead and temples (anatomically
  inferred). The brim is a thin plate whose outline and tilt come from the
  photographic evidence: the part of the evidence hull that projects beyond
  the head in front of the forehead.
* Eyeballs: spheres fitted to each eye's landmark ring, set behind the lids.

Every body is closed and returned separately with an evidence receipt; the
caller may keep the bodies apart or union them for printing.
"""
import numpy as np
import trimesh

LEFT_EYE = (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)
RIGHT_EYE = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)


def _man(m):
    import manifold3d as mf
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32), tri_verts=np.asarray(m.faces, np.uint32)))


def _tri(M):
    mm = M.to_mesh()
    # Manifold output is already indexed and closed; trimesh's vertex merging
    # can join near-coincident vertices where bodies touch and break it.
    return trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts), process=False)


def _largest(M):
    parts = _tri(M).split(only_watertight=True)
    return max(parts, key=lambda p: p.volume) if len(parts) else None


def cap(head, evidence, X, frame, fabric=6., brim_thickness=4.):
    """Crown (prior) + brim (evidence outline). Returns (mesh, receipt) or (None, receipt)."""
    import manifold3d as mf
    H, W = frame['height'], frame['width']; y, z = frame['y'], frame['z']
    # Offset a relaxed copy: ears and other fine relief would pinch the offset
    # surface and tear the crown shell.
    # Only the head: relaxing and offsetting the full body makes arms and
    # fingers self-intersect, which corrupts the booleans.
    head = _largest(_man(head).trim_by_plane(y.tolist(), float(X[152]@y-.3*H)))
    if head is None:return None, {'crown': 'head trim failed'}
    relaxed = head.copy(); trimesh.smoothing.filter_taubin(relaxed, iterations=30)
    outer = relaxed.copy(); outer.vertices = outer.vertices+fabric*outer.vertex_normals
    MH, MO, ME = _man(head), _man(outer), _man(evidence)
    front = X[9]+.10*H*y
    left = X[127]+.12*H*y-.25*W*z; right = X[356]+.12*H*y-.25*W*z
    n = np.cross(left-front, right-front); n /= np.linalg.norm(n)
    if n@y < 0:n = -n
    crown = _largest((MO-MH).trim_by_plane(n.tolist(), float(n@front)).trim_by_plane(y.tolist(), float(X[1]@y)))
    brow = float(np.mean([X[105]@y, X[334]@y]))
    region = _largest((ME-MO).trim_by_plane(y.tolist(), brow).trim_by_plane(z.tolist(), float(X[10]@z-5)))
    receipt = {'crown': 'fitted cranium offset (inferred)' if crown is not None else 'unavailable'}
    if crown is None:return None, receipt
    body = _man(crown)
    if region is not None and region.volume > 1:
        pts = np.asarray(region.vertices)
        c = pts.mean(0); _, _, Vt = np.linalg.svd(pts-c); normal = Vt[2] if Vt[2]@y > 0 else -Vt[2]
        u = np.cross(normal, frame['x']); u /= np.linalg.norm(u); w = np.cross(u, normal)
        # Outline and tilt come from the evidence; the plate is attached where
        # a brim meets the crown, at the front of the cap band (the hull's
        # thickness above the brim is unresolved, not real).
        origin = c+((front-c)@normal-.5*brim_thickness)*normal
        uv = np.c_[(pts-origin)@w, (pts-origin)@u]
        from scipy.spatial import ConvexHull
        hull = uv[ConvexHull(uv).vertices]
        plate = mf.CrossSection([hull.tolist()]).extrude(brim_thickness)
        M = np.column_stack([w, u, normal, origin])               # local (w, u, n) -> world
        plate = plate.transform(M.tolist())
        brim = _largest(plate-MO)
        if brim is not None:
            body = body+_man(brim)
            receipt['brim'] = {'source': 'evidence footprint and tilt', 'thickness': brim_thickness,
                               'outline_area': float(ConvexHull(uv).volume), 'tilt_deg': float(np.degrees(np.arccos(abs(normal@y))))}
    out = _largest(body)
    if out is None:return None, {**receipt, 'status': 'union produced no closed body'}
    receipt.update(volume=float(out.volume), evidence='brim outline observed; crown shape and thickness inferred')
    return out, receipt


def eyeballs(X, frame, radius=12.):
    """Spheres behind each eye opening, sized and placed from the landmark rings."""
    balls = []; info = []
    for ring, side in ((RIGHT_EYE, 'right'), (LEFT_EYE, 'left')):
        P = X[list(ring)]; c = P.mean(0)
        width = float(np.linalg.norm(X[ring[0]]-X[ring[8]]))
        r = float(np.clip(.42*width, .7*radius, 1.3*radius))
        centre = c-frame['z']*(.55*r)        # cornea just behind the lid line
        s = trimesh.creation.icosphere(3, r); s.apply_translation(centre)
        balls.append(s); info.append({'side': side, 'radius': r, 'eye_width': width})
    return balls, {'eyes': info, 'evidence': 'placement from landmarks; globe radius inferred from eye width'}
