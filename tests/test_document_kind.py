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

if __name__ == '__main__':
    unittest.main()
