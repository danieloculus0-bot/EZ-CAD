import unittest
from xml.etree import ElementTree as ET

import cadquery as cq
from ezcad.drawing_dimensions import resolve_dimensions
from ezcad.drawing_dimension_graphics import render_dimensions, NS


class DimensionNotationTests(unittest.TestCase):
    def setUp(self):
        self.pose = {'part': cq.Workplane('XY').box(25.4, 12.7, 6.35).val()}
        self.slots = {'TOP': (1, 1, 4, 3), 'RIGHT': (6, 4, 3, 3)}
        self.transforms = {key: lambda p: (3+p[0]/25.4, 2-p[1]/25.4)
                           for key in self.slots}

    def render(self, spec):
        root = ET.Element('{'+NS+'}svg')
        result = render_dimensions(root, self.pose, [spec], self.transforms, self.slots)
        return root, result[0]

    def test_stacked_tolerance_is_separate_svg_text(self):
        root, result = self.render({'id':'d','axis':'X','notation':'stacked','plus':.005,'minus':.002})
        group = root.find('.//{'+NS+'}g[@data-notation="stacked"]')
        texts = group.findall('{'+NS+'}text')
        self.assertEqual([e.text for e in texts], ['1.000','+0.005','-0.002'])
        self.assertLess(float(texts[1].get('y')), float(texts[2].get('y')))
        self.assertAlmostEqual(result['nominal_in'], 1)

    def test_limits_vertical_and_regenerate(self):
        spec = {'id':'d','axis':'Z','notation':'limits','plus':.005,'minus':.002}
        root, result = self.render(spec)
        group = root.find('.//{'+NS+'}g[@data-notation="limits"]')
        self.assertIn('rotate(-90)', group.get('transform'))
        self.assertEqual([e.text for e in group.findall('{'+NS+'}text')], ['0.255','0.248'])
        self.pose['part'] = cq.Workplane('XY').box(25.4,12.7,12.7).val()
        self.assertEqual(resolve_dimensions(self.pose,[spec])[0]['upper_text'],'0.505')

    def test_basic_is_boxed_and_has_no_direct_tolerance(self):
        root, result = self.render({'id':'d','axis':'X','notation':'basic'})
        group = root.find('.//{'+NS+'}g[@data-notation="basic"]')
        self.assertIsNotNone(group.find('{'+NS+'}rect'))
        self.assertEqual(group.find('{'+NS+'}text').text,'1.000')
        for spec in ({'notation':'basic','plus':.005}, {'notation':'stacked'}, {'notation':'limits'}, {'notation':'bad'}):
            with self.assertRaises(ValueError):
                resolve_dimensions(self.pose,[dict(spec,id='d',axis='X')])

    def test_symmetric_inline_unchanged(self):
        root, _ = self.render({'id':'d','axis':'X','plus':.003,'minus':.003})
        self.assertEqual(root.find('.//{'+NS+'}text').text,'1.000 ±0.003')
