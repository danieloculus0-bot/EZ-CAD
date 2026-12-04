import base64
import copy
import unittest
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview
from ezcad.hybrid_edits import translate_region, topology_key


def body(id, tx=0):
    source=trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
    return dict(id=id,type='mesh_body',format='stl',source=base64.b64encode(source).decode(),size_mm=10,tx=tx)


class RegionSelection(unittest.TestCase):
    def test_single_and_multi_body_offsets(self):
        model=dict(version=1,features=[body('a')])
        m,_=load_body(model['features'][0])
        first=preview(model)['hybrid']['bodies'][0]
        self.assertTrue(first['editable'])
        self.assertEqual(first['topology'],topology_key(m))
        model['features'].append(body('b',30))
        p=preview(model)
        second=p['hybrid']['bodies'][1]
        self.assertEqual(second['face_start'],len(m.faces))
        self.assertEqual(second['vertex_start'],len(m.vertices))
        mb,_=load_body(model['features'][1])
        np.testing.assert_array_equal(np.asarray(p['triangles'])[second['face_start']:]-second['vertex_start'],mb.faces)

    def test_edge_translation_and_invalid_edge(self):
        doc=dict(version=1,features=[body('a'),body('b',30)])
        before=copy.deepcopy(doc)
        m,_=load_body(doc['features'][0])
        edge=next(e for e in m.edges_unique if np.all(m.vertices[e,2]>9)).tolist()
        result=translate_region(doc,'a','edge',[edge],[0,0,1])
        edited,_=load_body(result['features'][0])
        expected=m.vertices.copy();expected[edge,2]+=1
        np.testing.assert_allclose(edited.vertices,expected)
        self.assertTrue(edited.is_volume)
        self.assertEqual(result['features'][1],before['features'][1])
        self.assertEqual(doc,before)
        with self.assertRaises(ValueError):
            translate_region(doc,'a','edge',[[edge[0],edge[0]]],[0,0,1])
        self.assertEqual(doc,before)
