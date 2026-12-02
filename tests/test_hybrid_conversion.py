import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import trimesh
from ezcad.hybrid import load_body
from ezcad.hybrid_edits import topology_key
from ezcad.hybrid_conversion import build, faceted_solid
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
