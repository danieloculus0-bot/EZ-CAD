import io
import unittest
import numpy as np
import trimesh
from ezcad.high_detail import export_stl

class HighDetail(unittest.TestCase):
    def test_above_native_limit(self):
        mesh=trimesh.creation.icosphere(subdivisions=7,radius=1.)
        self.assertGreater(len(mesh.faces),250000)
        stl,r=export_stl(mesh.export(file_type='glb'),100.)
        restored=trimesh.load_mesh(io.BytesIO(stl),file_type='stl',process=True)
        self.assertEqual(len(restored.faces),len(mesh.faces))
        self.assertEqual(len(restored.vertices),len(mesh.vertices))
        self.assertTrue(restored.is_volume)
        self.assertEqual(restored.euler_number,mesh.euler_number)
        np.testing.assert_allclose(restored.extents,[100,100,100],atol=1e-4)
        self.assertAlmostEqual(restored.bounds[0,2],0.,places=5)
        self.assertAlmostEqual(restored.volume,r['volume_mm3'],places=4)
        self.assertFalse(r['decimated']);self.assertFalse(r['native_import'])
        print(r)
    def test_reject_invalid(self):
        mesh=trimesh.creation.box();mesh.update_faces(np.arange(len(mesh.faces)-1))
        with self.assertRaisesRegex(ValueError,'closed'):export_stl(mesh.export(file_type='glb'),100.)
        with self.assertRaises(ValueError):export_stl(b'invalid',100.)
        with self.assertRaises(ValueError):export_stl(b'invalid',0.)
    def test_export_mode_validation(self):
        from ezcad.generation import photo_mesh
        with self.assertRaisesRegex(ValueError,'explicit export-only'):
            photo_mesh(b'invalid',True,adaptive_field=True)
        with self.assertRaisesRegex(ValueError,'384'):
            photo_mesh(b'invalid',True,resolution=256,export_only=True)
        with self.assertRaisesRegex(ValueError,'geometry-only'):
            photo_mesh(b'invalid',True,resolution=384,geometry_only=False,export_only=True)

if __name__=='__main__':unittest.main()
