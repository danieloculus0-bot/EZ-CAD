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
    def test_associative_section_follows_native_hole_center(self):
        part=model()
        preview=execute(dict(model=part,format='DRAWING_PREVIEW',drawing={'scale':1}))
        target=next(t for t in preview['point_targets'] if t.get('feature_id')=='h' and t['kind']=='circle_center')
        ref={k:target[k] for k in ('feature_id','role','t')}
        spec={'view':'FRONT','offset_in':0,'source_reference':ref}
        opts={'scale':1,'section':spec}
        def render():
            return execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        before=render()
        self.assertAlmostEqual(before['section']['offset_in'],0)
        self.assertEqual(before['section']['source_reference'],ref)
        part['features'][-1]['y']=2.54
        after=render()
        self.assertAlmostEqual(after['section']['offset_in'],.1,places=7)
        self.assertEqual(after['section']['source_reference'],ref)
        self.assertEqual(spec['offset_in'],0)
        root=ET.fromstring(after['svg'])
        line=root.find(".//*[@data-cutting-plane='A-A']")
        expected_y=after['view_frames']['TOP']['origin'][1]-.1
        self.assertAlmostEqual(float(line.get('y1')),expected_y,places=7)
        self.assertTrue(root.findall(".//*[@data-section-hatch='A-A']"))
        part['features'][-1]['id']='new-hole'
        with self.assertRaisesRegex(ValueError,'Stale section source reference'):
            render()
        fixed=execute(dict(model=part,format='DRAWING_PREVIEW',drawing={'scale':1,'section':{'view':'FRONT','offset_in':0}}))
        self.assertEqual(fixed['section'],{'view':'FRONT','offset_in':0})

    def test_associative_section_reuses_native_prism_witness(self):
        part=model();part['features']=part['features'][:2]
        preview=execute(dict(model=part,format='DRAWING_PREVIEW',drawing={'scale':1}))
        target=next(t for t in preview['point_targets'] if t['view']=='TOP'
                    and t['kind']=='midpoint' and t.get('native_edge',{}).get('role')==['min','mid'])
        ref={'native_edge':target['native_edge'],'t':target['t']}
        spec={'view':'FRONT','offset_in':0,'source_reference':ref}
        part['features'][0]['y']=2.54
        after=execute(dict(model=part,format='DRAWING_PREVIEW',drawing={'scale':1,'section':spec}))
        self.assertAlmostEqual(after['section']['offset_in'],.1,places=7)
        self.assertEqual(after['section']['source_reference'],ref)

    def test_first_angle_projection_order_and_unmodified_model_geometry(self):
        part=model()
        original=copy.deepcopy(part)
        def preview(layout):
            return execute({'model':part,'format':'DRAWING_PREVIEW','drawing':{'scale':1,'display_mode':'hidden','view_alignment':layout}})
        third=preview(None)
        first=preview({'base':'FRONT','breaks':[],'angle':'first'})
        self.assertEqual(third['projection_angle'],'third')
        self.assertEqual(first['projection_angle'],'first')
        for result in (third,first):
            frames=result['view_frames'];a,b,c=(frames[v] for v in ('FRONT','TOP','RIGHT'))
            self.assertAlmostEqual(a['origin'][0],b['origin'][0],places=6)
            self.assertAlmostEqual(a['origin'][1],c['origin'][1],places=6)
            sign=1 if result['projection_angle']=='first' else -1
            self.assertGreater(sign*(b['center'][1]-a['center'][1]),0)
            self.assertGreater(sign*(a['center'][0]-c['center'][0]),0)
            root=ET.fromstring(result['svg'])
            self.assertIsNotNone(root.find(".//*[@data-projection-standard='"+result['projection_angle']+"']"))
        for v in ('TOP','FRONT','RIGHT'):
            for key in ('min_in','max_in'):
                self.assertEqual(first['view_frames'][v][key],third['view_frames'][v][key])
        self.assertEqual(part,original)
        with self.assertRaisesRegex(ValueError,'Projection angle'):
            preview({'base':'FRONT','breaks':[],'angle':'invalid'})

    def test_native_ellipse_dxf_trim_and_orientation(self):
        import math
        import cadquery as cq
        import ezdxf
        from ezcad.drawing_projection import project_edges, conic_attributes
        from ezcad.drawing_vector_export import drawing_dxf
        shape=cq.Solid.makeCylinder(6.35,38.1)
        basis=((0,1,0),(-2**-.5,0,2**-.5))
        paths=project_edges([shape],basis)
        curves=[(kind,curve) for kind,items in paths.items() for curve in items if hasattr(curve,'ellipse')]
        self.assertTrue(curves)
        self.assertTrue(any(k=='hidden' for k,_ in curves))
        xy=lambda p:(4+p[0]/25.4,3-p[1]/25.4)
        root=ET.Element('{'+NS+'}svg')
        for kind,curve in curves:
            attrs={k.replace('_','-'):v for k,v in conic_attributes(curve,xy).items()}
            ET.SubElement(root,'{'+NS+'}polyline',{'points':' '.join(','.join(map(str,xy(p))) for p in curve),'data-edge':kind,**attrs})
        raw=drawing_dxf({'svg':ET.tostring(root,encoding='unicode'),'sheet':'A'})
        doc=ezdxf.read(io.StringIO(raw.decode('utf-8')))
        entities=list(doc.modelspace())
        self.assertEqual(len(entities),len(curves))
        for e,(kind,curve) in zip(entities,curves):
            self.assertEqual(e.dxftype(),'ELLIPSE')
            self.assertEqual(e.dxf.layer,kind.upper())
            self.assertAlmostEqual(e.dxf.major_axis.magnitude,.25,places=9)
            self.assertAlmostEqual(e.dxf.ratio,2**-.5,places=9)
            center,major,ratio,witnesses,full=curve.ellipse
            from ezdxf.math import Vec3
            construction=e.construction_tool()
            # Both endpoints and midpoint lie on the exported trimmed arc;
            # reflection from SVG to DXF must not select the complementary arc.
            params=list(construction.params(257))
            verts=list(construction.vertices(params))
            for point in witnesses:
                x,y=xy(point)
                self.assertLess(min(v.distance(Vec3(x,8.5-y)) for v in verts),.004)
        self.assertEqual(doc.units,1)

    def test_exact_circular_dxf_entities_preserve_radius_and_arc_direction(self):
        import math
        import ezdxf
        from ezcad.drawing_projection import ProjectedCircle, ProjectedSemicircle, conic_attributes
        from ezcad.drawing_vector_export import drawing_dxf
        # Analytic geometry with deliberately sparse display samples. The DXF
        # must use the exact radius and witnesses, not fit the polyline.
        center=(0.,0.)
        circle=ProjectedCircle([(3.,0.),(0.,3.),(-3.,0.),(0.,-3.),(3.,0.)],center,3.)
        arc=ProjectedSemicircle([(2.,0.),(0.,2.),(-2.,0.)],center,(0.,2.))
        xy=lambda p:(4+p[0]*.1,3-p[1]*.1)
        root=ET.Element('{'+NS+'}svg')
        for curve in (circle,arc):
            attrs={k.replace('_','-'):v for k,v in conic_attributes(curve,xy).items()}
            ET.SubElement(root,'{'+NS+'}polyline',{'points':' '.join(','.join(map(str,xy(p))) for p in curve),'data-edge':'visible',**attrs})
        raw=drawing_dxf({'svg':ET.tostring(root,encoding='unicode'),'sheet':'A'})
        doc=ezdxf.read(io.StringIO(raw.decode('utf-8')))
        entities=list(doc.modelspace())
        self.assertEqual([e.dxftype() for e in entities],['CIRCLE','ARC'])
        c,a=entities
        self.assertAlmostEqual(c.dxf.radius,.3,places=10)
        self.assertAlmostEqual(a.dxf.radius,.2,places=10)
        self.assertAlmostEqual(a.dxf.center.x,4,places=10)
        self.assertAlmostEqual(a.dxf.center.y,5.5,places=10)
        self.assertAlmostEqual((a.dxf.end_angle-a.dxf.start_angle)%360,180,places=8)
        mid=math.radians(a.dxf.start_angle+90)
        self.assertGreater(math.sin(mid),.999999)
        self.assertEqual(doc.units,1)
        # End-to-end native bore export must retain a true circle too.
        payload,_,_=execute({'model':model(),'format':'ANSI_A_DXF','drawing':{'scale':1}})
        doc=ezdxf.read(io.StringIO(payload.decode('utf-8')))
        self.assertTrue(any(abs(e.dxf.radius-2/25.4)<1e-8 and e.dxf.layer=='VISIBLE'
                            for e in doc.modelspace().query('CIRCLE')))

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
