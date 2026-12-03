import csv
import io
import cadquery as cq
import unittest
from ezcad.drawing_bom import build_bom, bom_csv


def fixture():
    doc = {'version': 1, 'features': []}
    features = [{'id': 'a', 'type': 'component', 'part_number': 'P1', 'document': doc},
                {'id': 'b', 'type': 'component', 'part_number': 'P1', 'document': doc},
                {'id': 'c', 'type': 'component', 'name': '=formula', 'document': doc}]
    box = cq.Workplane('XY').box(10, 20, 30).val()
    return {'version': 1, 'features': features}, {'a': box, 'b': box.translate((40, 0, 0)), 'c': box}


class DrawingBOMTests(unittest.TestCase):
    def test_grouped_parts_and_actual_vertices(self):
        model, pose = fixture()
        result = build_bom(model, pose)
        assert sorted(r['quantity'] for r in result['rows']) == [1, 2]
        assert len(result['anchors']) == 3
        anchors = {a['component_id']: a for a in result['anchors']}
        assert anchors['a']['item'] == anchors['b']['item']
        assert anchors['b']['point_mm'][0] - anchors['a']['point_mm'][0] == 40
        for fid, a in anchors.items():
            assert tuple(a['point_mm']) in [v.Center().toTuple() for v in pose[fid].Vertices()]


    def test_reorder_suppression_and_new_item(self):
        model, pose = fixture()
        first = build_bom(model, pose)
        model['features'].reverse()
        model['features'][0]['suppressed'] = True
        pose.pop('c')
        model['features'].append({'id': 'd', 'type': 'component', 'document': {'version': 1}})
        pose['d'] = pose['a']
        second = build_bom(model, pose, first['item_ledger'])
        assert all(second['item_ledger'][k] == v for k, v in first['item_ledger'].items())
        assert second['item_ledger']['component:d'] > max(first['item_ledger'].values())
        assert 'c' not in {a['component_id'] for a in second['anchors']}
        assert 'component:d' not in first['item_ledger']


    def test_conflict_and_stale_pose_rejected(self):
        model, pose = fixture()
        model['features'][1]['document'] = {'version': 1, 'features': [{'id': 'different'}]}
        with self.assertRaisesRegex(ValueError, 'Conflicting documents'):
            build_bom(model, pose)
        pose.pop('a')
        with self.assertRaisesRegex(ValueError, 'pose'):
            build_bom(model, pose)


    def test_invalid_ledger_and_csv_formula(self):
        model, pose = fixture()
        with self.assertRaisesRegex(ValueError, 'ledger'):
            build_bom(model, pose, {'a': 1, 'b': 1})
        rows = list(csv.reader(io.StringIO(bom_csv(build_bom(model, pose)['rows']))))
        assert rows[0] == ['ITEM', 'PART NUMBER', 'DESCRIPTION', 'QTY']
        assert any(r[2] == "'=formula" for r in rows[1:])

    def test_vertexless_edge_and_face_fallback(self):
        model, pose = fixture()
        class WithoutVertices:
            def __init__(self, shape, edges):
                self.shape, self.edges = shape, edges
            def Vertices(self):
                return []
            def Edges(self):
                return self.shape.Edges() if self.edges else []
            def Faces(self):
                return self.shape.Faces()
        sphere = cq.Workplane('XY').sphere(10).val().translate((40, 20, 30))
        for edges in (True, False):
            pose['b'] = WithoutVertices(sphere, edges)
            first = build_bom(model, pose)
            second = build_bom(model, pose, first['item_ledger'])
            self.assertEqual(first, second)
            p = next(a['point_mm'] for a in first['anchors'] if a['component_id']=='b')
            self.assertAlmostEqual(sum((v-c)**2 for v,c in zip(p,(40,20,30)))**.5,10,places=5)
