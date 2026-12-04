import csv
import io
import unittest
from unittest.mock import patch

from ezcad.drawing_bom import build_bom
from ezcad.drawing_export import execute


class BOMExportCapacityTests(unittest.TestCase):
    def test_large_assembly_export_without_sheet_or_anchor_sampling(self):
        features = [
            {'id': str(i), 'type': 'component', 'document': {'version': 1},
             'joint': {'kind': 'fixed'}} for i in range(25)
        ]
        model = {'version': 1, 'features': features}
        pose = {f['id']: object() for f in features}
        prior = {'component:0': 40}
        with patch('ezcad.drawing_export.assembly_sheet', side_effect=AssertionError('sheet rendered')), \
             patch('ezcad.drawing_export.assembly_bom',
                   side_effect=lambda m, p, **kw: build_bom(m, pose, p, **kw)):
            payload, mime, name = execute({'format': 'BOM_CSV', 'model': model,
                                           'drawing': {'item_ledger': prior}})
        rows = list(csv.DictReader(io.StringIO(payload.decode())))
        self.assertEqual(len(rows), 25)
        self.assertEqual(rows[0]['ITEM'], '40')
        self.assertEqual(sum(int(r['QTY']) for r in rows), 25)
        self.assertEqual(prior, {'component:0': 40})
        self.assertEqual(name, 'assembly-bom.csv')
        self.assertTrue(mime.startswith('text/csv'))

    def test_anchorless_mode_still_rejects_stale_pose(self):
        model = {'version': 1, 'features': [
            {'id': 'a', 'type': 'component', 'document': {'version': 1}}]}
        with self.assertRaisesRegex(ValueError, 'pose'):
            build_bom(model, {}, include_anchors=False)
        result = build_bom(model, {'a': object()}, include_anchors=False)
        self.assertEqual(result['anchors'], [])
        self.assertEqual(result['rows'][0]['quantity'], 1)
