"""Face-mesh prior fitting and evidence-weighted smoothing: synthetic data only."""
import unittest
import cv2
import numpy as np
import trimesh
from ezcad.face_prior import N, topology, subject_template, fit, surface
from ezcad.adaptive_smooth import smooth, strength_from_evidence


def _subject():
    v, _ = topology(); X = v*10.
    X = X*np.array([1.08, .96, 1.05]); X[:, 0] += .04*np.maximum(X[:, 0], 0)   # proportions + asymmetry
    return X-X.mean(0)


def _views(X, focal=1300., yaws=(-35, 0, 25, 50), noise=.5, seed=0):
    rng = np.random.default_rng(seed); out = {}; dims = {}; shapes = []
    for i, y in enumerate(yaws):
        R = cv2.Rodrigues(np.array([np.radians(180+8*(i % 2)), 0, 0]))[0]@cv2.Rodrigues(np.array([0, np.radians(y), 0]))[0]
        t = np.array([0, 0, 420.]); K = np.array([[focal, 0, 575.5], [0, focal, 767.5], [0, 0, 1]])
        cam = X@R.T+t; uv = cam[:, :2]/cam[:, 2:]*focal+K[:2, 2]+rng.normal(0, noise, (N, 2))
        # Detector-like relative depth: noisy, arbitrary offset, image-x scale.
        z = (cam[:, 2]-cam[:, 2].mean())*focal/420.+rng.normal(0, 3., N)
        out[i] = uv; dims[i] = (1152, 1536); shapes.append(np.c_[uv, z])
    return out, dims, shapes


class FacePrior(unittest.TestCase):
    def test_cameras_focal_and_subject_shape(self):
        X = _subject(); pts, dims, shapes = _views(X)
        T, info = subject_template(shapes)
        self.assertFalse(info['scale_verified'])
        cams, Y, receipt = fit(pts, dims, T, focal_prior=1250.)
        self.assertEqual(receipt['views'], [0, 1, 2, 3])
        self.assertLess(abs(receipt['focal_px']/1300-1), .06)
        # Shape up to similarity: the fitted face is the subject, not the canonical average.
        a = Y-Y.mean(0); b = X-X.mean(0)
        U, S, Vt = np.linalg.svd(a.T@b); R = U@Vt; s = S.sum()/np.sum(a*a)
        err = np.sqrt(np.mean(np.sum((s*a@R-b)**2, 1)))
        self.assertLess(err, 2.)
        # Scale gauge anchored: cameras at a plausible distance, not collapsed.
        C = [-np.linalg.solve(P[:, :3], P[:, 3]) for _, P in cams.values()]
        self.assertTrue(all(200 < np.linalg.norm(c-Y.mean(0)) < 900 for c in C))
        self.assertTrue(surface(Y).faces.shape == (898, 3))

    def test_inconsistent_photo_rejected(self):
        X = _subject(); pts, dims, shapes = _views(X, yaws=(-35, 0, 25, 50, 10))
        pts[4] = pts[4]+np.random.default_rng(1).normal(0, 25, pts[4].shape)
        T, _ = subject_template(shapes[:4])
        _, _, receipt = fit(pts, dims, T, focal_prior=1300.)
        self.assertIn('4', receipt['rejected_views'])


class AdaptiveSmooth(unittest.TestCase):
    def test_supported_kept_unsupported_smoothed_volume_preserved(self):
        m = trimesh.creation.icosphere(4, 50.)
        rng = np.random.default_rng(0); m.vertices += rng.normal(0, .6, m.vertices.shape)
        supported = m.vertices[:, 2] > 0
        out, receipt = smooth(m, strength_from_evidence(m, supported))
        self.assertTrue(receipt['accepted']); self.assertLess(receipt['volume_change'], .01)
        moved = np.linalg.norm(out.vertices-m.vertices, axis=1)
        self.assertLess(np.median(moved[m.vertices[:, 2] > 15]), .1*np.median(moved[m.vertices[:, 2] < -15]))
        self.assertTrue((np.einsum('ij,ij->i', out.face_normals, m.face_normals) > 0).all())


if __name__ == '__main__':
    unittest.main()
