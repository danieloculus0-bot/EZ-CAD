import base64
import copy
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body
from ezcad.hybrid_edits import topology_key
from ezcad.kernel import export_model


class SelectedMeshExport(unittest.TestCase):
    def test_split_body_exports_keep_geometry_and_source(self):
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        f=dict(id='a',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,_=load_body(f)
        children=[]
        for i,side in enumerate(('negative','positive')):
            child=copy.deepcopy(f)
            child['id']='ab'[i]
            child['mesh_edits']=[dict(type='plane_cut',axis=2,offset_mm=3,side=side,topology=topology_key(m))]
            children.append(child)
        doc=dict(version=1,units='in',features=children)
        before=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            for fmt in ('STL','OBJ'):
                for id,volume in [('a',300),('b',700)]:
                    path=Path(tmp)/('body.'+fmt.lower())
                    export_model(doc,path,fmt,body_id=id)
                    out=trimesh.load_mesh(path,process=True)
                    self.assertTrue(out.is_volume)
                    self.assertAlmostEqual(out.volume,volume,places=4)
                    expected,_=load_body(next(f for f in children if f['id']==id))
                    np.testing.assert_allclose(out.bounds,expected.bounds)
            for id,volume in [('a',300),('b',700)]:
                path=Path(tmp)/('selected-'+id+'.glb')
                export_model(doc,path,'GLB',body_id=id)
                scene=trimesh.load_scene(path)
                self.assertEqual(len(scene.graph.nodes_geometry),1)
                out=trimesh.util.concatenate(scene.dump())
                self.assertTrue(out.is_volume)
                self.assertAlmostEqual(out.volume*1e9,volume,places=3)
                expected,_=load_body(next(f for f in children if f['id']==id))
                expected.apply_scale(.001)
                expected.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                np.testing.assert_allclose(out.bounds,expected.bounds,atol=1e-8)
            path=Path(tmp)/'whole.glb'
            export_model(doc,path,'GLB')
            self.assertEqual(len(trimesh.load_scene(path).graph.nodes_geometry),2)
            for id,fmt in [('missing','STL'),('missing','GLB'),('a','STEP'),('','OBJ')]:
                bad=Path(tmp)/'invalid'
                with self.assertRaises(ValueError):
                    export_model(doc,bad,fmt,body_id=id)
                self.assertFalse(bad.exists())
            suppressed=copy.deepcopy(doc)
            suppressed['features'][1]['suppressed']=True
            with self.assertRaises(ValueError):
                export_model(suppressed,Path(tmp)/'suppressed.stl','STL',body_id='b')
        self.assertEqual(doc,before)
