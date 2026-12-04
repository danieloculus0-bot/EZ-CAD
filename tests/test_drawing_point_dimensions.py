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
        m['features'][0]['w']=30
        with self.assertRaisesRegex(ValueError,'Stale projected edge'):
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
