"""Multi-view photo-consistency refinement: small synthetic scenes only."""
import unittest
import numpy as np
import trimesh
from tools.synthetic_head import look_at, render_photo
from ezcad.photo_refine import refine

CENTER = np.zeros(3)


def dented(depth=4., radius=50.):
    """Closed sphere with a smooth inward dent facing +z (a concavity silhouettes cannot see)."""
    m = trimesh.creation.icosphere(5, radius)
    v = m.vertices.copy(); u = v/np.linalg.norm(v, axis=1, keepdims=True)
    ang = np.degrees(np.arccos(np.clip(u[:, 2], -1, 1)))
    v -= u*(depth*np.clip(np.cos(np.radians(ang)*90/22), 0, 1)**2*(ang < 22))[:, None]
    return trimesh.Trimesh(v, m.faces, process=True)


def views(mesh, yaws=(-45, -25, -8, 8, 25, 45), pitches=(-15, 15), textured=True):
    out = []
    for p in pitches:
        for y in yaws:
            a, b = np.radians(y), np.radians(p)
            C = 260*np.array([np.sin(a)*np.cos(b), np.sin(b), np.cos(a)*np.cos(b)])
            R, t = look_at(C, target=(0, 0, 0))
            K = np.array([[900., 0, 199.5], [0, 900., 199.5], [0, 0, 1]])
            q = mesh.vertices@R.T+t; uv = q[:, :2]/q[:, 2:]*900+199.5
            mask = np.zeros((400, 400), bool)
            import cv2
            hull = cv2.convexHull(np.round(uv).astype(np.int32)); m8 = np.zeros((400, 400), np.uint8)
            cv2.fillConvexPoly(m8, hull, 1); mask = m8.astype(bool)
            view = {'K': K, 'R': R, 't': t, 'mask': mask}
            rgba = render_photo(mesh, view, noise=1., seed=len(out)) if textured else np.dstack([np.full((400, 400, 3), 128, np.uint8), mask*255])
            gray = cv2.cvtColor(np.ascontiguousarray(rgba[:, :, :3], np.uint8), cv2.COLOR_RGB2GRAY)
            out.append({'gray': gray, 'mask': mask, 'projection': K@np.column_stack([R, t])})
    return out


class PhotoRefine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truth = dented()
        cls.envelope = trimesh.creation.icosphere(3, 50.)   # the silhouette-consistent hull

    def test_concavity_recovered_and_elsewhere_preserved(self):
        out, receipt = refine(self.envelope, views(self.truth), edge_mm=2.)
        self.assertTrue(out.is_volume)
        r = np.linalg.norm(out.vertices, axis=1); u = out.vertices/r[:, None]
        dent = u[:, 2] > np.cos(np.radians(6)); rim = (u[:, 2] < np.cos(np.radians(35))) & (u[:, 2] > .5)
        # Dent centre is 4 mm deep: recover at least half of it.
        self.assertLess(np.median(r[dent]), 50-2.)
        # Convex, correctly enveloped surface must not be eroded.
        self.assertLess(np.abs(np.median(r[rim])-50.), .6)
        self.assertGreater(receipt['observed_vertex_fraction'], .2)
        # The unseen back is inferred, never reported as observed, and stays on the envelope.
        back = u[:, 2] < -.5
        self.assertTrue(np.all(receipt['vertex_evidence'][back] == 'inferred'))
        self.assertLess(np.abs(r[back]-50).max(), .3)

    def test_untextured_photos_do_not_invent_geometry(self):
        with self.assertRaisesRegex(ValueError, 'Insufficient consistent'):
            refine(self.envelope, views(self.truth, textured=False), edge_mm=2.)


if __name__ == '__main__':
    unittest.main()


class DepthFusion(unittest.TestCase):
    def test_fused_surface_keeps_concavity_and_labels_unseen_regions(self):
        from ezcad.depth_fusion import fuse
        truth = dented(); V = views(truth)
        coarse, _ = refine(trimesh.creation.icosphere(3, 50.), V, edge_mm=2.)
        out, receipt = fuse(coarse, V, voxel=1.)
        self.assertTrue(out.is_volume)
        r = np.linalg.norm(out.vertices-out.vertices.mean(0)*0, axis=1); u = out.vertices/r[:, None]
        self.assertLess(np.median(r[u[:, 2] > np.cos(np.radians(6))]), 50-2.)
        rim = (u[:, 2] < np.cos(np.radians(35))) & (u[:, 2] > .5)
        self.assertLess(np.abs(np.median(r[rim])-50.), .6)
        back = u[:, 2] < -.6
        self.assertTrue(np.all(receipt['vertex_evidence'][back] == 'inferred'))
        self.assertGreater(receipt['consistent_depth_samples'], 2000)
