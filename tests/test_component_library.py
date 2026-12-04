import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ezcad import component_library as lib
from ezcad.hardware import available_catalog

class ComponentLibraryTests(unittest.TestCase):
    def test_explicit_install_remove_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ',{'EZCAD_LIBRARY_DIR':tmp}):
            ident='imperial-demo-v1'
            pack=Path(__file__).resolve().parents[1]/'component-packs'/(ident+'.json')
            data=pack.read_bytes()
            self.assertEqual(len(available_catalog()['entries']),4)
            self.assertEqual(lib.status()['packs'][0]['state'],'available')
            with patch.object(lib,'fetch_pack',return_value=data) as fetch:
                lib.install(ident);fetch.assert_called_once_with(ident)
            self.assertEqual(lib.status()['packs'][0]['state'],'installed')
            self.assertEqual(len(available_catalog()['entries']),6)
            with patch.object(lib,'fetch_pack',return_value=b'bad'):
                with self.assertRaisesRegex(ValueError,'integrity'):
                    lib.install(ident)
            self.assertEqual(lib.path_for(ident).read_bytes(),data)
            lib.path_for(ident).write_bytes(b'bad')
            self.assertEqual(lib.status()['packs'][0]['state'],'invalid')
            self.assertEqual(len(available_catalog()['entries']),4)
            lib.remove(ident)
            self.assertEqual(lib.status()['packs'][0]['state'],'available')
            with self.assertRaisesRegex(ValueError,'Unknown'):
                lib.install('../outside')
