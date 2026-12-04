"""Geometry-only 3MF writer acceptance (standalone; not yet wired to export)."""
import base64
import hashlib
import importlib.util
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import trimesh

from ezcad import generator_acceptance as ga
from ezcad.threemf import CORE_NS, MODEL_PATH, export_model_3mf, read_3mf, write_3mf

HAVE_LXML = importlib.util.find_spec('lxml') is not None


def hybrid_doc(operation='separate'):
    raw = trimesh.creation.icosphere(subdivisions=2).export(file_type='glb')
    return {'version': 1, 'features': [
        {'id': 'm', 'name': 'Mesh', 'type': 'mesh_body', 'format': 'glb',
         'source': base64.b64encode(raw).decode(), 'source_sha256': hashlib.sha256(raw).hexdigest(),
         'size_mm': 60, 'mesh_operation': operation},
        {'id': 's', 'type': 'sketch', 'kind': 'circle', 'r': 35, 'x': 0, 'y': 0, 'plane': 'XY', 'offset': -5},
        {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': 6}]}


class Package(unittest.TestCase):
    def setUp(self):
        c = ga.corpus()
        self.torus = c['torus_R40_r12']['mesh']
        self.box = c['box_100x60x40']['mesh'].copy()
        self.box.apply_translation([200, 0, 0])

    def test_structure_units_and_determinism(self):
        data = write_3mf([self.torus, self.box], names=['Torus', 'Box <&> "1"'], title='T & U')
        self.assertEqual(data, write_3mf([self.torus, self.box], names=['Torus', 'Box <&> "1"'], title='T & U'))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(z.namelist(), ['[Content_Types].xml', '_rels/.rels', MODEL_PATH])
            self.assertIsNone(z.testzip())
            types = ElementTree.fromstring(z.read('[Content_Types].xml'))
            defaults = {d.get('Extension'): d.get('ContentType') for d in types}
            self.assertEqual(defaults['model'], 'application/vnd.ms-package.3dmanufacturing-3dmodel+xml')
            self.assertEqual(defaults['rels'], 'application/vnd.openxmlformats-package.relationships+xml')
            rel = ElementTree.fromstring(z.read('_rels/.rels'))[0]
            self.assertEqual(rel.get('Target'), '/' + MODEL_PATH)
            self.assertEqual(rel.get('Type'), 'http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel')
            model = ElementTree.fromstring(z.read(MODEL_PATH))
        self.assertEqual(model.tag, '{%s}model' % CORE_NS)
        self.assertEqual(model.get('unit'), 'millimeter')
        ns = {'m': CORE_NS}
        objects = model.findall('m:resources/m:object', ns)
        self.assertEqual([o.get('name') for o in objects], ['Torus', 'Box <&> "1"'])
        self.assertEqual([o.get('type') for o in objects], ['model', 'model'])
        self.assertEqual([i.get('objectid') for i in model.findall('m:build/m:item', ns)], ['1', '2'])
        meta = {m.get('name'): m.text for m in model.findall('m:metadata', ns)}
        self.assertEqual(meta, {'Application': 'EZ-CAD', 'Title': 'T & U'})

    def test_exact_round_trip(self):
        out = read_3mf(write_3mf([self.torus, self.box]))
        for (v, f), mesh in zip(out, [self.torus, self.box]):
            np.testing.assert_array_equal(v, mesh.vertices)
            np.testing.assert_array_equal(f, mesh.faces)
        single = read_3mf(write_3mf(self.torus))
        self.assertEqual(len(single), 1)

    @unittest.skipUnless(HAVE_LXML, 'trimesh 3MF import needs lxml')
    def test_trimesh_reads_package(self):
        data = write_3mf([self.torus, self.box], names=['Torus', 'Box'])
        scene = trimesh.load(io.BytesIO(data), file_type='3mf')
        self.assertEqual(scene.units, 'millimeter')
        parts = {name: geom for name, geom in scene.geometry.items()}
        self.assertEqual(set(parts), {'Torus', 'Box'})
        self.assertAlmostEqual(parts['Box'].volume, 240000.0, places=6)
        self.assertAlmostEqual(parts['Torus'].volume, self.torus.volume, places=6)
        self.assertTrue(all(g.is_volume for g in parts.values()))
        merged = scene.dump(concatenate=True)
        np.testing.assert_allclose(merged.bounds, [[-52, -52, 0], [250, 52, 40]], atol=1e-9)

    def test_rejects_invalid_meshes(self):
        v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        cases = [[(v, np.array([[0, 1, 3]]))],                      # index out of range
                 [(v, np.array([[0, 1, 1]]))],                      # repeated index
                 [(np.array([[0, 0, np.nan], [1, 0, 0], [0, 1, 0]]), np.array([[0, 1, 2]]))],
                 [(v, np.zeros((0, 3), int))],
                 [(v, np.array([[0.0, 1.0, 2.0]]))],
                 [],
                 'not meshes']
        for i, meshes in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                write_3mf(meshes)
        with self.assertRaises(ValueError):
            write_3mf([(v, np.array([[0, 1, 2]]))], names=['a', 'b'])


class DocumentExport(unittest.TestCase):
    def test_separate_hybrid_bodies_become_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'assembly.3mf'
            receipt = export_model_3mf(hybrid_doc(), path)
            objects = read_3mf(path.read_bytes())
        self.assertEqual(receipt['objects'], 2)
        self.assertEqual(len(objects), 2)
        mesh = trimesh.Trimesh(*objects[0], process=False)
        np.testing.assert_allclose(mesh.extents.max(), 60, atol=1e-9)
        cad = trimesh.Trimesh(*objects[1], process=False)
        self.assertTrue(cad.is_volume)
        self.assertAlmostEqual(cad.volume, np.pi * 35 ** 2 * 6, delta=np.pi * 35 ** 2 * 6 * 0.01)

    def test_union_is_one_closed_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fused.3mf'
            receipt = export_model_3mf(hybrid_doc('union'), path)
            stl = Path(tmp) / 'fused.stl'
            from ezcad.kernel import export_model
            export_model(hybrid_doc('union'), stl, 'STL')
            objects = read_3mf(path.read_bytes())
            reference = trimesh.load_mesh(stl)
        self.assertEqual(receipt['objects'], 1)
        self.assertEqual(receipt['closed_volumes'], [True])
        fused = trimesh.Trimesh(*objects[0], process=False)
        self.assertTrue(fused.is_volume)
        self.assertAlmostEqual(fused.volume, reference.volume, delta=reference.volume * 1e-5)

    def test_http_export_native_and_selected_mesh(self):
        import http.client
        import json
        import threading
        from ezcad.__main__ import Handler, ThreadingHTTPServer
        server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        native = {'version':1,'features':[
            {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':20,'h':30},
            {'id':'e','type':'extrude','sketch':'s','distance':10}]}
        try:
            for model,body_id,expected in [(native,None,1),(hybrid_doc(),None,2),(hybrid_doc(),'m',1)]:
                conn = http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=30)
                try:
                    conn.request('POST','/api/export',json.dumps({'model':model,'format':'3MF','body_id':body_id}),{'Content-Type':'application/json'})
                    res=conn.getresponse()
                    raw=res.read()
                    self.assertEqual(res.status,200,raw[:300])
                    self.assertIn('.3mf',res.getheader('Content-Disposition'))
                    objects=read_3mf(raw)
                    self.assertEqual(len(objects),expected)
                    if model is native:
                        self.assertAlmostEqual(trimesh.Trimesh(*objects[0]).volume,6000,places=6)
                finally:
                    conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_native_only_and_selected_body(self):
        native = {'version': 1, 'features': [
            {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'x': 0, 'y': 0, 'w': 20, 'h': 30},
            {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': 10}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'native.3mf'
            export_model_3mf(native, path)
            (v, f), = read_3mf(path.read_bytes())
            body = Path(tmp) / 'body.3mf'
            export_model_3mf(hybrid_doc(), body, body_id='m')
            selected = read_3mf(body.read_bytes())
            with self.assertRaises(ValueError):
                export_model_3mf(hybrid_doc(), Path(tmp) / 'x.3mf', body_id='missing')
        self.assertAlmostEqual(trimesh.Trimesh(v, f).volume, 6000, places=6)
        self.assertEqual(len(selected), 1)


if __name__ == '__main__':
    unittest.main()
