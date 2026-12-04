"""Synthetic CAD export regression; not neural inference evidence."""
import json
import tempfile
import unittest
from pathlib import Path

import trimesh
from tools.accept_cad_import import accept, roundtrip, sha


class CadImportReceipt(unittest.TestCase):
    def test_synthetic_closed_mesh_roundtrip(self):
        raw = trimesh.creation.box(extents=[2, 3, 4]).export(file_type='glb')
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'out.stl'
            result = roundtrip(raw, sha(raw), dest)
            self.assertTrue(result['passed'])
            self.assertEqual(result['components'], 1)
            self.assertEqual(result['stl_sha256'], sha(dest.read_bytes()))
            self.assertFalse(result['independent_likeness_validated'])
            with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                roundtrip(raw, '0' * 64, dest)

    def test_synthetic_receipt_cannot_claim_real_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / 'receipt.json').write_text(json.dumps({'actual_neural_inference': False}))
            with self.assertRaisesRegex(ValueError, 'Missing real inference receipt'):
                accept(d)
            self.assertFalse((d / 'cad-import-receipt.json').exists())


if __name__ == '__main__':
    unittest.main()
