import math
import unittest
from xml.etree import ElementTree as ET
import cadquery as cq
from ezcad.drawing_angles import resolve_angle, render_angle


class DrawingAngleTests(unittest.TestCase):
    def test_native_triangle_geometry_and_scale(self):
        part = cq.Workplane('XY').polyline([(0,0),(30,0),(10,10)]).close().extrude(5).val()
        pts = {tuple(v.Center().toTuple()[:2]) for v in part.Vertices()}
        self.assertEqual(pts,{(0,0),(30,0),(10,10)})
        for scale in (.5,1,2):
            v,a,b = [(x*scale,y*scale) for x,y in ((0,0),(30,0),(10,10))]
            d=resolve_angle(v,a,b,dict(plus=.25,minus=.125,precision=3))
            self.assertAlmostEqual(d['nominal_deg'],45)
            self.assertEqual((d['lower_text'],d['upper_text']),('44.875','45.250'))
            self.assertEqual(d['units'],'deg')
            self.assertNotIn('nominal_in',d)
            self.assertEqual(d['label'],'45.000° +0.250°/-0.125°')

    def test_obtuse_ref_and_invalid_limits(self):
        self.assertEqual(resolve_angle((0,0),(1,0),(-1,1),{})['label'],'135.00° (REF)')
        for spec in (dict(plus=91),dict(minus=91),dict(plus=.0001),dict(plus=float('nan')),dict(precision=True)):
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                resolve_angle((0,0),(1,0),(0,1),spec)
        for b in ((0,0),(1,0),(-1,0)):
            with self.subTest(b=b),self.assertRaises(ValueError):
                resolve_angle((0,0),(1,0),b,{})

    def test_arc_and_placement(self):
        d=resolve_angle((0,0),(1,0),(0,1),dict(plus=.5,minus=.5))
        root=ET.Element('svg')
        render_angle(root,'ang','TOP',d,((1,1),(2,1),(1,2)),(1.5,1),(0,0,3,3))
        g=root.find(".//*[@data-angle-dimension='ang']")
        ns='{http://www.w3.org/2000/svg}'
        pts=[tuple(map(float,p.split(','))) for p in g.find(ns+'polyline').get('points').split()]
        self.assertEqual(pts[0],(1.5,1))
        self.assertEqual(pts[-1],(1,1.5))
        self.assertTrue(all(abs(math.dist((1,1),p)-.5)<1e-6 for p in pts))
        self.assertEqual(g.find(ns+'text').text,'90.00° ±0.50°')
        with self.assertRaisesRegex(ValueError,'fit'):
            render_angle(root,'bad','TOP',d,((1,1),(2,1),(1,2)),(5,1),(0,0,3,3))
        self.assertEqual(len(root),1)


def angular_request():
    """Build three exact projected endpoint references from the live CAD preview."""
    from ezcad.drawing_export import execute
    model = {'version':1,'units':'in','features':[
        dict(id='s',type='sketch',kind='rectangle',x=0,y=0,w=50.8,h=25.4),
        dict(id='e',type='extrude',sketch='s',distance=6.35)]}
    request = dict(model=model,drawing=dict(scale=1))
    preview = execute(dict(request,format='DRAWING_PREVIEW'))
    targets = [t for t in preview['point_targets'] if t['view']=='TOP' and t['t'] in (0,1)]
    def ref(t):
        return dict(edge=t['edge'],t=t['t'])
    pair = None
    for a in targets:
        for b in targets:
            if a['point']==b['point'] and a['edge']!=b['edge']:
                pair=(a,b)
                break
        if pair:
            break
    if pair is None:
        raise AssertionError('No shared projected rectangle vertex')
    a,b=pair
    first=dict(edge=a['edge'],t=1-a['t'])
    second=dict(edge=b['edge'],t=1-b['t'])
    x,y=a['point']
    request['drawing']['point_dimensions']=[dict(id='angle',view='TOP',direction='angular',
        vertex=ref(a),first=first,second=second,at=[x+.3,y],precision=2,plus=.5,minus=.25)]
    return request


class AngularIntegrationTests(unittest.TestCase):
    def test_real_projection_and_mixed_unit_inspection(self):
        import csv
        import io
        from ezcad.drawing_export import execute
        from ezcad.drawing_fair import native_rows
        request=angular_request()
        request['drawing']['dimensions']=[dict(id='width',axis='X',plus=.005,minus=.002)]
        preview=execute(dict(request,format='DRAWING_PREVIEW'))
        angle=preview['dimensions'][-1]
        self.assertEqual((angle['kind'],angle['nominal_text'],angle['lower_text'],angle['upper_text']),
                         ('ANGULAR','90.00','89.75','90.50'))
        self.assertIn('data-angle-dimension="angle"',preview['svg'])
        payload,_,_=execute(dict(request,format='INSPECTION_CSV'))
        linear, angular=list(csv.DictReader(io.StringIO(payload.decode())))
        self.assertEqual((linear['LOWER IN'],linear['LOWER DEG'],linear['UNITS']),('1.998','','in'))
        self.assertEqual((angular['LOWER IN'],angular['UPPER IN'],angular['LOWER DEG'],angular['UPPER DEG'],angular['UNITS']),
                         ('','','89.75','90.50','deg'))
        rows,excluded=native_rows(preview)
        self.assertFalse(excluded)
        self.assertEqual(rows[-1]['metadata']['units'],'deg')
        self.assertEqual((rows[-1]['nominal'],rows[-1]['lsl'],rows[-1]['usl']),(90,89.75,90.5))
        self.assertEqual(rows[-1]['type'],'ANGULAR')
        request['drawing']['point_dimensions'][0]['vertex']['edge'][0][0]+=1000
        with self.assertRaisesRegex(ValueError,'Stale projected edge reference'):
            execute(dict(request,format='DRAWING_PREVIEW'))


    def test_view_move_keeps_angle_and_exact_projected_references(self):
        import copy
        from ezcad.drawing_export import execute
        from ezcad.drawing_fair import native_rows
        request=angular_request()
        original=execute(dict(request,format='DRAWING_PREVIEW'))
        moved=copy.deepcopy(request)
        dx,dy=.125,.08
        moved['drawing']['view_offsets']={'TOP':[dx,dy]}
        angle=moved['drawing']['point_dimensions'][0]
        angle['at']=[angle['at'][0]+dx,angle['at'][1]+dy]
        result=execute(dict(moved,format='DRAWING_PREVIEW'))
        self.assertEqual(result['view_offsets'],{'TOP':[dx,dy]})
        self.assertEqual(original['dimensions'],result['dimensions'])
        for a,b in zip(original['point_targets'],result['point_targets']):
            self.assertEqual({k:v for k,v in a.items() if k!='point'},{k:v for k,v in b.items() if k!='point'})
            expected=(dx,dy) if a['view']=='TOP' else (0,0)
            for i in range(2):
                self.assertAlmostEqual(b['point'][i]-a['point'][i],expected[i])
        before,_=native_rows(original)
        after,_=native_rows(result)
        self.assertAlmostEqual(after[0]['rect'][0]-before[0]['rect'][0],dx*72)
        self.assertAlmostEqual(after[0]['rect'][1]-before[0]['rect'][1],dy*72)
        self.assertEqual(before[0]['nominal'],after[0]['nominal'])
        for bad in ({'TOP':[99,0]},{'UNKNOWN':[0,0]},{'TOP':[float('nan'),0]},{'TOP':[3,0]}):
            invalid=copy.deepcopy(request)
            invalid['drawing']['view_offsets']=bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                execute(dict(invalid,format='DRAWING_PREVIEW'))
