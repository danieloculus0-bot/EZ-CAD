import unittest
from unittest.mock import patch
from ezcad import makehuman_reference as h

class MakeHumanReference(unittest.TestCase):
    def test_pinned_metadata(self):
        self.assertEqual(len(h.SHA256),64)
        self.assertEqual(len(h.BLOB),40)
        self.assertEqual(len(h.MAPPING),12)
        self.assertIn(h.REVISION,h.URL)
        with self.assertRaisesRegex(ValueError,'topology'):
            h.parse('v 0 0 0\n')

    def test_missing_asset_not_downloaded_implicitly(self):
        with patch('ezcad.human_runtime.verified',return_value=None):
            with self.assertRaisesRegex(ValueError,'Install'):
                h.load()
