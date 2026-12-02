import unittest
from unittest.mock import patch
from ezcad.drawing_export import execute

class DrawingExportTests(unittest.TestCase):
    @patch('ezcad.drawing_export.assembly_sheet')
    def test_formats(self, render):
        render.return_value = {'svg':'<svg/>','csv':'ITEM,QTY','item_ledger':{'a':1}}
        data = {'model':{}, 'drawing':{'item_ledger':{'a':1},'scale':.5}}
        self.assertEqual(execute(dict(data,format='ANSI_B_SVG'))[0], b'<svg/>')
        self.assertEqual(execute(dict(data,format='BOM_CSV'))[0], b'ITEM,QTY')
        self.assertEqual(execute(dict(data,format='DRAWING_PREVIEW'))['item_ledger'], {'a':1})
        render.assert_called_with({},prior_items={'a':1},scale=.5)

    def test_invalid(self):
        for data in ({'format':'DWG'}, {'format':'BOM_CSV','drawing':{'path':'x'}}):
            with self.assertRaises(ValueError):
                execute(data)
