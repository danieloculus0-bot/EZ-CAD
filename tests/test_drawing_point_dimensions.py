import copy
import unittest
from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows
from test_drawing_native_export import model


class PointDimensionsTests(unittest.TestCase):
    def test_endpoint_midpoint_physical_length_and_stale_reference(self):
        m=model()
        request={'model':m,'drawing':{'scale':1}}
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        refs=[r for r in result['point_targets'] if r['view']=='TOP']
        endpoint=next(r for r in refs if r['t']==0 and abs(r['edge'][1][0]-r['edge'][0][0]-25.4)<1e-6)
        mid=next(r for r in refs if r['edge']==endpoint['edge'] and r['t']==.5)
        ref=lambda r:{k:r[k] for k in ('edge','t')}
        request['drawing']['point_dimensions']=[dict(id='p',view='TOP',first=ref(endpoint),second=ref(mid),
            direction='aligned',at=[3,2.8],plus=.005,minus=.002)]
        before=copy.deepcopy(request)
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        d=result['dimensions'][0]
        self.assertEqual((d['nominal_text'],d['lower_text'],d['upper_text']),('0.500','0.498','0.505'))
        self.assertEqual(native_rows(result)[0][0]['type'],'LINEAR')
        self.assertNotIn('point_targets',result['svg'])
        self.assertEqual(request,before)
        # Editing notation must not change the exact reference or inspection limits.
        from xml.etree import ElementTree as ET
        request['drawing']['point_dimensions'][0]['notation']='stacked'
        stacked=execute(dict(request,format='DRAWING_PREVIEW'))
        node=ET.fromstring(stacked['svg']).find(".//*[@data-notation='stacked']")
        self.assertIsNotNone(node)
        self.assertEqual([t.text for t in node],['0.500','+0.005','-0.002'])
        self.assertEqual(stacked['dimensions'][0]['notation'],'stacked')
        row=native_rows(stacked)[0][0]
        self.assertEqual((row['nominal'],row['lsl'],row['usl']),(.5,.498,.505))
        self.assertEqual(row['metadata']['notation'],'stacked')
        request['drawing']['point_dimensions'][0]['notation']='inline'
        m['features'][0]['w']=30
        with self.assertRaisesRegex(ValueError,'Stale projected edge'):
            execute(dict(request,format='DRAWING_PREVIEW'))


    def test_native_prism_edge_points_follow_width_and_depth_revisions(self):
        part=model()
        part['features']=part['features'][:2]
        request={'model':part,'drawing':{'scale':1}}
        preview=execute(dict(request,format='DRAWING_PREVIEW'))
        def edge(view,role):
            return next(r['native_edge'] for r in preview['point_targets']
                        if r['view']==view and r.get('native_edge',{}).get('role')==role)
        def spec(ident,view,identity,direction,at):
            return dict(id=ident,view=view,direction=direction,at=at,plus=.005,minus=.002,
                        first=dict(native_edge=identity,t=0),second=dict(native_edge=identity,t=1))
        request['drawing']['point_dimensions']=[
            spec('width','TOP',edge('TOP',['mid','min']),'horizontal',[3,2.8]),
            spec('depth','FRONT',edge('FRONT',['min','mid']),'vertical',[1,4.8])]
        saved=copy.deepcopy(request['drawing'])
        before=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in before['dimensions']],['1.000','0.250'])
        part['features'][0]['w']=38.1
        part['features'][1]['distance']=12.7
        after=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in after['dimensions']],['1.500','0.500'])
        self.assertEqual(request['drawing'],saved)
        rows,_=native_rows(after)
        self.assertEqual([(r['nominal'],r['lsl'],r['usl']) for r in rows],
                         [(1.5,1.498,1.505),(.5,.498,.505)])
        # A different extrusion is not the same drawing reference.
        part['features'][1]['id']='replacement'
        with self.assertRaisesRegex(ValueError,'Stale or ambiguous native projected edge'):
            execute(dict(request,format='DRAWING_PREVIEW'))

    def test_native_hole_point_dimensions_regenerate_after_model_revision(self):
        part=model()
        part['features'][-1]['x']=-6.35
        part['features'].append(dict(part['features'][-1],id='h2',x=6.35))
        request={'model':part,'drawing':{'scale':1}}
        preview=execute(dict(request,format='DRAWING_PREVIEW'))
        def pick(fid,kind):
            r=next(t for t in preview['point_targets'] if t.get('feature_id')==fid and t['kind']==kind)
            return {k:r[k] for k in ('feature_id','role','t')}
        request['drawing']['point_dimensions']=[
            dict(id='centers',view='TOP',direction='horizontal',first=pick('h','circle_center'),
                 second=pick('h2','circle_center'),at=[3,2.8],plus=.005,minus=.002),
            dict(id='rim-span',view='TOP',direction='horizontal',first=pick('h','tangent_left'),
                 second=pick('h2','tangent_right'),at=[3,2.5],plus=.005,minus=.002)]
        saved=copy.deepcopy(request['drawing'])
        before=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in before['dimensions']],['0.500','0.657'])
        part['features'][-1].update(x=5.08,diameter=5)
        after=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in after['dimensions']],['0.450','0.627'])
        self.assertEqual(request['drawing'],saved)
        rows,_=native_rows(after)
        self.assertEqual([(r['nominal'],r['lsl'],r['usl']) for r in rows],
                         [(.45,.448,.455),(.627,.625,.632)])
        self.assertTrue(all('NATIVE HOLE POINT' in r['reference_location'] for r in rows))
        part['features'][-1]['suppressed']=True
        with self.assertRaisesRegex(ValueError,'Stale or ambiguous native hole point'):
            execute(dict(request,format='DRAWING_PREVIEW'))

    def test_reference_diagnostics_identify_each_broken_field_without_exporting(self):
        part=model()
        part['features']=part['features'][:2]
        request={'model':part,'drawing':{'scale':1}}
        preview=execute(dict(request,format='DRAWING_PREVIEW'))
        edge=next(t['edge'] for t in preview['point_targets'] if t['view']=='TOP' and t['kind']=='midpoint')
        valid=dict(edge=edge,t=.25)
        stale=dict(edge=[[100,100],[101,100]],t=0)
        dims=[dict(id='linear',view='TOP',direction='aligned',first=valid,second=stale),
              dict(id='angle',view='TOP',direction='angular',vertex=stale,first=stale,second=valid),
              dict(id='valid',view='TOP',direction='horizontal',first=valid,second=dict(edge=edge,t=.75))]
        result=execute(dict(request,format='DRAWING_PREVIEW',diagnose_points=dims))
        self.assertEqual([(r['id'],r['field']) for r in result['point_reference_issues']],
                         [('linear','second'),('angle','vertex'),('angle','first')])
        self.assertEqual(result['dimensions'],[])
        self.assertTrue(all('Stale projected edge' in r['message'] for r in result['point_reference_issues']))
        with self.assertRaisesRegex(ValueError,'Reference diagnostics require a preview'):
            execute(dict(request,format='INSPECTION_CSV',diagnose_points=dims))

    def test_native_slot_points_follow_length_width_rotation_and_reject_replacement(self):
        part=model()
        part['features']=part['features'][:2]
        part['features'][0].update(w=50.8,h=38.1)
        part['features']+= [
            dict(id='slot',type='sketch',kind='slot',plane='XY',offset=6.35,
                 x=0,y=0,w=25.4,h=6.35,rotation=0),
            dict(id='slot-cut',type='extrude',sketch='slot',distance=-6.35,operation='cut')]
        request={'model':part,'drawing':{'scale':1}}
        preview=execute(dict(request,format='DRAWING_PREVIEW'))
        def ref(end,kind):
            t=next(r for r in preview['point_targets'] if r['view']=='TOP'
                   and r.get('native_slot',{}).get('end')==end and r['kind']==kind)
            return dict(native_slot=t['native_slot'],t=t['t'])
        origin=preview['view_frames']['TOP']['origin']
        dims=[dict(id='overall',view='TOP',direction='aligned',
                   first=ref('start','arc_apex'),second=ref('end','arc_apex'),
                   at=[origin[0],origin[1]+.65],plus=.005,minus=.005),
              dict(id='centers',view='TOP',direction='aligned',
                   first=ref('start','arc_center'),second=ref('end','arc_center'),
                   at=[origin[0],origin[1]-.45],plus=.002,minus=.002)]
        request['drawing']['point_dimensions']=dims
        before=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in before['dimensions']],['1.000','0.750'])
        for angle in (30,90,180):
            with self.subTest(angle=angle):
                part['features'][-2].update(w=31.75,h=9.525,rotation=angle)
                after=execute(dict(request,format='DRAWING_PREVIEW'))
                self.assertEqual([d['nominal_text'] for d in after['dimensions']],['1.250','0.875'])
                rows,_=native_rows(after)
                self.assertEqual([(r['nominal'],r['lsl'],r['usl']) for r in rows],
                                 [(1.25,1.245,1.255),(.875,.873,.877)])
                self.assertTrue(all('NATIVE SLOT POINT' in r['reference_location'] for r in rows))
        part['features'][-1]['id']='replacement'
        with self.assertRaisesRegex(ValueError,'Stale or ambiguous native slot point'):
            execute(dict(request,format='DRAWING_PREVIEW'))

    def test_native_slot_overall_length_and_center_spacing_are_independent(self):
        import math
        import cadquery as cq
        from ezcad.drawing_sheet import render_sheet
        from ezcad.drawing_fair import native_rows
        from xml.etree import ElementTree as ET
        for angle in (0,30,90):
            with self.subTest(angle=angle):
                # A real internal slotted cut in an otherwise larger plate.
                plate=cq.Workplane('XY').box(50.8,38.1,6.35).faces('>Z').workplane().slot2D(25.4,6.35,angle).cutThruAll().val()
                m={'version':1,'features':[]}
                pose={'part':plate}
                base=render_sheet(m,pose,scale=1)
                refs=[r for r in base['point_targets'] if r['view']=='TOP']
                apex=[r for r in refs if r['kind']=='arc_apex']
                centers=[r for r in refs if r['kind']=='arc_center']
                self.assertEqual(len(apex),2)
                self.assertEqual(len(centers),2)
                def ref(t):
                    return {'arc':t['arc'],'t':t['t']}
                origin=base['view_frames']['TOP']['origin']
                radians=math.radians(angle)
                normal=(math.sin(radians),math.cos(radians))
                dims=[dict(id='overall',view='TOP',direction='aligned',first=ref(apex[0]),second=ref(apex[1]),
                           at=[origin[i]+.65*normal[i] for i in range(2)],plus=.005,minus=.005),
                      dict(id='spacing',view='TOP',direction='aligned',first=ref(centers[0]),second=ref(centers[1]),
                           at=[origin[i]-.45*normal[i] for i in range(2)],plus=.002,minus=.002)]
                result=render_sheet(m,pose,scale=1,point_dimensions=dims)
                self.assertEqual([d['nominal_text'] for d in result['dimensions']],['1.000','0.750'])
                rows,_=native_rows(result)
                self.assertEqual([(r['nominal'],r['lsl'],r['usl']) for r in rows],[(1.,.995,1.005),(.75,.748,.752)])
                self.assertIn('ARC APEX TO APEX',rows[0]['reference_location'])
                self.assertIn('ARC CENTER TO CENTER',rows[1]['reference_location'])
                stale=copy.deepcopy(dims)
                stale[0]['first']['arc'][0][0]+=1
                with self.assertRaisesRegex(ValueError,'Stale projected semicircle'):
                    render_sheet(m,pose,scale=1,point_dimensions=stale)


    def test_drawing_sketch_exact_edge_fraction_and_manual_point(self):
        import cadquery as cq
        import csv
        import io
        from ezcad.drawing_sheet import render_sheet
        from ezcad.drawing_inspection import inspection_csv
        from ezcad.drawing_vector_export import drawing_dxf
        import ezdxf
        m={'version':1,'features':[]}
        part=cq.Workplane('XY').box(25.4,12.7,6.35).val()
        pose={'part':part}
        base=render_sheet(m,pose,scale=1)
        edge=next(r['edge'] for r in base['point_targets'] if r['view']=='TOP' and abs(r['edge'][1][0]-r['edge'][0][0]-25.4)<1e-6)
        entities=[dict(id='guide',view='TOP',kind='line',refs=[dict(edge=edge,t=.2),dict(edge=edge,t=.8)]),
                  dict(id='manual',view='TOP',kind='point',refs=[dict(point_in=[0,0])])]
        f=base['view_frames']['TOP']
        dims=[dict(id='exact',view='TOP',direction='aligned',first=dict(sketch='guide',t=0),
                   second=dict(sketch='guide',t=1),at=[f['origin'][0],f['origin'][1]+.65],plus=.005,minus=.005),
              dict(id='manual-dim',view='TOP',direction='horizontal',first=dict(sketch='guide',t=0),
                   second=dict(sketch='manual',t=0),at=[f['origin'][0],f['origin'][1]-.65],plus=.01,minus=.01)]
        result=render_sheet(m,pose,scale=1,drawing_sketch=entities,point_dimensions=dims)
        self.assertEqual(result['dimensions'][0]['nominal_text'],'0.600')
        self.assertEqual(result['dimensions'][1]['nominal_text'],'0.300')
        self.assertFalse(result['dimensions'][0].get('manual_reference'))
        self.assertTrue(result['dimensions'][1]['manual_reference'])
        rows,_=native_rows(result)
        self.assertTrue(rows[1]['metadata']['review_required'])
        self.assertIn('MANUAL DRAWING POINT',rows[1]['reference_location'])
        records=list(csv.DictReader(io.StringIO(inspection_csv(result['dimensions'],[]))))
        self.assertIn('MANUAL DRAWING POINT',records[1]['REVIEW'])
        dxf=ezdxf.read(io.StringIO(drawing_dxf(result).decode()))
        self.assertTrue(dxf.modelspace().query('LINE[layer=="DRAWING_SKETCH"]'))
        self.assertEqual(result['drawing_sketch'],entities)
        self.assertAlmostEqual(part.Volume(),25.4*12.7*6.35)
        with self.assertRaisesRegex(ValueError,'Stale drawing sketch'):
            render_sheet(m,pose,scale=1,drawing_sketch=entities[1:],point_dimensions=dims)
        with self.assertRaisesRegex(ValueError,'Stale projected edge'):
            render_sheet(m,{'part':cq.Workplane('XY').box(30,12.7,6.35).val()},scale=1,drawing_sketch=entities)


    def test_virtual_sharp_chamfered_native_corner_and_fair(self):
        import cadquery as cq
        from ezcad.drawing_sheet import render_sheet
        from ezcad.drawing_point_dimensions import virtual_intersection
        from xml.etree import ElementTree as ET
        part=cq.Workplane('XY').polyline([(-12.7,-6.35),(12.7,-6.35),(12.7,3.81),
                                        (10.16,6.35),(-12.7,6.35)]).close().extrude(6.35).val()
        m={'version':1,'features':[]};pose={'part':part}
        for scale in (.5,1):
            base=render_sheet(m,pose,scale=scale)
            edges=[r for r in base['point_targets'] if r['view']=='TOP' and r.get('t')==0]
            top=next(r['edge'] for r in edges if all(abs(p[1]-6.35)<1e-6 for p in r['edge']))
            right=next(r['edge'] for r in edges if all(abs(p[0]-12.7)<1e-6 for p in r['edge']))
            entity=dict(id='sharp',view='TOP',kind='virtual_sharp',refs=[dict(edge=top,t=.5),dict(edge=right,t=.5)])
            f=base['view_frames']['TOP'];origin=f['origin']
            dim=dict(id='width',view='TOP',direction='horizontal',first=dict(edge=top,t=0),
                     second=dict(sketch='sharp',t=0),at=[origin[0],origin[1]-.65],plus=.005,minus=.005)
            result=render_sheet(m,pose,scale=scale,drawing_sketch=[entity],point_dimensions=[dim])
            target=next(r for r in result['point_targets'] if r.get('sketch')=='sharp')
            self.assertAlmostEqual(target['point'][0],origin[0]+.5*scale)
            self.assertAlmostEqual(target['point'][1],origin[1]-.25*scale)
            self.assertEqual(result['dimensions'][0]['nominal_text'],'1.000')
            rows,_=native_rows(result)
            self.assertEqual((rows[0]['nominal'],rows[0]['lsl'],rows[0]['usl']),(1,.995,1.005))
            self.assertIn('VIRTUAL SHARP',rows[0]['reference_location'])
            group=ET.fromstring(result['svg']).find(".//*[@data-drawing-sketch='sharp']")
            self.assertEqual(len([n for n in group if n.get('stroke-dasharray')]),2)
            with self.assertRaisesRegex(ValueError,'nonparallel'):
                render_sheet(m,pose,scale=scale,drawing_sketch=[dict(entity,refs=[dict(edge=top,t=0),dict(edge=top,t=1)])])
            stale=copy.deepcopy(entity);stale['refs'][0]['edge'][0][0]+=1
            with self.assertRaisesRegex(ValueError,'Stale projected edge'):
                render_sheet(m,pose,scale=scale,drawing_sketch=[stale])
        self.assertEqual(virtual_intersection(((0,0),(1,0)),((2,1),(2,2))),(2,0))


    def test_native_construction_circle_and_centerline_follow_revision(self):
        part=model();part['features']=part['features'][:2]
        req={'model':part,'format':'DRAWING_PREVIEW','drawing':{'scale':1}}
        base=execute(req)
        def edge(role,t):
            target=next(r for r in base['point_targets'] if r['view']=='TOP'
                        and r.get('native_edge',{}).get('role')==role)
            return dict(native_edge=target['native_edge'],t=t)
        lower=edge(['mid','min'],.5);upper=edge(['mid','max'],.5)
        # Both derived construction entities share persistent native edges.
        sketches=[dict(id='cl',kind='centerline',view='TOP',refs=[lower,upper]),
                  dict(id='cc',kind='construction_circle',view='TOP',
                       refs=[dict(point_in=[0,0]),upper])]
        origin=base['view_frames']['TOP']['origin']
        dimension=dict(id='circle-size',view='TOP',direction='circle_diameter',
                       first=dict(sketch='cc',t=1),second=dict(sketch='cc',t=2),
                       at=[origin[0],origin[1]+.7],plus=.005,minus=.002)
        req['drawing'].update(drawing_sketch=sketches,point_dimensions=[dimension])
        saved=copy.deepcopy(req['drawing'])
        before=execute(req)
        self.assertEqual(before['dimensions'][0]['nominal_text'],'0.500')
        part['features'][0]['h']=19.05
        after=execute(req)
        self.assertEqual(after['dimensions'][0]['nominal_text'],'0.750')
        self.assertEqual(after['dimensions'][0]['id'],'circle-size')
        self.assertEqual(req['drawing'],saved)
        part['features'][1]['id']='replacement-extrusion'
        with self.assertRaisesRegex(ValueError,'Stale or ambiguous native projected edge'):
            execute(req)

    def test_centerline_bolt_circle_and_tangent_targets(self):
        import cadquery as cq
        import math
        from ezcad.drawing_sheet import render_sheet
        from ezcad.drawing_point_dimensions import circumcircle, parallel_centerline
        from xml.etree import ElementTree as ET
        self.assertEqual(parallel_centerline(((0,0),(10,0)),((2,4),(8,4))),[(2,2),(8,2)])
        center,radius=circumcircle([(10,0),(0,10),(-10,0)])
        self.assertEqual(center,(0,0));self.assertEqual(radius,10)
        with self.assertRaises(ValueError):circumcircle([(0,0),(1,0),(2,0)])
        with self.assertRaises(ValueError):parallel_centerline(((0,0),(10,0)),((0,1),(1,3)))
        part=cq.Workplane('XY').box(50.8,38.1,6.35).faces('>Z').workplane().pushPoints([(10,0),(0,10),(-10,0)]).hole(3).val()
        m={'version':1,'features':[]};pose={'part':part}
        base=render_sheet(m,pose,scale=1)
        targets=[r for r in base['point_targets'] if r['view']=='TOP']
        centers=[r for r in targets if r['kind']=='circle_center']
        self.assertEqual(len(centers),3)
        tangents=[r for r in targets if r['kind']=='tangent_right']
        self.assertEqual(len(tangents),3)
        for t in tangents:
            c=next(c for c in centers if c['arc']==t['arc'])
            self.assertAlmostEqual(t['point'][0]-c['point'][0],1.5/25.4,places=6)
            self.assertAlmostEqual(t['point'][1],c['point'][1],places=6)
        refs=lambda r:{'arc':r['arc'],'t':r['t']}
        circle=dict(id='bc',view='TOP',kind='bolt_circle',refs=list(map(refs,centers)))
        result=render_sheet(m,pose,scale=1,drawing_sketch=[circle])
        e=ET.fromstring(result['svg']).find(".//*[@data-bolt-circle='true']")
        self.assertAlmostEqual(float(e.get('r')),10/25.4,places=6)
        self.assertEqual(len([r for r in result['point_targets'] if r.get('sketch')=='bc']),5)


    def test_construction_and_pitch_diameter_callouts(self):
        import cadquery as cq
        from ezcad.drawing_sheet import render_sheet
        from ezcad.drawing_fair import native_rows
        part=cq.Workplane('XY').box(50.8,38.1,6.35).faces('>Z').workplane().pushPoints([(12.7,0),(0,12.7),(-12.7,0)]).hole(3).val()
        m={'version':1,'features':[]};pose={'part':part}
        base=render_sheet(m,pose,scale=1)
        centers=[r for r in base['point_targets'] if r['view']=='TOP' and r['kind']=='circle_center']
        refs=[{'arc':r['arc'],'t':r['t']} for r in centers]
        entities=[dict(id='bc',view='TOP',kind='bolt_circle',refs=refs),
                  dict(id='cc',view='TOP',kind='construction_circle',refs=[dict(point_in=[0,0]),dict(point_in=[.25,0])])]
        origin=base['view_frames']['TOP']['origin']
        def dimension(ident,entity,offset):
            return dict(id=ident,view='TOP',direction='circle_diameter',first=dict(sketch=entity,t=1),second=dict(sketch=entity,t=2),
                        at=[origin[0],origin[1]+offset],plus=.005,minus=.005)
        dims=[dimension('pitch','bc',.9),dimension('manual','cc',-.8)]
        result=render_sheet(m,pose,scale=1,drawing_sketch=entities,point_dimensions=dims)
        self.assertEqual([d['label'] for d in result['dimensions']],['PCD Ø1.000 ±0.005','Ø0.500 ±0.005'])
        rows,_=native_rows(result)
        self.assertEqual([r['type'] for r in rows],['DIAMETER','DIAMETER'])
        self.assertEqual([r['nominal'] for r in rows],[1.,.5])
        self.assertTrue(rows[1]['metadata']['manual_reference'])
        bad=dict(dims[0],second=dict(sketch='cc',t=2))
        with self.assertRaisesRegex(ValueError,'opposite points'):
            render_sheet(m,pose,scale=1,drawing_sketch=entities,point_dimensions=[bad])
        reference=dict(dims[0]);reference.pop('plus');reference.pop('minus')
        ref_result=render_sheet(m,pose,scale=1,drawing_sketch=entities,point_dimensions=[reference])
        self.assertTrue(ref_result['dimensions'][0]['label'].endswith(' (REF)'))
        self.assertEqual(native_rows(ref_result)[0],[])
