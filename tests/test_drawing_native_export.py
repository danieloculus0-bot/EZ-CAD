"""End-to-end drawing exports from native parametric parts, without mocks."""
import copy
import csv
import io
import unittest
from xml.etree import ElementTree as ET
from ezcad.drawing_export import execute
from ezcad.drawing_sheet import NS


def model():
    return {'version': 1, 'units': 'in', 'features': [
        dict(id='s', type='sketch', kind='rectangle', x=0, y=0, w=25.4, h=12.7),
        dict(id='e', type='extrude', sketch='s', distance=6.35),
        dict(id='h', type='hole', x=0, y=0, offset=6.35, diameter=4, depth=3,
             hole_kind='plain', head_diameter=4, head_depth=1, included_angle=90),
    ]}


class NativeDrawingExportTests(unittest.TestCase):
    def test_flexible_view_layout_and_dependency_guard(self):
        part=model()
        original=copy.deepcopy(part)
        layout={'base':'FRONT','breaks':[],'visible':['FRONT']}
        options={'scale':1,'view_alignment':layout,'view_offsets':{'FRONT':[3,-2]}}
        def preview(**changes):
            return execute(dict(model=part,format='DRAWING_PREVIEW',drawing=dict(options,**changes)))
        data=preview()
        self.assertEqual(set(data['view_frames']),{'FRONT'})
        self.assertEqual(set(data['placement_frames']),{'TOP','FRONT','RIGHT','ISO'})
        self.assertEqual({r['view'] for r in data['point_targets']},{'FRONT'})
        root=ET.fromstring(data['svg'])
        self.assertEqual({n.get('data-view') for n in root.iter() if n.get('data-edge')},{'FRONT'})
        with self.assertRaisesRegex(ValueError,'dependent dimensions'):
            preview(dimensions=[dict(id='width',axis='X',precision=3,plus=.005,minus=.002)])
        with self.assertRaisesRegex(ValueError,'exceeds usable drawing area'):
            preview(view_offsets={'FRONT':[10,0]})
        restored=preview(view_alignment={'base':'FRONT','breaks':['TOP'],'visible':['FRONT','TOP']},
                         view_offsets={'FRONT':[3,-2],'TOP':[0,0]})
        self.assertEqual(set(restored['view_frames']),{'FRONT','TOP'})
        self.assertEqual(part,original)

    def test_third_angle_view_alignment_and_explicit_break(self):
        part=model()
        original=copy.deepcopy(part)
        layout={'base':'FRONT','breaks':[]}
        options={'scale':1,'view_alignment':layout}
        def preview(**changes):
            return execute(dict(model=part,format='DRAWING_PREVIEW',drawing=dict(options,**changes)))
        base=preview()
        frames=base['view_frames']
        self.assertAlmostEqual(frames['TOP']['origin'][0],frames['FRONT']['origin'][0])
        self.assertAlmostEqual(frames['RIGHT']['origin'][1],frames['FRONT']['origin'][1])
        moved=preview(view_offsets={'FRONT':[.2,.1],'TOP':[.2,0],'RIGHT':[0,.1]})
        self.assertEqual(moved['view_alignment'],layout)
        self.assertAlmostEqual(moved['view_frames']['TOP']['origin'][0],moved['view_frames']['FRONT']['origin'][0])
        self.assertAlmostEqual(moved['view_frames']['RIGHT']['origin'][1],moved['view_frames']['FRONT']['origin'][1])
        with self.assertRaisesRegex(ValueError,'Third-angle view alignment'):
            preview(view_offsets={'TOP':[.2,0]})
        broken=preview(view_alignment={'base':'FRONT','breaks':['TOP']},view_offsets={'TOP':[.2,0]})
        self.assertAlmostEqual(broken['view_frames']['TOP']['origin'][0]-broken['view_frames']['FRONT']['origin'][0],.2)
        self.assertEqual(part,original)

    def test_hole_diagnostics_report_missing_group_members_and_spacing_target(self):
        part=model()
        part['features'][0]['w']=50.8
        part['features'][0]['h']=25.4
        part['features'][-1]['x']=-6.35
        part['features'].append(dict(part['features'][-1],id='h2',x=6.35))
        specs={'callouts':[dict(id='group',feature_id='h',members=['h','missing'],at=[4,1.1],plus=.005,minus=.002)],
               'locations':[dict(id='spacing',feature_id='h',kind='spacing',axis='X',target_id='missing',line_in=2.8,plus=.005,minus=.002),
                            dict(id='baseline',feature_id='missing',kind='baseline',axis='X',datum='min',line_in=2.8)]}
        request=dict(model=part,drawing={'scale':1},diagnose_hole_specs=specs)
        before=copy.deepcopy(request)
        data=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([(i['id'],i['field']) for i in data['hole_reference_issues']],
                         [('group','members:1'),('spacing','target_id'),('baseline','feature_id')])
        self.assertEqual(data['dimensions'],[])
        self.assertEqual(request,before)
        with self.assertRaisesRegex(ValueError,'Hole diagnostics require a preview'):
            execute(dict(request,format='ANSI_A_PDF'))

    def test_preview_export_modes_and_inspection_agree(self):
        part = model()
        original = copy.deepcopy(part)
        opts = {'sheet': 'A', 'scale': 1, 'dimensions': [
            {'id': 'width', 'axis': 'X', 'precision': 3, 'plus': .005, 'minus': .002}
        ]}
        visible_edges = None
        for mode in ('visible', 'hidden', 'wireframe'):
            with self.subTest(mode=mode):
                request = {'model': part, 'drawing': dict(opts, display_mode=mode)}
                preview = execute(dict(request, format='DRAWING_PREVIEW'))
                payload, mime, filename = execute(dict(request, format='ANSI_A_SVG'))
                self.assertEqual(payload, preview['svg'].encode('utf-8'))
                self.assertEqual((mime, filename), ('image/svg+xml', 'drawing-ansi-a.svg'))
                root = ET.fromstring(payload)
                self.assertEqual((root.get('width'), root.get('height')), ('11in', '8.5in'))
                edges = root.findall('{'+NS+'}polyline')
                hidden = [e for e in edges if e.get('data-edge') == 'hidden']
                visible = [e.attrib for e in edges if e.get('data-edge') == 'visible']
                if mode == 'visible':
                    visible_edges = visible
                    self.assertFalse(hidden)
                elif mode == 'hidden':
                    self.assertEqual(visible, visible_edges)
                    self.assertTrue(hidden)
                    self.assertTrue(all(e.get('stroke-dasharray') for e in hidden))
                else:
                    self.assertTrue(edges)
                    self.assertTrue(all(e.get('data-edge') == 'wireframe' for e in edges))
                csv_data, _, _ = execute(dict(request, format='INSPECTION_CSV'))
                row = next(csv.DictReader(io.StringIO(csv_data.decode())))
                self.assertEqual((row['LOWER IN'], row['UPPER IN']), ('0.998', '1.005'))
                self.assertEqual((row['ACTUAL'], row['RESULT']), ('', ''))
                self.assertEqual(part, original)

    def test_scale_errors_are_controlled(self):
        part = model()
        for value in (True, False, '1', [], {}, 0, -1, float('nan'), float('inf')):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'scale'):
                    execute({'model': part, 'format': 'DRAWING_PREVIEW',
                             'drawing': {'scale': value}})

    def test_detail_preview_and_export_preserve_native_model(self):
        part = model()
        original = copy.deepcopy(part)
        detail = dict(view='TOP',center_in=[0,0],radius_in=.15,scale=3)
        request = {'model':part,'drawing':{'sheet':'A','scale':1,'detail':detail}}
        preview = execute(dict(request,format='DRAWING_PREVIEW'))
        payload, _, _ = execute(dict(request,format='ANSI_A_SVG'))
        self.assertEqual(payload,preview['svg'].encode('utf-8'))
        self.assertEqual(preview['detail'],detail)
        root = ET.fromstring(payload)
        callout = root.find(".//*[@data-detail-callout='B']")
        boundary = root.find(".//*[@data-detail-boundary='B']")
        self.assertAlmostEqual(float(callout.get('r')),.15)
        self.assertAlmostEqual(float(boundary.get('r')),.45)
        self.assertFalse(root.findall(".//*[@data-view='ISO']"))
        edges = root.findall(".//*[@data-view='DETAIL B']")
        self.assertTrue(edges)
        cx,cy = float(boundary.get('cx')),float(boundary.get('cy'))
        for edge in edges:
            for point in edge.get('points').split():
                x,y = map(float,point.split(','))
                self.assertLessEqual(((x-cx)**2+(y-cy)**2)**.5,.450002)
        self.assertEqual(part,original)
        with self.assertRaisesRegex(ValueError,'share the fourth view slot'):
            execute(dict(request,format='DRAWING_PREVIEW',
                         drawing=dict(request['drawing'],section={'view':'TOP','offset_in':.125})))
