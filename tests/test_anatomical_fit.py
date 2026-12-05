"""Model-first anatomical fitting on a synthetic subject derived from the base."""
import unittest
import numpy as np
from ezcad.anatomical_fit import load_base, coarse_fit, refine, head_region, landmark_points, ANATOMY, BACKGROUND


def _subject(base):
    v = np.asarray(base.vertices, float).copy(); head = v[:, 1] > 560
    c = np.array([0, 700., 80])
    v[head] = c+(v[head]-c)*np.array([1.10, .95, 1.04])   # wider, shorter, deeper head
    v[head & (v[:, 0] > 0), 0] += 3.                         # asymmetry
    return v


def _views(v, f, head):
    from ezcad.depth_fusion import _id_buffer
    import trimesh
    out = []
    for yaw in (-40, 0, 35, 70):
        a = np.radians(yaw); C = np.array([0, 700., 80])+np.array([np.sin(a), 0, np.cos(a)])*450
        z = np.array([0, 700., 80])-C; z /= np.linalg.norm(z); x = np.cross([0, -1, 0], z); x /= np.linalg.norm(x); y = np.cross(z, x)
        R = np.stack([x, y, z]); K = np.array([[1300., 0, 575.5], [0, 1300., 767.5], [0, 0, 1]]); P = K@np.column_stack([R, -R@C])
        sub = trimesh.Trimesh(v, f[head[f].all(1)], process=False); sub.remove_unreferenced_vertices()
        lab = np.where(_id_buffer(sub, P, (1536, 1152)) >= 0, ANATOMY, BACKGROUND).astype(np.int8)
        out.append({'projection': P, 'label': lab})
    return out


class AnatomicalFit(unittest.TestCase):
    def test_coarse_fit_then_render_compare_deform(self):
        base, corr, source = load_base()
        self.assertIn('CC0', source)
        f = np.asarray(base.faces); v = _subject(base); region = head_region(base.vertices)
        X = landmark_points(v, f, corr)
        coarse, r1 = coarse_fit(base, corr, X, region)
        self.assertLess(r1['landmark_rms_after'], 1.5)
        self.assertTrue(coarse.is_volume)
        best, r2 = refine(coarse, corr, X, _views(v, f, region), region, iterations=4)
        self.assertGreaterEqual(r2['best_mean_iou'], r2['mean_known_pixel_iou'][0])
        self.assertGreater(r2['best_mean_iou'], .9)
        self.assertTrue(best.is_volume)
        # The fitted head matches the synthetic subject's head, not the base.
        err = np.linalg.norm(np.asarray(best.vertices)[region]-v[region], axis=1)
        base_err = np.linalg.norm(np.asarray(base.vertices)[region]-v[region], axis=1)
        self.assertLess(np.median(err), .5*np.median(base_err))


if __name__ == '__main__':
    unittest.main()
