"""Model-first reconstruction: fit a complete anatomical base, then sculpt evidence into it.

Reconstruction-first pipelines carve whatever the photographs imply and then
repair the defects. This module reverses the order, like a sculptor:

1. Base: the closed MakeHuman HM08 body (CC0), already anatomically coherent
   (skull, eyelids, nose, lips, detailed ears, jaw, neck, shoulders).
2. Coarse fit: a similarity transform, then a smooth thin-plate-spline
   deformation that moves the base's face onto the subject's evidence-fitted
   face points (ezcad.face_prior). Far regions are anchored, so the unseen
   cranium and body stay anatomical: inferred, never claimed as observed.
3. Render, compare, deform: the model is projected into every registered
   photograph; its silhouette contour is compared with the anatomy mask
   (skin classes) while pixels of hair, clothing and accessories count as
   unknown, not as background. Contour corrections from all views and the
   face-point targets are combined into one smooth displacement field over
   the head and neck. An iteration is kept only if the multi-view score
   improves; the best model so far is always retained.

The structure (base + correspondences + evidence terms + regularized
deformation + accept-if-better loop) is object-class agnostic.
"""
from pathlib import Path
import cv2
import numpy as np
import trimesh
from scipy.interpolate import RBFInterpolator
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve

from .face_prior import CONTOUR, N

ANATOMY, BACKGROUND, UNKNOWN = 1, 0, -1


def load_base():
    d = np.load(Path(__file__).parent/'data'/'anatomical_base_hm08.npz')
    mesh = trimesh.Trimesh(d['vertices'].astype(float), d['faces'], process=False)
    if not mesh.is_volume:raise ValueError('Anatomical base is not a closed volume')
    return mesh, (d['mp_faces'], d['mp_bary'].astype(float)), str(d['source'])


def landmark_points(vertices, faces, corr):
    fi, b = corr
    return np.einsum('ij,ijk->ik', b, vertices[faces[fi]])


def _similarity(src, dst):
    a = src.mean(0); b = dst.mean(0); A = src-a; B = dst-b
    U, S, Vt = np.linalg.svd(B.T@A); D = np.eye(3)
    if np.linalg.det(U@Vt) < 0:D[2, 2] = -1
    R = U@D@Vt; s = np.trace(np.diag(S)@D)/np.sum(A*A)
    return s, R, b-s*R@a


def coarse_fit(base, corr, X, head_region):
    """Similarity + thin-plate deformation of the base onto face points X."""
    v = np.asarray(base.vertices, float); f = np.asarray(base.faces)
    P = landmark_points(v, f, corr)
    w = np.ones(N, bool); w[list(CONTOUR)] = False
    s, R, t = _similarity(P[w], X[w])
    v = s*v@R.T+t; P = s*P@R.T+t
    # Anchors with zero displacement keep far anatomy (cranium back, torso) as
    # the scaled base: inferred geometry, not stretched by face evidence.
    dist = np.min(np.linalg.norm(v[:, None, :]-P[None, ::8, :], axis=2), axis=1)
    far = np.flatnonzero(dist > .35*np.ptp(P[:, 0]))
    anchors = far[::max(1, len(far)//600)]
    centers = np.r_[P, v[anchors]]; disp = np.r_[X-P, np.zeros((len(anchors), 3))]
    smoothing = np.r_[np.where(w, 1., 25.), np.full(len(anchors), 50.)]
    rbf = RBFInterpolator(centers, disp, kernel='thin_plate_spline', smoothing=smoothing)
    move = np.flatnonzero(head_region)
    v2 = v.copy(); v2[move] += rbf(v[move])
    out = trimesh.Trimesh(v2, f, process=False)
    return out, {'scale': float(s), 'landmark_rms_after': float(np.sqrt(np.mean(np.sum((landmark_points(v2, f, corr)-X)**2, 1)))),
                 'anchors': int(len(anchors))}


def _laplacian(mesh, idx):
    e = mesh.edges_unique; n = len(mesh.vertices)
    A = coo_matrix((np.ones(2*len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    A = A[idx][:, idx]; return diags(np.asarray(A.sum(1)).ravel())-A


def _render_ids(mesh, P, shape, near=1e-3):
    """Face-id buffer. Faces not wholly in front of the camera are skipped
    (close, low or wide-angle phone cameras can sit beside the neck or
    shoulders); ids are indices into the full mesh."""
    import cv2
    h, w = shape; v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces)
    q = v@P[:, :3].T+P[:, 3]
    infront = (q[f, 2] > near).all(1)
    if not infront.any():raise ValueError('Surface behind the camera')
    z = np.where(q[:, 2] > near, q[:, 2], 1.); uv = q[:, :2]/z[:, None]; depth = q[f, 2].mean(1)
    C = -np.linalg.solve(P[:, :3], P[:, 3])
    front = np.flatnonzero(infront & (np.einsum('ij,ij->i', mesh.face_normals, C-mesh.triangles_center) > 0))
    order = front[np.argsort(-depth[front])]
    ids = np.full((h, w), -1, np.int32)
    fixed = np.round(np.clip(uv, -1e5, 1e5)*16).astype(np.int32)
    for k in order:
        cv2.fillConvexPoly(ids, fixed[f[k]], (int(k),), lineType=cv2.LINE_8, shift=4)
    return ids


def _contour_terms(mesh, P, label, sdt, region):
    """Per-vertex 3D corrections from one view's silhouette disagreement."""
    v = np.asarray(mesh.vertices); n = np.asarray(mesh.vertex_normals)
    C = -np.linalg.solve(P[:, :3], P[:, 3]); ray = v-C; depth = np.linalg.norm(ray, axis=1); ray /= depth[:, None]
    q = v@P[:, :3].T+P[:, 3]; uv = q[:, :2]/q[:, 2:]
    h, w = label.shape; x = np.rint(uv[:, 0]).astype(int); y = np.rint(uv[:, 1]).astype(int)
    inside = (x >= 1) & (x < w-1) & (y >= 1) & (y < h-1)
    # Render only the region (head and neck): the rest of the body is outside
    # these views or behind close cameras.
    rf = np.asarray(mesh.faces); rf = rf[region[rf].all(1)]
    sub = trimesh.Trimesh(mesh.vertices, rf, process=False); sub.remove_unreferenced_vertices()
    ids = _render_ids(sub, P, label.shape); model = ids >= 0
    # Contour vertices: grazing to the ray and on the model's image outline.
    edge = model & ~cv2.erode(model.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    edge = cv2.dilate(edge.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    graze = np.abs(np.einsum('ij,ij->i', n, ray)) < .35
    cand = np.flatnonzero(region & inside & graze)
    cand = cand[edge[y[cand], x[cand]]]
    lab = label[y[cand], x[cand]]; care = lab != UNKNOWN
    cand = cand[care]
    focal = np.linalg.norm(np.cross(P[0, :3], P[2, :3]))/np.linalg.norm(P[2, :3])**2
    delta_px = sdt[y[cand], x[cand]]                      # >0: target extends further out
    out_dir = n[cand]-np.einsum('ij,ij->i', n[cand], ray[cand])[:, None]*ray[cand]
    out_dir /= np.maximum(np.linalg.norm(out_dir, axis=1, keepdims=True), 1e-9)
    d3 = (delta_px*depth[cand]/focal)[:, None]*out_dir
    # Score: agreement of model and anatomy on pixels that are not unknown.
    known = label != UNKNOWN; target = label == ANATOMY
    inter = (model & target & known).sum(); union = ((model | target) & known).sum()
    return cand, d3, float(inter/max(union, 1)), float(np.median(np.abs(delta_px))) if len(cand) else 0.


def refine(mesh, corr, X, views, region, iterations=8, step=.6, smooth=4., landmark_weight=2.):
    """Render-compare-deform loop. views: [{'projection', 'label'}] with labels
    ANATOMY / BACKGROUND / UNKNOWN per pixel. Returns (best mesh, receipt)."""
    f = np.asarray(mesh.faces); idx = np.flatnonzero(region); pos = -np.ones(len(mesh.vertices), int); pos[idx] = np.arange(len(idx))
    L = _laplacian(mesh, idx)
    sdts = []
    for v in views:
        lab = v['label']; anat = (lab == ANATOMY).astype(np.uint8)
        inside = cv2.distanceTransform(anat, cv2.DIST_L2, 5); outside = cv2.distanceTransform(1-anat, cv2.DIST_L2, 5)
        sdts.append(inside-outside)
    fi, b = corr
    def score(m):
        res = [_contour_terms(m, v['projection'], v['label'], s, region) for v, s in zip(views, sdts)]
        return res, float(np.mean([r[2] for r in res]))
    best = mesh.copy(); res, best_score = score(best); history = [best_score]; current = best; held_total = 0
    for _ in range(iterations):
        n = len(idx); target = np.zeros((n, 3)); weight = np.zeros(n)
        for cand, d3, _, _ in res:
            k = pos[cand]; ok = k >= 0
            np.add.at(target, k[ok], d3[ok]); np.add.at(weight, k[ok], 1.)
        # Face-point targets keep the evidence-fitted face where it is.
        P = landmark_points(np.asarray(current.vertices), f, corr); lm = X-P
        for j in range(3):
            vk = f[fi][:, j]; k = pos[vk]; ok = k >= 0
            np.add.at(target, k[ok], landmark_weight*b[ok, j:j+1]*lm[ok]); np.add.at(weight, k[ok], landmark_weight*b[ok, j])
        target = np.where(weight[:, None] > 0, target/np.maximum(weight, 1e-9)[:, None], 0)
        A = diags(np.minimum(weight, 3.)+1e-3)+smooth*L
        disp = np.column_stack([spsolve(A.tocsc(), np.minimum(weight, 3.)*target[:, k]) for k in range(3)])
        base_v = np.asarray(current.vertices); vv = base_v.copy(); vv[idx] += step*disp
        trial = trimesh.Trimesh(vv, f, process=False); held = 0
        # Hold back only the vertices of faces the step would fold (and their
        # neighbours); halve the whole step only if folds persist.
        for _ in range(4):
            bad = np.einsum('ij,ij->i', trial.face_normals, current.face_normals) <= 0
            if not bad.any():break
            verts = np.unique(f[bad]); ring = np.unique(f[np.isin(f, verts).any(1)])
            vv[ring] = base_v[ring]; held += len(ring); trial = trimesh.Trimesh(vv, f, process=False)
        if (np.einsum('ij,ij->i', trial.face_normals, current.face_normals) <= 0).any():step *= .5;continue
        held_total += held
        res_t, sc = score(trial); history.append(sc)
        current, res = trial, res_t
        if sc > best_score:best, best_score = trial.copy(), sc
        elif sc < best_score-.01:step *= .5
    return best, {'method': 'render_compare_deform_silhouette_and_face_points', 'iterations': len(history)-1,
                  'mean_known_pixel_iou': history, 'best_mean_iou': best_score, 'held_vertices': int(held_total),
                  'landmark_rms': float(np.sqrt(np.mean(np.sum((landmark_points(np.asarray(best.vertices), f, corr)-X)**2, 1))))}


def head_region(base_vertices, neck_below_chin_mm=150.):
    """Vertices of the head and neck in base coordinates (HM08 y up, mm)."""
    v = np.asarray(base_vertices)
    chin_y = 618.   # HM08 chin (MediaPipe 152) height, mm
    return v[:, 1] > chin_y-neck_below_chin_mm
