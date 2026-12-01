import base64, copy, hashlib, tempfile, unittest
from pathlib import Path
import trimesh
from ezcad.kernel import preview, export_model
from ezcad.hybrid import load_body, evaluate, occt_boolean


def sample():
    raw=trimesh.creation.icosphere(subdivisions=2).export(file_type='glb')
    return {'version':1,'features':[
        {'id':'m','name':'Mesh','type':'mesh_body','format':'glb','source':base64.b64encode(raw).decode(),'source_sha256':hashlib.sha256(raw).hexdigest(),'size_mm':60},
        {'id':'s','type':'sketch','kind':'circle','r':35,'x':0,'y':0,'plane':'XY','offset':-5},
        {'id':'e','type':'extrude','sketch':'s','distance':6}]}

class Hybrid(unittest.TestCase):
    def test_separate_and_native_history(self):
        doc=sample();p=preview(doc)
        self.assertTrue(p['hybrid']['has_cad']);self.assertFalse(p['hybrid']['combined']);self.assertIsNone(p['properties']['volume'])
        self.assertAlmostEqual(p['hybrid']['mesh_bounds'][0][2],0)
        self.assertAlmostEqual(p['properties']['bounds'][2],65)
        altered=copy.deepcopy(doc);altered['features'][1]['r']=40
        q=preview(altered)
        self.assertGreater(q['properties']['bounds'][0],p['properties']['bounds'][0])
        self.assertEqual(q['hybrid']['source_sha256'],p['hybrid']['source_sha256'])
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'assembly.glb';export_model(doc,path,'GLB');scene=trimesh.load_scene(path);self.assertEqual(len(scene.geometry),2)
            with self.assertRaises(ValueError):export_model(doc,Path(t)/'bad.stl','STL')
            with self.assertRaises(ValueError):export_model(doc,Path(t)/'bad.step','STEP')
    def test_boolean_union_and_stl(self):
        doc=sample();doc['features'][0]['mesh_operation']='union';m,c,u,_,engine=evaluate(doc)
        self.assertTrue(u.is_volume);self.assertEqual(len(u.split()),1)
        self.assertGreater(u.volume,m.volume);self.assertLess(u.volume,m.volume+c.volume)
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'fused.stl';export_model(doc,path,'STL');out=trimesh.load_mesh(path)
            self.assertTrue(out.is_volume);self.assertEqual(len(out.split()),1)
    def test_difference(self):
        doc=sample();doc['features'][0]['mesh_operation']='difference';m,c,u,_,_=evaluate(doc)
        self.assertTrue(u.is_volume);self.assertLess(u.volume,m.volume)
    def test_source_integrity(self):
        f=sample()['features'][0];f['source_sha256']='wrong'
        with self.assertRaises(ValueError):load_body(f)
    def test_fallback(self):
        from ezcad.kernel import rebuild
        from ezcad.hybrid import native
        doc=sample();m,_=load_body(doc['features'][0]);u=occt_boolean(m,rebuild(native(doc)),'union')
        self.assertTrue(u.is_volume);self.assertEqual(len(u.split()),1)

    def test_vertex_colors(self):
        import numpy as np
        m=trimesh.creation.icosphere(subdivisions=1)
        m.visual.vertex_colors=np.tile([230,190,40,255],(len(m.vertices),1))
        raw=m.export(file_type='glb')
        doc={'version':1,'features':[{'id':'m','type':'mesh_body','format':'glb','source':base64.b64encode(raw).decode(),'size_mm':100}]}
        p=preview(doc);self.assertEqual(p['face_colors'][0],[230,190,40])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'colored.glb';export_model(doc,path,'GLB')
            scene=trimesh.load_scene(path)
            self.assertTrue(np.all(next(iter(scene.geometry.values())).visual.vertex_colors[0]==[230,190,40,255]))
