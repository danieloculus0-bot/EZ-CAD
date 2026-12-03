import itertools
import unittest
import cadquery as cq
from ezcad.drawing_bom import build_bom, bom_csv


class BOMDeterminismTests(unittest.TestCase):
    def setUp(self):
        doc = {'version': 1, 'features': []}
        self.features = [dict(id='b', type='component', document=doc, part_number='P1', name='Right bracket'),
                         dict(id='a', type='component', document=doc, part_number='P1', name='Left bracket'),
                         dict(id='c', type='component', document=doc, name='Spacer')]
        solid = cq.Workplane('XY').box(10, 20, 30).val()
        self.pose = {f['id']: solid.translate((40*i, 0, 0)) for i, f in enumerate(self.features)}

    def test_reorder_is_byte_stable(self):
        model = {'version': 1, 'features': self.features}
        first = build_bom(model, self.pose)
        for order in itertools.permutations(self.features):
            actual = build_bom(dict(model, features=list(order)), self.pose, first['item_ledger'])
            self.assertEqual(first, actual)
            self.assertEqual(bom_csv(first['rows']), bom_csv(actual['rows']))
        grouped = next(row for row in first['rows'] if row['part_number'] == 'P1')
        self.assertEqual(grouped['description'], 'Left bracket')
        self.assertEqual(grouped['quantity'], 2)

    def test_malformed_ledgers_are_rejected_not_silently_rewritten(self):
        model = {'version': 1, 'features': self.features}
        for ledger in ([], False, '', 0, [('part:P1', 42)], {'': 1}, {'part:P1': True}):
            with self.subTest(ledger=ledger):
                with self.assertRaisesRegex(ValueError, 'Invalid drawing item ledger'):
                    build_bom(model, self.pose, ledger)
        prior = {'part:P1': 42, 'component:deleted': 50}
        result = build_bom(model, self.pose, prior, include_anchors=False)
        self.assertEqual(result['item_ledger'], dict(prior, **{'component:c': 51}))
        self.assertEqual(prior, {'part:P1': 42, 'component:deleted': 50})
        self.assertEqual(result['anchors'], [])
