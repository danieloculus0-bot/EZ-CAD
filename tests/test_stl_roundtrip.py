import unittest
from unittest.mock import patch
import numpy as np
import trimesh
from ezcad.stl_roundtrip import checked_stl,reopen

class StlRoundtrip(unittest.TestCase):
    def test_clean_box(self):
        mesh=trimesh.creation.box()
        self.assertTrue(reopen(checked_stl(mesh)).is_volume)

    def test_serialization_opposite_pair(self):
        mesh=trimesh.creation.box()
        original_export=trimesh.Trimesh.export
        # Model the observed serialization defect: an opposite face pair
        # on an existing edge, with zero net signed volume.
        v=np.vstack([mesh.vertices,mesh.vertices[0]+[.17,.23,.31]])
        face=[int(mesh.edges_unique[0,0]),int(mesh.edges_unique[0,1]),len(v)-1]
        bad=trimesh.Trimesh(vertices=v,faces=np.vstack([mesh.faces,face,face[::-1]]),process=False)
        raw=original_export(bad,file_type='stl')
        self.assertFalse(reopen(raw).is_volume)
        def serialize(obj,*args,**kwargs):
            if obj is mesh:return raw
            return original_export(obj,*args,**kwargs)
        with patch.object(trimesh.Trimesh,'export',serialize):
            restored=reopen(checked_stl(mesh))
        self.assertTrue(restored.is_volume)
        self.assertEqual(len(restored.faces),len(mesh.faces))
        self.assertAlmostEqual(restored.volume,mesh.volume)

if __name__=='__main__':unittest.main()
