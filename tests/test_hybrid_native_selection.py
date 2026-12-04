import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import trimesh
from ezcad.kernel import preview, rebuild
from ezcad.hybrid import native, load_body
from ezcad.hybrid_edits import translate_region


def mesh_body(id, tx):
    raw=trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
    return dict(id=id,type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10,tx=tx)


def plate(id, x):
    return [dict(id=id+'s',type='sketch',kind='rectangle',plane='XY',offset=0,x=x,y=0,w=10,h=10),
            dict(id=id+'e',type='extrude',sketch=id+'s',distance=10)]


class NativeSelectionInHybrid(unittest.TestCase):
    def test_exact_refs_and_mixed_reedit(self):
        doc=dict(version=1,units='in',features=[mesh_body('mesh',0),*plate('a',30),*plate('b',60)])
        plain=preview(native(doc))
        before=copy.deepcopy(doc)
        hybrid=preview(doc)
        for key in ('edges','edge_refs','face_meshes'):
            self.assertTrue(hybrid[key])
            self.assertEqual(hybrid[key],plain[key])
        doc['features'].append(mesh_body('second',90))
        self.assertEqual(preview(doc)['edge_refs'],plain['edge_refs'])
        doc['features'].pop()
        # Apply a genuine exact selected-edge chamfer through the native kernel.
        ref=next(ref for ref in hybrid['edge_refs'] if ref['center'][0]<40)
        doc['features'].append(dict(id='ch',type='chamfer',size=1,edge_refs=[ref]))
        shape=rebuild(native(doc))
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()),2)
        self.assertLess(shape.Volume(),2000)
        self.assertGreater(shape.Volume(),1900)
        m,_=load_body(doc['features'][0])
        ids=[i for i,v in enumerate(m.vertices) if v[2]>9]
        candidate=translate_region(doc,'mesh','vertex',ids,[0,0,1])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'mixed.ezcad'
            self.assertFalse(path.exists())
            path.write_text(json.dumps(candidate),encoding='utf-8')
            saved=path.read_bytes()
            reopened=json.loads(saved)
            reopened['features'][-1]['size']=.5
            self.assertGreater(rebuild(native(reopened)).Volume(),shape.Volume())
            again=translate_region(reopened,'mesh','vertex',ids,[0,0,1])
            self.assertAlmostEqual(load_body(again['features'][0])[0].volume,1200)
            self.assertEqual(again['features'][0]['source'],before['features'][0]['source'])
            self.assertEqual(path.read_bytes(),saved)
            self.assertTrue(preview(again)['edge_refs'])

    def test_consumed_operand_not_selectable(self):
        doc=dict(version=1,features=[mesh_body('mesh',0),*plate('a',0)])
        doc['features'][0]['mesh_operation']='intersection'
        out=preview(doc)
        self.assertTrue(out['hybrid']['combined'])
        for key in ('edges','edge_refs','face_meshes'):
            self.assertEqual(out[key],[])
