import unittest
import numpy as np
import trimesh
from ezcad.hybrid_edits import apply_edits, topology_key

class ProtectedSmoothing(unittest.TestCase):
    def test_closed_sphere_and_replay(self):
        m=trimesh.creation.icosphere(subdivisions=2,radius=10)
        e=dict(type='smooth_region',selection='vertex',indices=list(range(len(m.vertices))),
               topology=topology_key(m),strength=.25,iterations=2,angle_deg=60,max_mm=1)
        out=apply_edits(m,[e])
        self.assertTrue(out.is_volume)
        np.testing.assert_array_equal(out.faces,m.faces)
        self.assertGreater(np.max(np.linalg.norm(out.vertices-m.vertices,axis=1)),0)
        self.assertLessEqual(np.max(np.linalg.norm(out.vertices-m.vertices,axis=1)),1)
        np.testing.assert_allclose(apply_edits(m,[e]).vertices,out.vertices)
        with self.assertRaises(ValueError): apply_edits(m,[dict(e,max_mm=1e-8)])
        with self.assertRaises(ValueError): apply_edits(out,[e])
    def test_crease_and_boundary_protection(self):
        m=trimesh.creation.box()
        e=dict(type='smooth_region',selection='vertex',indices=list(range(len(m.vertices))),
               topology=topology_key(m),strength=.25,iterations=1,angle_deg=35,max_mm=1)
        with self.assertRaisesRegex(ValueError,'protected'): apply_edits(m,[e])
        m=trimesh.Trimesh(vertices=[[0,0,0],[2,0,0],[2,2,0],[0,2,0],[1,1,.1]],
                          faces=[[0,1,4],[1,2,4],[2,3,4],[3,0,4]],process=False)
        e.update(indices=list(range(5)),topology=topology_key(m))
        out=apply_edits(m,[e])
        np.testing.assert_array_equal(out.vertices[:4],m.vertices[:4])
        self.assertAlmostEqual(out.vertices[4,2],.075)
