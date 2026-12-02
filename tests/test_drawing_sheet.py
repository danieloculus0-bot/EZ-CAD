import unittest
import csv
import io
from xml.etree import ElementTree as ET
import cadquery as cq
from ezcad.drawing_sheet import render_sheet, NS


class DrawingSheetTests(unittest.TestCase):
    def setUp(self):
        self.model = {'version': 1, 'features': [
            {'id': 'a', 'type': 'component', 'name': 'Plate & bracket',
             'document': {'version': 1, 'features': []}}]}
        self.pose = {'a': cq.Workplane('XY').box(25.4, 12.7, 6.35).val()}

    def test_physical_scale_and_export(self):
        result = render_sheet(self.model, self.pose, scale=1, revision='A')
        root = ET.fromstring(result['svg'])
        self.assertEqual((root.get('width'), root.get('height')), ('11in', '8.5in'))
        lines = root.findall('{'+NS+'}polyline')
        self.assertEqual({e.get('data-view') for e in lines}, {'TOP','FRONT','RIGHT','ISO'})
        points = [tuple(map(float,p.split(','))) for e in lines
                  if e.get('data-view') == 'FRONT' for p in e.get('points').split()]
        self.assertAlmostEqual(max(p[0] for p in points)-min(p[0] for p in points), 1)
        self.assertAlmostEqual(max(p[1] for p in points)-min(p[1] for p in points), .25)
        rows = list(csv.reader(io.StringIO(result['csv'])))
        self.assertEqual(rows[1], ['1','','Plate & bracket','1'])
        self.assertEqual(result['projection'], 'sampled_wireframe_reference')
        self.assertEqual(len(root.findall('{'+NS+'}circle')), 1)
        b = ET.fromstring(render_sheet(self.model,self.pose,scale=1,sheet='B')['svg'])
        self.assertEqual((b.get('width'),b.get('height')),('17in','11in'))

    def test_regenerate_after_geometry_change(self):
        first = render_sheet(self.model, self.pose, scale=1)
        self.pose['a'] = cq.Workplane('XY').box(50.8,12.7,6.35).val()
        second = render_sheet(self.model, self.pose, first['item_ledger'], scale=1)
        self.assertEqual(first['item_ledger'], second['item_ledger'])
        self.assertNotEqual(first['svg'], second['svg'])
        self.assertIn('2.000 x 0.250 in (REF)', second['svg'])

    def test_reject_impossible_scale(self):
        with self.assertRaisesRegex(ValueError, 'scale'):
            render_sheet(self.model, self.pose, scale=1000)
