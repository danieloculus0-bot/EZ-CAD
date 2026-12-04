import base64
import copy
import io
import unittest
from xml.etree import ElementTree as ET
from PIL import Image
from ezcad.drawing_title_block import NS, default_block, normalize, render

class TitleBlockTests(unittest.TestCase):
    def root(self):
        return ET.Element('{'+NS+'}svg')

    def test_default_and_exact_grid_resize(self):
        block = default_block('Synthetic part', 'A')
        block['rows'][0]['cells'][0]['weight'] = 3
        block['rows'][0]['height'] = .4
        root = self.root()
        actual = render(root, block, 10.5, 8.25, scale=.5, sheet='A')
        cells = root.findall('.//{'+NS+'}rect')
        self.assertAlmostEqual(float(cells[0].get('width')), 10.5*3/11)
        self.assertAlmostEqual(float(cells[0].get('height')), .4)
        self.assertAlmostEqual(float(cells[0].get('y')), 8.25-.71)
        # Reductions read 1:2 per drafting convention, not 0.5:1.
        self.assertEqual(actual['rows'][1]['cells'][2]['text'], '1:2')
        self.assertIn('Synthetic part', ET.tostring(root,encoding='unicode'))

    def test_suppress_without_destroying_template(self):
        block = default_block()
        block['visible'] = False
        before = copy.deepcopy(block)
        root = self.root()
        actual = render(root, block, 10.5, 8.25)
        self.assertEqual(len(root), 0)
        self.assertEqual(block, before)
        actual['visible'] = True
        render(root, actual, 10.5, 8.25)
        self.assertEqual(len(root), 1)

    def test_logo_roundtrip_and_unsafe_input(self):
        stream = io.BytesIO()
        Image.new('RGB',(16,8),'white').save(stream,format='PNG')
        block = default_block()
        block['logo'] = 'data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode()
        root = self.root()
        render(root, block, 10.5, 8.25)
        self.assertEqual(root.find('.//{'+NS+'}image').get('href'), block['logo'])
        for value in ('https://example.com/logo.png','data:image/svg+xml;base64,AAAA','data:image/png;base64,AAAA'):
            block['logo'] = value
            with self.assertRaises(ValueError):
                normalize(block, 10.5)

    def test_layout_budget_and_escaping(self):
        block = default_block('<test & label>')
        root = self.root()
        render(root, block, 10.5, 8.25)
        data = ET.tostring(root,encoding='unicode')
        self.assertIn('&lt;test &amp; label&gt;', data)
        ET.fromstring(data)
        block['rows'][0]['height'] = 1.1
        with self.assertRaises(ValueError):
            normalize(block, 10.5)
        block['rows'][0]['height'] = .34
        block['rows'][0]['cells'][0]['weight'] = .001
        with self.assertRaises(ValueError):
            normalize(block, 10.5)
