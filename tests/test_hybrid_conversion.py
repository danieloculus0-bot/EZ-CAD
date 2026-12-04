import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import trimesh
from ezcad.hybrid import load_body
from ezcad.hybrid_edits import topology_key
from ezcad.hybrid_conversion import build, faceted_solid, conversion_error
from ezcad.kernel import rebuild, preview, export_model

class FacetedConversion(unittest.TestCase):
    def test_roundtrip_and_native_addition(self):
        raw=trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
        source=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,_=load_body(source)
        f=dict(id='mesh',type='faceted_brep',mesh_source=source,source_topology=topology_key(m))
        doc=dict(version=1,units='in',features=[f])
        original=copy.deepcopy(doc)
        solid,receipt=build(f)
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(),1000,places=5)
        self.assertLessEqual(receipt['max_bounds_deviation_mm'],1e-5)
        self.assertEqual(preview(doc)['conversions'][0]['representation'],'faceted_brep')
        self.assertEqual(doc,original)
        doc=json.loads(json.dumps(doc))
        doc['features'] += [dict(id='s',type='sketch',kind='rectangle',x=0,y=0,w=4,h=4,offset=10),
                            dict(id='e',type='extrude',sketch='s',distance=2)]
        self.assertAlmostEqual(rebuild(doc).Volume(),1032,places=4)
        doc['features'][-1]['distance']=3
        self.assertAlmostEqual(rebuild(doc).Volume(),1048,places=4)
        self.assertEqual(doc['features'][0]['mesh_source'],source)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'part.step'
            export_model(doc,p,'STEP')
            self.assertIn('ISO-10303-21',p.read_text())
        f['source_topology']='bad'
        with self.assertRaises(ValueError): build(f)

    def test_open_mesh_rejected(self):
        m=trimesh.creation.box()
        m.update_faces(list(range(11)))
        with self.assertRaises(ValueError): faceted_solid(m)

    def test_planar_consolidation_and_legacy_replay(self):
        raw=trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
        source=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,_=load_body(source)
        f=dict(id='mesh',type='faceted_brep',mesh_source=source,source_topology=topology_key(m))
        legacy,old=build(f)
        self.assertEqual(old['representation'],'faceted_brep')
        f['conversion_mode']='planar'
        solid,receipt=build(json.loads(json.dumps(f)))
        self.assertEqual(receipt['representation'],'planar_brep')
        self.assertEqual(receipt['native_faces'],6)
        self.assertEqual(receipt['original_faces'],12)
        self.assertAlmostEqual(solid.Volume(),legacy.Volume(),places=6)
        self.assertLessEqual(receipt['symmetric_difference_mm3'],1e-6)
        self.assertLessEqual(receipt['max_bounds_deviation_mm'],1e-5)
        self.assertTrue(all(face.geomType()=='PLANE' for face in solid.Faces()))
        self.assertEqual(f['mesh_source'],source)
        f['conversion_mode']='unsupported'
        with self.assertRaises(ValueError): build(f)

    def test_conversion_eligibility_matches_backend_and_preview(self):
        import numpy as np
        closed=trimesh.creation.box()
        opened=closed.copy()
        opened.update_faces(list(range(11)))
        other=closed.copy()
        other.apply_translation([3,0,0])
        disconnected=trimesh.util.concatenate([closed,other])
        large=trimesh.creation.icosphere(subdivisions=4)
        for mesh,eligible in [(closed,True),(opened,False),(disconnected,False),(large,False)]:
            with self.subTest(faces=len(mesh.faces),eligible=eligible):
                raw=mesh.export(file_type='stl')
                f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
                loaded,_=load_body(f)
                record=preview(dict(version=1,features=[f]))['hybrid']['bodies'][0]
                self.assertEqual(record['conversion_available'],eligible)
                self.assertEqual(record['conversion_error'],conversion_error(loaded))
                if eligible:
                    self.assertTrue(faceted_solid(loaded).isValid())
                else:
                    with self.assertRaises(ValueError):
                        faceted_solid(loaded)

    def test_combined_body_conversion_disabled(self):
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10,mesh_operation='intersection')
        doc=dict(version=1,features=[f,
            dict(id='s',type='sketch',kind='rectangle',plane='XY',x=0,y=0,w=8,h=8,offset=5),
            dict(id='e',type='extrude',sketch='s',distance=10)])
        record=preview(doc)['hybrid']['bodies'][0]
        self.assertFalse(record['conversion_available'])
        self.assertIn('Separate',record['conversion_error'])

    def test_converted_solid_target_and_receipts_in_mixed_document(self):
        from ezcad.hybrid_targets import options
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        source=dict(id='converted',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,_=load_body(source)
        converted=dict(id='converted',type='faceted_brep',mesh_source=source,
                       source_topology=topology_key(m),conversion_mode='planar')
        tool=dict(source,id='tool',tx=3)
        doc=dict(version=1,units='in',features=[converted,
            dict(id='s',type='sketch',kind='rectangle',plane='XY',x=40,y=0,w=6,h=6,offset=0),
            dict(id='e',type='extrude',sketch='s',distance=4),tool])
        before=copy.deepcopy(doc)
        p=preview(doc)
        self.assertEqual(p['conversions'][0]['native_faces'],6)
        self.assertEqual({x['id'] for x in options(doc)},{'converted','e'})
        self.assertEqual({x['id'] for x in p['hybrid']['bodies'][0]['native_targets']},{'converted','e'})
        self.assertEqual(doc,before)
        tool.update(mesh_operation='intersection',native_target='converted')
        reopened=json.loads(json.dumps(doc))
        p=preview(reopened)
        self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],700,places=3)
        self.assertTrue(p['hybrid']['has_residual_cad'])
        self.assertEqual(p['conversions'][0]['representation'],'planar_brep')
        reopened['features'][2]['distance']=7
        p=preview(reopened)
        self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],700,places=3)
        self.assertAlmostEqual(p['hybrid']['cad_bounds'][1][2],7,places=5)
        self.assertEqual(reopened['features'][0]['mesh_source'],source)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'mixed.step'
            with self.assertRaises(ValueError):
                export_model(reopened,path,'STEP')
            self.assertFalse(path.exists())
