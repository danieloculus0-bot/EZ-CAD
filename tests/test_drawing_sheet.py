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


    def test_manual_balloon_placement_keeps_occurrence_anchor_and_item(self):
        import math
        import ezdxf
        from ezcad.drawing_vector_export import drawing_dxf
        self.model['features'][0]['part_number']='P1'
        self.model['features'].append(dict(self.model['features'][0],id='b'))
        self.pose['b']=self.pose['a'].translate((40,0,0))
        original=render_sheet(self.model,self.pose,scale=1)
        result=render_sheet(self.model,self.pose,original['item_ledger'],scale=1,
                            balloon_positions={'b':[5.5,5.5]})
        self.assertEqual(result['csv'],original['csv'])
        self.assertEqual(result['item_ledger'],original['item_ledger'])
        root=ET.fromstring(result['svg'])
        prev=ET.fromstring(original['svg'])
        leader=root.find(".//*[@data-bom-leader='b']")
        before=prev.find(".//*[@data-bom-leader='b']")
        self.assertEqual([leader.get(k) for k in ('x1','y1')],[before.get(k) for k in ('x1','y1')])
        self.assertAlmostEqual(math.hypot(float(leader.get('x2'))-5.5,float(leader.get('y2'))-5.5),.14)
        self.assertEqual(root.find(".//*[@data-bom-label='b']").text,root.find(".//*[@data-bom-label='a']").text)
        self.assertEqual(result['balloon_positions'],{'b':[5.5,5.5]})
        self.assertEqual(root.find(".//*[@data-bom-balloon='b']").get('cx'),'5.5')
        doc=ezdxf.read(io.StringIO(drawing_dxf(result).decode()))
        self.assertTrue(any(abs(e.dxf.center.x-5.5)<1e-8 and abs(e.dxf.center.y-3)<1e-8
                            for e in doc.modelspace().query('CIRCLE[layer=="BOM"]')))
        for invalid in ({'missing':[5,5]},{'b':[float('nan'),5]},{'b':[9,5]},
                        {'a':[5,5],'b':[5,5]}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                render_sheet(self.model,self.pose,scale=1,balloon_positions=invalid)


    def test_view_frames_exact_inverse_at_scale_and_offset(self):
        part=cq.Workplane('XY').box(25.4,12.7,6.35).val().translate((25.4,12.7,6.35))
        for scale in (.5,1):
            result=render_sheet({'version':1,'features':[]},{'part':part},scale=scale,view_offsets={'TOP':[.1,.08]})
            f=result['view_frames']['TOP']
            self.assertEqual(f['scale'],scale)
            self.assertEqual(f['min_in'],[.5,.25])
            self.assertEqual(f['max_in'],[1.5,.75])
            root=ET.fromstring(result['svg'])
            points=[tuple(map(float,p.split(','))) for e in root.findall(".//*[@data-view='TOP']") if e.tag.endswith('polyline') for p in e.get('points').split()]
            recovered=[((x-f['origin'][0])/scale,(f['origin'][1]-y)/scale) for x,y in points]
            self.assertAlmostEqual(min(p[0] for p in recovered),.5,places=5)
            self.assertAlmostEqual(max(p[1] for p in recovered),.75,places=5)


    def test_multiple_auxiliary_views_distinct_labels_scales_and_slots(self):
        part=cq.Workplane('XY').box(25.4,12.7,6.35).val()
        model={'version':1,'features':[]}
        pose={'part':part}
        section=dict(kind='section',label='A',slot=0,scale=1,spec=dict(view='FRONT',offset_in=0))
        detail=dict(kind='detail',label='B',slot=1,scale=1,spec=dict(view='TOP',center_in=[.5,0],radius_in=.2,scale=1))
        result=render_sheet(model,pose,scale=1,auxiliary_views=[section,detail])
        root=ET.fromstring(result['svg'])
        self.assertTrue(root.findall(".//*[@data-view='SECTION A-A']"))
        self.assertTrue(root.findall(".//*[@data-view='DETAIL B']"))
        self.assertEqual(len(root.findall(".//*[@data-cutting-plane='A-A']")),1)
        self.assertEqual(len(root.findall(".//*[@data-detail-callout='B']")),1)
        second=dict(section,label='C',slot=1,scale=.5,spec=dict(view='RIGHT',offset_in=0))
        both=render_sheet(model,pose,scale=1,auxiliary_views=[section,second])
        both_root=ET.fromstring(both['svg'])
        self.assertTrue(both_root.findall(".//*[@data-view='SECTION C-C']"))
        self.assertEqual(len(both_root.findall(".//*[@data-cutting-plane='C-C']")),1)
        self.assertEqual(both['auxiliary_views'][1]['scale'],.5)
        for invalid in ([section,dict(detail,slot=0)],[section,dict(detail,label='A')],[section,detail,second]):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                render_sheet(model,pose,scale=1,auxiliary_views=invalid)
        self.assertAlmostEqual(part.Volume(),25.4*12.7*6.35)
