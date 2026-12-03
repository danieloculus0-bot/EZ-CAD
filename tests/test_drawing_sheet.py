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
        self.assertEqual(result['projection'], 'brep_hidden_line')
        self.assertEqual(result['display_mode'], 'visible')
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

    def test_hidden_modes_and_stable_layout(self):
        # A blind hole is hidden from the underside and side views.
        part = cq.Workplane('XY').box(25.4, 12.7, 6.35).faces('>Z').workplane().hole(4, depth=3).val()
        pose = {'part': part}
        model = {'version': 1, 'features': []}
        results = {mode: render_sheet(model, pose, scale=1, display_mode=mode)
                   for mode in ('visible', 'hidden', 'wireframe')}
        def edges(mode, kind):
            root = ET.fromstring(results[mode]['svg'])
            return [e for e in root.findall('{'+NS+'}polyline') if e.get('data-edge') == kind]
        self.assertFalse(edges('visible', 'hidden'))
        self.assertTrue(edges('hidden', 'hidden'))
        self.assertTrue(all(e.get('stroke-dasharray') for e in edges('hidden', 'hidden')))
        self.assertEqual([e.attrib for e in edges('visible', 'visible')],
                         [e.attrib for e in edges('hidden', 'visible')])
        self.assertTrue(edges('wireframe', 'wireframe'))
        self.assertFalse(edges('wireframe', 'hidden'))
        self.assertEqual(results['wireframe']['projection'], 'sampled_wireframe_reference')
        with self.assertRaisesRegex(ValueError, 'display mode'):
            render_sheet(model, pose, display_mode='invalid')

    def test_section_sheet_indicator_and_paper_pitch(self):
        part = cq.Workplane('XY').box(25.4, 12.7, 6.35).val()
        model = {'version':1,'features':[]}
        pose = {'part':part}
        for view in ('FRONT','RIGHT','TOP'):
            for scale in (.5,1):
                with self.subTest(view=view,scale=scale):
                    spec = {'view':view,'offset_in':0}
                    result = render_sheet(model,pose,scale=scale,section=spec)
                    root = ET.fromstring(result['svg'])
                    self.assertEqual(result['section'],spec)
                    self.assertEqual({e.get('data-view') for e in root.findall('{'+NS+'}polyline')},
                                     {'TOP','FRONT','RIGHT','SECTION A-A'})
                    self.assertEqual(len(root.findall(".//*[@data-cutting-plane='A-A']")),1)
                    self.assertEqual(len(root.findall(".//*[@data-cutting-arrowhead='A-A']")),2)
                    hatch = root.findall(".//*[@data-section-hatch='A-A']")
                    self.assertGreaterEqual(len(hatch),2)
                    offsets = sorted(set(round((float(e.get('x1'))+float(e.get('y1')))/2**.5,6) for e in hatch))
                    self.assertAlmostEqual(offsets[1]-offsets[0],.10,places=5)
                    self.assertEqual(part.Volume(),pose['part'].Volume())
        with self.assertRaisesRegex(ValueError,'does not cross'):
            render_sheet(model,pose,section={'view':'TOP','offset_in':20})
        for spec in ({'view':'ISO','offset_in':0},{'view':'FRONT','offset_in':True},{'view':'TOP','offset_in':float('nan')}):
            with self.assertRaises(ValueError):
                render_sheet(model,pose,section=spec)

    def test_break_view_native_solid_and_true_reference(self):
        part = cq.Workplane('XY').box(254,12.7,6.35).val()
        model = {'version':1,'features':[]}
        pose = {'part':part}
        spec = {'view':'TOP','start_in':-4,'end_in':4,'scale':1}
        result = render_sheet(model,pose,scale=.2,break_view=spec)
        root = ET.fromstring(result['svg'])
        self.assertEqual(result['break_view'],spec)
        self.assertEqual(len(root.findall(".//*[@data-break-mark='true']")),2)
        self.assertEqual(root.find(".//*[@data-break-full='true']").text,'10.000 in FULL (REF)')
        self.assertFalse(root.findall(".//*[@data-view='ISO']"))
        edges = root.findall(".//*[@data-view='BREAK']")
        self.assertTrue(edges)
        points = [tuple(map(float,p.split(','))) for e in edges for p in e.get('points').split()]
        self.assertAlmostEqual(max(p[0] for p in points)-min(p[0] for p in points),2.16,places=5)
        self.assertAlmostEqual(max(p[1] for p in points)-min(p[1] for p in points),.5,places=5)
        self.assertAlmostEqual(part.Volume(),254*12.7*6.35)
        with self.assertRaisesRegex(ValueError,'share the fourth view slot'):
            render_sheet(model,pose,scale=.2,break_view=spec,section={'view':'TOP','offset_in':0})
