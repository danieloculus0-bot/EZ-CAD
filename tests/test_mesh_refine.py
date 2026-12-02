import unittest
import numpy as np
import trimesh
from ezcad.mesh_refine import refine
from ezcad.mesh_repair import digest, load

class MeshRefine(unittest.TestCase):
    def test_protected_box(self):
        raw=trimesh.creation.box().export(file_type='glb')
        data,r=refine(raw)
        self.assertEqual(r['moved_vertices'],0)
        self.assertTrue(r['after']['positive_volume'])
        self.assertEqual(r['source_sha256'],digest(raw))
        self.assertEqual(r['output_sha256'],digest(data))
    def test_colored_sphere(self):
        mesh=trimesh.creation.icosphere(subdivisions=3)
        mesh.visual.vertex_colors=np.tile([30,80,200,255],(len(mesh.vertices),1))
        raw=mesh.export(file_type='glb');data,r=refine(raw)
        self.assertGreater(r['moved_vertices'],0)
        self.assertTrue(r['vertex_colors_preserved'])
        self.assertLessEqual(r['actual_max_displacement_mm'],.2501)
        self.assertLessEqual(r['max_shell_volume_change_fraction'],.020001)
        self.assertEqual(r['before']['bounds'],r['after']['bounds'])
        self.assertEqual(r['before']['triangles'],r['after']['triangles'])
        self.assertTrue(load(data).is_volume)
    def test_open_mesh_rejected(self):
        m=trimesh.creation.box();m.update_faces(np.arange(len(m.faces))!=0)
        with self.assertRaisesRegex(ValueError,'Repair the mesh'):
            refine(m.export(file_type='glb'))
    def test_invalid_limits(self):
        raw=trimesh.creation.box().export(file_type='glb')
        with self.assertRaises(ValueError):refine(raw,iterations=21)
        with self.assertRaises(ValueError):refine(raw,max_shift_mm=3)

if __name__=='__main__':unittest.main()
