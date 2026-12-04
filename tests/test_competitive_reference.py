import tempfile
import unittest
from pathlib import Path
import cadquery as cq
import trimesh
from tools.compare_reference import compare
from ezcad.hybrid_conversion import conversion_error


class CompetitiveReference(unittest.TestCase):
    def test_equal_volume_displaced_solid_is_not_equivalent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ref=root/'reference.step';good=root/'same.step';bad=root/'shifted.step'
            solid=cq.Workplane('XY').box(10,20,30)
            for shape,path in [(solid,ref),(solid,good),(solid.translate((1,0,0)),bad)]:
                cq.exporters.export(shape,str(path))
            a=compare(good,ref,'step',.01);b=compare(bad,ref,'step',.01)
            self.assertTrue(a['metrics']['matches_reference'])
            self.assertFalse(b['metrics']['matches_reference'])
            self.assertAlmostEqual(b['metrics']['extra_material_mm3'],600.)
            self.assertAlmostEqual(b['metrics']['missing_material_mm3'],600.)
            self.assertAlmostEqual(b['metrics']['symmetric_difference_fraction'],.2)
    def test_mesh_reference_requires_same_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ref=root/'reference.stl';good=root/'same.stl';bad=root/'shifted.stl'
            mesh=trimesh.creation.box(extents=[10,20,30])
            mesh.export(ref);mesh.export(good);mesh.apply_translation([20,0,0]);mesh.export(bad)
            self.assertTrue(compare(good,ref,'mesh',.01,samples=1000)['metrics']['matches_reference'])
            self.assertFalse(compare(bad,ref,'mesh',.01,samples=1000)['metrics']['matches_reference'])
    def test_conversion_rejects_duplicate_face(self):
        import numpy as np
        m=trimesh.creation.box()
        self.assertIsNone(conversion_error(m))
        bad=trimesh.Trimesh(vertices=m.vertices,faces=np.vstack((m.faces,m.faces[:1])),process=False)
        self.assertIsNotNone(conversion_error(bad))
