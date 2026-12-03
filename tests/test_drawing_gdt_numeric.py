import unittest
from xml.etree import ElementTree as ET
from ezcad.drawing_gdt import render_annotations, normalize_annotations
from ezcad.drawing_inspection import inspection_csv


class GDTNumericRegression(unittest.TestCase):
    def test_signed_zero_matches_inspection_export(self):
        item = dict(id='g1', kind='frame', at=[1, 1], characteristic='position',
                    tolerance=-0.0, modifier='M', diameter=True)
        root = ET.Element('svg')
        normalized = render_annotations(root, [item], 11, 8.5)
        svg = ET.tostring(root, encoding='unicode')
        self.assertIn('>0.000<', svg)
        self.assertNotIn('-0.000', svg)
        self.assertIn('DIAMETER 0.000 M', inspection_csv([], normalized))

    def test_unhashable_characteristic_rejected(self):
        for value in ([], {}, None, 42):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'Unsupported geometric characteristic'):
                    normalize_annotations([dict(id='g1', kind='frame', at=[1, 1],
                                                characteristic=value, tolerance=.01)])
