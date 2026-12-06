"""Regression tests for explicit native file document types."""
import unittest
from ezcad.kernel import preview, rebuild

def document(kind=None, features=None):
    model = {'version': 1, 'units': 'in', 'features': features or []}
    if kind is not None:
        model['document_kind'] = kind
    return model

class NativeDocumentKindTests(unittest.TestCase):
    def test_empty_native_and_legacy_documents(self):
        for kind in (None, 'part', 'assembly'):
            with self.subTest(kind=kind):
                self.assertIsNone(rebuild(document(kind)))
                self.assertIsNone(preview(document(kind))['properties'])

    def test_cross_kind_features_rejected(self):
        for fn in (preview, rebuild):
            with self.subTest(fn=fn.__name__):
                with self.assertRaisesRegex(ValueError, 'New Assembly'):
                    fn(document('part', [{'type': 'component', 'id': 'occ'}]))
                with self.assertRaisesRegex(ValueError, 'separate Part'):
                    fn(document('assembly', [{'type': 'sketch', 'id': 's'}]))
                with self.assertRaisesRegex(ValueError, 'Unknown native document type'):
                    fn(document('drawing'))

    def test_legacy_and_typed_parts_rebuild_identically(self):
        features = [
            {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'x': 0, 'y': 0, 'w': 50.8, 'h': 25.4},
            {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': 12.7},
        ]
        legacy = rebuild(document(features=features))
        typed = rebuild(document('part', features))
        self.assertAlmostEqual(legacy.Volume(), 25.4**3, places=5)
        self.assertAlmostEqual(typed.Volume(), legacy.Volume(), places=5)

class LinkedOccurrenceTests(unittest.TestCase):
    def source(self, depth=12.7):
        source = document('part', [
            {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'x': 0, 'y': 0, 'w': 50.8, 'h': 25.4},
            {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': depth},
        ])
        source['document_id'] = 'a' * 32
        return source

    def assembly(self, source):
        return document('assembly', [
            {'id': 'a', 'type': 'component', 'document': source,
             'source_link': {'document_id': 'a' * 32, 'filename': 'plate.EZpt'},
             'grounded': True, 'tx': 0},
            {'id': 'b', 'type': 'component', 'document': source,
             'source_link': {'document_id': 'a' * 32, 'filename': 'plate.EZpt'},
             'grounded': False, 'tx': 101.6},
        ])

    def test_occurrences_keep_distinct_placements_after_source_change(self):
        from ezcad.motion import Assembly
        original = self.assembly(self.source())
        revised = self.assembly(self.source(25.4))
        a, b = Assembly(original, rebuild), Assembly(revised, rebuild)
        self.assertEqual(list(a.parts), list(b.parts))
        self.assertAlmostEqual(b.compound().Volume(), 2 * a.compound().Volume(), places=5)
        self.assertAlmostEqual(b.pose()['b'].Center().x - b.pose()['a'].Center().x, 101.6, places=5)

    def test_occurrence_display_mesh_uses_exact_placement(self):
        model = self.assembly(self.source())
        original = preview(model)
        self.assertEqual([p['component'] for p in original['occurrence_meshes']], ['a', 'b'])
        model['features'][1].update(tx=127.0, ty=12.7, tz=-6.35)
        moved = preview(model)
        a, b = original['occurrence_meshes']
        ma, mb = moved['occurrence_meshes']
        self.assertEqual(a, ma)
        self.assertAlmostEqual(moved['properties']['volume'], original['properties']['volume'], places=5)
        self.assertEqual(b['triangles'], mb['triangles'])
        self.assertEqual(len(b['vertices']), len(mb['vertices']))
        for v, w in zip(b['vertices'], mb['vertices']):
            for i, delta in enumerate((25.4, 12.7, -6.35)):
                self.assertAlmostEqual(w[i] - v[i], delta, places=5)

    def test_single_occurrence_remains_selectable(self):
        model = self.assembly(self.source())
        model['features'].pop()
        meshes = preview(model)['occurrence_meshes']
        self.assertEqual(len(meshes), 1)
        self.assertEqual(meshes[0]['component'], 'a')
        self.assertTrue(meshes[0]['triangles'])

    def test_wrong_cached_source_identity_is_rejected(self):
        source = self.source()
        source['document_id'] = 'b' * 32
        with self.assertRaisesRegex(ValueError, 'Linked source identity'):
            rebuild(self.assembly(source))

    def test_grounded_child_cannot_be_a_moving_joint(self):
        model = self.assembly(self.source())
        child = model['features'][1]
        child.update(grounded=True, parent='a', joint={'kind':'slider'})
        with self.assertRaisesRegex(ValueError, 'Grounded occurrences'):
            rebuild(model)

if __name__ == '__main__':
    unittest.main()
