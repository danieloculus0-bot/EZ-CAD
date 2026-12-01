import unittest
import numpy as np
import trimesh
from ezcad.mesh_repair import repair,digest

class Repair(unittest.TestCase):
    def test_triangle_hole(self):
        m=trimesh.creation.box();m.visual.vertex_colors=np.tile([20,100,220,255],(len(m.vertices),1));m.update_faces(np.arange(len(m.faces))!=0)
        raw=m.export(file_type='glb');data,r=repair(raw)
        self.assertFalse(r['before']['watertight']);self.assertTrue(r['passed']);self.assertTrue(r['after']['vertex_color']);self.assertEqual(r['source_sha256'],digest(raw));self.assertEqual(r['output_sha256'],digest(data))
    def test_components_retained(self):
        a=trimesh.creation.box();b=a.copy();b.apply_translation([3,0,0]);m=trimesh.util.concatenate([a,b]);_,r=repair(m.export(file_type='glb'));self.assertTrue(r['passed']);self.assertEqual(r['after']['components'],2)
    def test_open_surface_not_certified(self):
        m=trimesh.creation.icosphere(subdivisions=2);m.update_faces(m.triangles_center[:,2]<0);m.remove_unreferenced_vertices();_,r=repair(m.export(file_type='glb'));self.assertFalse(r['passed']);self.assertGreater(r['after']['boundary_edges'],0)
    def test_inverted(self):
        m=trimesh.creation.box();m.invert();_,r=repair(m.export(file_type='glb'));self.assertTrue(r['passed'])

if __name__=='__main__':unittest.main()
