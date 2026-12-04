import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.kernel import preview, export_model
from ezcad.hybrid import load_body
from ezcad.hybrid_edits import translate_region

def fixture():
    raw = trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
    return dict(version=1,units='in',features=[
        dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),
             source_sha256=hashlib.sha256(raw).hexdigest(),size_mm=10),
        dict(id='s1',type='sketch',kind='rectangle',plane='XY',x=0,y=0,w=8,h=8,offset=5),
        dict(id='e1',name='Near extrusion',type='extrude',sketch='s1',distance=10),
        dict(id='s2',type='sketch',kind='rectangle',plane='XY',x=30,y=0,w=6,h=6,offset=0),
        dict(id='e2',name='Far extrusion',type='extrude',sketch='s2',distance=4)])

class NativeTargets(unittest.TestCase):
    def test_target_roundtrip_and_region_edit(self):
        doc=fixture()
        before=copy.deepcopy(doc)
        p=preview(doc)
        choices=p['hybrid']['bodies'][0]['native_targets']
        self.assertEqual([x['id'] for x in choices],['e1','e2'])
        mesh,_=load_body(doc['features'][0])
        ids=np.flatnonzero(mesh.vertices[:,2]>9).tolist()
        doc=translate_region(doc,'mesh','vertex',ids,[0,0,1])
        self.assertEqual(before['features'][0]['source'],doc['features'][0]['source'])
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        p=preview(doc)
        self.assertTrue(p['hybrid']['targeted'])
        self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],384,places=3)
        np.testing.assert_allclose(p['hybrid']['cad_bounds'],[[27,-3,0],[33,3,4]],atol=1e-5)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'part.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            reopened=json.loads(path.read_text(encoding='utf-8'))
            reopened['features'][4]['distance']=7
            q=preview(reopened)
            self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],384,places=3)
            self.assertAlmostEqual(q['hybrid']['cad_bounds'][1][2],7)
            self.assertEqual(reopened['features'][0]['source'],before['features'][0]['source'])
            export_model(reopened,Path(tmp)/'part.glb','GLB')
            self.assertEqual(len(trimesh.load_scene(Path(tmp)/'part.glb').graph.nodes_geometry),2)
        self.assertEqual(before,fixture())

    def test_target_ambiguity_and_invalid_id(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='no-such-feature')
        before=copy.deepcopy(doc)
        with self.assertRaises(ValueError):
            preview(doc)
        self.assertEqual(doc,before)
        doc['features'][0]['native_target']='e1'
        doc['features'][3]['x']=0
        doc['features'][3]['offset']=5
        with self.assertRaises(ValueError):
            preview(doc)

    def test_all_boolean_modes_keep_unrelated_solid(self):
        for op,volume in [('union',1320),('difference',680),('intersection',320)]:
            with self.subTest(op=op):
                doc=fixture()
                doc['features'][0].update(mesh_operation=op,native_target='e1')
                p=preview(doc)
                self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],volume,places=3)
                self.assertTrue(p['hybrid']['bodies'][0]['watertight'])
                np.testing.assert_allclose(p['hybrid']['cad_bounds'],[[27,-3,0],[33,3,4]],atol=1e-5)


    def test_residual_face_edge_references_and_native_hole(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        p=preview(doc)
        self.assertEqual(len(p['edge_refs']),12)
        self.assertEqual(len(p['face_meshes']),6)
        self.assertTrue(all(r['center'][0]>20 for r in p['edge_refs']))
        self.assertTrue(all(f['ref']['center'][0]>20 for f in p['face_meshes']))
        doc['features'].append(dict(id='hole',type='hole',plane='XY',x=30,y=0,
                                    offset=4,diameter=2,depth=4))
        q=preview(doc)
        self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],320,places=3)
        self.assertTrue(any(f['ref']['kind']=='CYLINDER' for f in q['face_meshes']))
        self.assertTrue(all(r['center'][0]>20 for r in q['edge_refs']))
        from ezcad.kernel import rebuild
        from ezcad.hybrid import native
        from ezcad.hybrid_targets import partition
        _, remaining=partition(doc,rebuild(native(doc)),'e1')
        self.assertAlmostEqual(remaining.Volume(),144-4*np.pi,places=5)

    def test_residual_selected_edge_chamfer_and_reopen(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        p=preview(doc)
        edge=next(r for r in p['edge_refs'] if abs(r['measure']-4)<1e-5)
        doc['features'].append(dict(id='chamfer',type='chamfer',size=.5,
                                    edges='all',edge_refs=[edge]))
        q=preview(doc)
        self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],320,places=3)
        self.assertTrue(q['edge_refs'])
        self.assertEqual(q['hybrid']['bodies'][0]['source_sha256'],
                         p['hybrid']['bodies'][0]['source_sha256'])
        reopened=json.loads(json.dumps(doc))
        reopened['features'][-1]['size']=.75
        self.assertAlmostEqual(preview(reopened)['hybrid']['bodies'][0]['volume'],320,places=3)

    def test_modification_of_target_fails_closed(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        doc['features'].append(dict(id='hole',type='hole',plane='XY',x=0,y=0,
                                    offset=15,diameter=2,depth=10))
        before=copy.deepcopy(doc)
        with self.assertRaisesRegex(ValueError,'Native target'):
            preview(doc)
        self.assertEqual(doc,before)


    def test_multiple_independent_booleans_roundtrip_and_release(self):
        doc=fixture()
        second=copy.deepcopy(doc['features'][0])
        second.update(id='mesh2',tx=30)
        doc['features'].append(second)
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        p=preview(doc)
        self.assertEqual([x['id'] for x in p['hybrid']['bodies'][1]['native_targets']],['e2'])
        second.update(mesh_operation='difference',native_target='e2')
        doc['features'].extend([
            dict(id='s3',type='sketch',kind='rectangle',plane='XY',x=60,y=0,w=6,h=6,offset=0),
            dict(id='e3',type='extrude',sketch='s3',distance=4)])
        before=copy.deepcopy(doc)
        p=preview(doc)
        a,b=p['hybrid']['bodies']
        self.assertAlmostEqual(a['volume'],320,places=3)
        self.assertAlmostEqual(b['volume'],856,places=3)
        self.assertTrue(a['watertight'] and b['watertight'])
        self.assertEqual([x['id'] for x in a['native_targets']],['e1','e3'])
        self.assertEqual([x['id'] for x in b['native_targets']],['e2','e3'])
        self.assertTrue(all(r['center'][0]>50 for r in p['edge_refs']))
        np.testing.assert_allclose(p['hybrid']['cad_bounds'],[[57,-3,0],[63,3,4]],atol=1e-5)
        self.assertEqual(doc,before)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'multi.ezcad'
            path.write_text(json.dumps(doc))
            reopened=json.loads(path.read_text())
            reopened['features'][4]['distance']=5
            q=preview(reopened)
            self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],320,places=3)
            self.assertAlmostEqual(q['hybrid']['bodies'][1]['volume'],820,places=3)
            self.assertEqual(reopened['features'][5]['source'],second['source'])
            export_model(reopened,Path(tmp)/'multi.glb','GLB')
            self.assertEqual(len(trimesh.load_scene(Path(tmp)/'multi.glb').graph.nodes_geometry),3)
        doc['features'][5]['mesh_operation']='separate'
        q=preview(doc)
        self.assertEqual([x['id'] for x in q['hybrid']['bodies'][0]['native_targets']],['e1','e2','e3'])
        self.assertTrue(q['hybrid']['bodies'][1]['editable'])

    def test_duplicate_and_implicit_targets_rejected_atomically(self):
        doc=fixture()
        second=copy.deepcopy(doc['features'][0])
        second.update(id='mesh2',tx=30,mesh_operation='intersection',native_target='e1')
        doc['features'].append(second)
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        original=copy.deepcopy(doc)
        with self.assertRaisesRegex(ValueError,'already assigned'):
            preview(doc)
        self.assertEqual(doc,original)
        del second['native_target']
        original=copy.deepcopy(doc)
        with self.assertRaisesRegex(ValueError,'explicit native target'):
            preview(doc)
        self.assertEqual(doc,original)

    def test_all_native_targets_consumed(self):
        doc=fixture()
        second=copy.deepcopy(doc['features'][0])
        second.update(id='mesh2',tx=30,mesh_operation='intersection',native_target='e2')
        doc['features'].append(second)
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        p=preview(doc)
        self.assertTrue(p['hybrid']['has_cad'])
        self.assertFalse(p['hybrid']['has_residual_cad'])
        self.assertIsNone(p['hybrid']['cad_bounds'])
        self.assertEqual(p['edge_refs'],[])
        self.assertEqual(p['face_meshes'],[])
        self.assertAlmostEqual(p['hybrid']['bodies'][1]['volume'],144,places=3)
        with tempfile.TemporaryDirectory() as tmp:
            export_model(doc,Path(tmp)/'multi.glb','GLB')
            self.assertEqual(len(trimesh.load_scene(Path(tmp)/'multi.glb').graph.nodes_geometry),2)

    def test_explicit_target_survives_suppression_and_reopen(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        before=copy.deepcopy(doc)
        self.assertAlmostEqual(preview(doc)['hybrid']['bodies'][0]['volume'],320,places=3)
        doc['features'][4]['suppressed']=True
        saved=copy.deepcopy(doc)
        p=preview(json.loads(json.dumps(doc)))
        self.assertEqual(doc,saved)
        self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],320,places=3)
        self.assertEqual(p['hybrid']['bodies'][0]['native_target'],'e1')
        self.assertEqual([x['id'] for x in p['hybrid']['bodies'][0]['native_targets']],['e1'])
        self.assertFalse(p['hybrid']['has_residual_cad'])
        self.assertEqual(p['edge_refs'],[])
        self.assertAlmostEqual(p['properties']['volume'],320,places=3)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'target.glb'
            export_model(doc,path,'GLB')
            self.assertEqual(len(trimesh.load_scene(path).graph.nodes_geometry),1)
        # Suppressing the actual target must never silently bind to e2.
        wrong=copy.deepcopy(before)
        wrong['features'][2]['suppressed']=True
        snapshot=copy.deepcopy(wrong)
        with self.assertRaisesRegex(ValueError,'Native target'):
            preview(wrong)
        self.assertEqual(wrong,snapshot)
        # Restore the unrelated solid and its native editability.
        doc['features'][4]['suppressed']=False
        doc['features'][4]['distance']=7
        q=preview(doc)
        self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],320,places=3)
        self.assertAlmostEqual(q['hybrid']['cad_bounds'][1][2],7)
        self.assertEqual(doc['features'][0]['source'],before['features'][0]['source'])

    def test_single_explicit_target_survives_unrelated_feature_deletion(self):
        doc=fixture()
        doc['features'][0].update(mesh_operation='intersection',native_target='e1')
        del doc['features'][3:5]
        p=preview(doc)
        self.assertAlmostEqual(p['hybrid']['bodies'][0]['volume'],320,places=3)
        self.assertEqual(p['hybrid']['bodies'][0]['native_target'],'e1')
        self.assertFalse(p['hybrid']['has_residual_cad'])
        doc['features'][0]['mesh_operation']='separate'
        del doc['features'][0]['native_target']
        q=preview(doc)
        self.assertTrue(q['hybrid']['bodies'][0]['editable'])
        self.assertTrue(q['hybrid']['bodies'][0]['mesh_boolean_available'])
        self.assertEqual(q['hybrid']['bodies'][0]['native_targets'],[])
