import math, unittest, tempfile
from pathlib import Path
from ezcad.kernel import rebuild, preview, export_model
from ezcad.modeling import sheet_flat
from ezcad.drafting import constrained_polygon

def doc(*f): return dict(version=1,features=list(f))
def block(): return [dict(type='sketch',id='s',kind='rectangle',x=0,y=0,w=100,h=80),dict(type='extrude',id='e',sketch='s',distance=10)]
def hole(**kw): return dict(type='hole',id='h',x=10,y=0,offset=10,diameter=6,depth=10,hole_kind='plain',head_diameter=10,head_depth=3,included_angle=90)|kw
class Modeling(unittest.TestCase):
    def test_hole(self):
        for kind,removed in [('plain',90*math.pi),('counterbore',(90+48)*math.pi),('countersink',(90+2*(25+15+9)/3-18)*math.pi)]:
            s=rebuild(doc(*block(),hole(hole_kind=kind)))
            self.assertAlmostEqual(s.Volume(),80000-removed,places=5)
    def test_patterns(self):
        for t,n,extra in [('linear_pattern',3,dict(axis='X',spacing=15)),('circular_pattern',4,dict(axis='Z',angle=360)),('mirror',2,dict(axis='X',offset=0))]:
            s=rebuild(doc(*block(),hole(),dict(id='p',type=t,source='h',count=n,**extra)))
            self.assertAlmostEqual(s.Volume(),80000-n*90*math.pi,places=5)
    def test_selection(self):
        m=doc(*block()); p=preview(m); edge=next(x for x in p['edge_refs'] if abs(x['measure']-10)<.001)
        s=rebuild(doc(*block(),dict(id='f',type='fillet',size=1,edge_refs=[edge])))
        self.assertLess(s.Volume(),80000)
        with self.assertRaises(ValueError):rebuild(doc(*block(),dict(id='f',type='fillet',size=1,edge_refs=[{**edge,'measure':1}])))
        face=next(x['ref'] for x in p['face_meshes'] if x['ref']['center'][2]>9.99)
        self.assertAlmostEqual(rebuild(doc(*block(),dict(id='f',type='shell',size=1,face_ref=face))).Volume(),80000-98*78*9)
    def test_feature_input_preview(self):
        base=doc(*block())
        before=preview(base)
        edge=next(x for x in before['edge_refs'] if abs(x['measure']-10)<.001)
        chamfer=dict(id='c',type='chamfer',size=2,edge_refs=[edge])
        full=doc(*block(),chamfer,dict(id='scl',type='scale',factor=2))
        result=preview(full,before_feature='c')
        self.assertAlmostEqual(result['properties']['volume'],80000)
        self.assertIn(edge,result['edge_refs'])
        self.assertNotEqual(preview(full)['properties']['volume'],80000)
        other=next(x for x in result['edge_refs'] if abs(x['measure']-10)<.001 and x!=edge)
        edited=doc(*block(),dict(chamfer,edge_refs=[other]))
        self.assertAlmostEqual(rebuild(edited).Volume(),79980)
        with self.assertRaisesRegex(ValueError,'Unknown edge'):
            preview(full,before_feature='scl')
        # Earlier driving dimensions may reference later dimensions.
        full['units']='mm'
        full['parameters']={'d1':dict(feature='s',field='w',expression='=d2*50'),
                            'd2':dict(feature='c',field='size',expression='')}
        self.assertAlmostEqual(preview(full,before_feature='c')['properties']['volume'],80000)

    def test_sheet(self):
        f=dict(id='s',type='sheet_metal',thickness=2,radius=3,width=40,base=50,flange=20,k_factor=.4)
        self.assertAlmostEqual(rebuild(doc(f)).Volume(),40*(140+4*math.pi))
        self.assertAlmostEqual(sheet_flat(f).val().BoundingBox().xlen,70+math.pi/2*3.8)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'flat.dxf';export_model(doc(f),p,'FLAT_DXF');self.assertGreater(p.stat().st_size,100)
    def test_component(self):
        a=dict(id='a',type='component',document=doc(*block()))
        b=dict(id='b',type='component',document=doc(*block()),tx=150,rz=90)
        s=rebuild(doc(a,b));self.assertAlmostEqual(s.Volume(),160000);self.assertEqual(len(s.Solids()),2)
    def test_constraints(self):
        p=[[0,0],[9,1],[9,7],[1,6]]
        c=[dict(type='fixed',i=0,x=0,y=0),dict(type='horizontal',i=0),dict(type='vertical',i=1),dict(type='horizontal',i=2),dict(type='vertical',i=3),dict(type='length',i=0,value=10),dict(type='length',i=1,value=5)]
        q=constrained_polygon(p,c);self.assertAlmostEqual(q[2][0],10);self.assertAlmostEqual(q[2][1],5)
        with self.assertRaises(ValueError):constrained_polygon(p,c+[dict(type='length',i=0,value=12)])
        s=dict(type='sketch',id='s',kind='polygon',points=p,constraints=c)
        self.assertAlmostEqual(rebuild(doc(s,dict(type='extrude',id='e',sketch='s',distance=2))).Volume(),100)
    def test_drawing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'drawing.svg';export_model(doc(*block()),p,'SHEET_SVG');s=p.read_text();self.assertIn('100.00',s);self.assertIn('TOP',s);self.assertIn('ISO',s)

    def test_intersect_feature_and_regeneration(self):
        import json
        m=doc(*block(),dict(id='s2',type='sketch',kind='rectangle',x=40,y=0,w=40,h=20),
              dict(id='clip',type='extrude',sketch='s2',distance=5,operation='intersect'))
        self.assertAlmostEqual(rebuild(m).Volume(),30*20*5)
        m['features'][0]['w']=80
        self.assertAlmostEqual(rebuild(json.loads(json.dumps(m))).Volume(),20*20*5)
        m['features'][2]['x']=1000
        with self.assertRaisesRegex(ValueError,'positive-volume overlap'):
            rebuild(m)

    def test_multi_feature_patterns_preserve_history_order(self):
        import json
        from cadquery import Vector
        seed=[dict(id='boss_sk',type='sketch',kind='rectangle',plane='XY',offset=10,x=15,y=0,w=8,h=8),
              dict(id='boss',type='extrude',sketch='boss_sk',distance=4),
              dict(id='bore_sk',type='sketch',kind='circle',plane='XY',offset=14,x=15,y=0,r=2),
              dict(id='bore',type='extrude',sketch='bore_sk',distance=-4,operation='cut')]
        for kind,fields,centers in [
            ('linear_pattern',dict(axis='X',count=2,spacing=20,second_direction=True,
                                  second_axis='Y',second_count=2,second_spacing=20),
             [(15,0),(35,0),(15,20),(35,20)]),
            ('circular_pattern',dict(axis='Z',count=4,angle=360),
             [(15,0),(0,15),(-15,0),(0,-15)])]:
            with self.subTest(kind=kind):
                m=doc(*block(),*seed,dict(id='p',type=kind,source='bore',
                                        additional_sources=['boss'],**fields))
                for radius in (2,3):
                    m=json.loads(json.dumps(m))
                    m['features'][4]['r']=radius
                    shape=rebuild(m)
                    self.assertTrue(shape.isValid())
                    self.assertAlmostEqual(shape.Volume(),80000+len(centers)*(256-4*math.pi*radius**2),places=5)
                    for x,y in centers:
                        self.assertFalse(shape.isInside(Vector(x,y,12),1e-6))
                        self.assertTrue(shape.isInside(Vector(x+3.5,y,12),1e-6))
                m['features'][-1]['additional_sources']=['bore']
                with self.assertRaisesRegex(ValueError,'distinct'):
                    rebuild(m)

    def test_pattern_missing_source_and_invalid_second_direction(self):
        m=doc(*block(),hole(),dict(id='p',type='linear_pattern',source='h',count=2,
                                  axis='X',spacing=15,additional_sources=['missing']))
        with self.assertRaisesRegex(ValueError,'earlier active feature'):
            rebuild(m)
        m['features'][-1].update(additional_sources=[],second_direction=True,
                                second_axis='X',second_count=2,second_spacing=15)
        with self.assertRaisesRegex(ValueError,'directions must be distinct'):
            rebuild(m)

    def test_loft_to_point_regenerates_pyramid_and_cone(self):
        import json
        for sketch,area in [
            (dict(kind='rectangle',w=20,h=10),200),
            (dict(kind='circle',r=5),25*math.pi)]:
            with self.subTest(kind=sketch['kind']):
                m=doc(dict(id='s',type='sketch',plane='XY',x=0,y=0,**sketch),
                      dict(id='p',type='datum_point',position=[0,0,12]),
                      dict(id='l',type='loft',sections=['s'],point_ref='p',ruled=True))
                for height in (12,18):
                    m['features'][1]['position']=[0,0,height]
                    shape=rebuild(json.loads(json.dumps(m)))
                    self.assertTrue(shape.isValid())
                    self.assertEqual(len(shape.Solids()),1)
                    self.assertAlmostEqual(shape.Volume(),area*height/3,places=5)
                    self.assertAlmostEqual(shape.BoundingBox().zlen,height,places=5)
                m['features'][1]['position']=[1,1,0]
                with self.assertRaisesRegex(ValueError,'off the section planes'):
                    rebuild(m)
                m['features'][1]['suppressed']=True
                with self.assertRaisesRegex(ValueError,'earlier active feature'):
                    rebuild(m)

    def test_shell_multiple_openings_and_empty_rejection(self):
        import json
        m=doc(dict(type='sketch',id='s',kind='rectangle',x=0,y=0,w=40,h=20),
              dict(type='extrude',id='e',sketch='s',distance=10))
        refs=[row['ref'] for row in preview(m)['face_meshes']
              if row['ref']['topology']['role'] in (['mid','mid','min'],['mid','mid','max'])]
        m['features'].append(dict(id='shell',type='shell',size=1,face_refs=refs))
        for height in (10,15):
            m['features'][1]['distance']=height
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),(800-38*18)*height,places=5)
        m['features'][-1]['face_refs']=[]
        with self.assertRaisesRegex(ValueError,'Select at least one'):
            rebuild(m)

    def test_individual_fillet_radius_and_regeneration(self):
        import json
        m=doc(dict(type='sketch',id='s',kind='rectangle',x=0,y=0,w=40,h=20),
              dict(type='extrude',id='e',sketch='s',distance=10))
        refs=[r for r in preview(m)['edge_refs'] if r['topology']['role'][-1]=='mid'][:2]
        m['features'].append(dict(id='fillet',type='fillet',fillet_mode='individual',
                                  edge_refs=refs,edge_radii=[1,2],size=1))
        for height in (10,15):
            m['features'][1]['distance']=height
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),800*height-height*5*(1-math.pi/4),places=5)
        m['features'][-1]['edge_radii']=[1]
        with self.assertRaisesRegex(ValueError,'one radius per edge'):
            rebuild(m)

    def test_chamfer_adjacency_receipts(self):
        data=preview(doc(*block()))
        for i,ref in enumerate(data['edge_refs']):
            faces=[f for f in data['face_meshes'] if i in f['edge_indices']]
            self.assertEqual(len(faces),2)
            self.assertTrue(all(f['ref']['kind']=='PLANE' for f in faces))

    def test_pattern_native_axis_association(self):
        import json
        from cadquery import Vector
        m=doc(*block(),hole(),
              dict(id='p0',type='datum_point',position=[5,0,0]),
              dict(id='p1',type='datum_point',position=[5,0,20]),
              dict(id='ax',type='datum_axis',start_ref='p0',end_ref='p1'),
              dict(id='pat',type='circular_pattern',source='h',axis='Z',
                   axis_ref='ax',count=4,angle=360))
        for cx in (5,0):
            for idx in (3,4):m['features'][idx]['position'][0]=cx
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),80000-4*90*math.pi,places=5)
            radius=10-cx
            for x,y in [(10,0),(cx,radius),(cx-radius,0),(cx,-radius)]:
                self.assertFalse(shape.isInside(Vector(x,y,5),1e-6))
        m['features'][5]['suppressed']=True
        with self.assertRaisesRegex(ValueError,'earlier active construction axis'):
            rebuild(m)

    def test_linear_pattern_oblique_and_parallel_reference_rejection(self):
        import json
        from cadquery import Vector
        m=doc(*block(),hole(),
              dict(id='ax',type='datum_axis',start=[2,0,0],end=[5,4,0]),
              dict(id='ay',type='datum_axis',start=[0,0,0],end=[0,10,0]),
              dict(id='pat',type='linear_pattern',source='h',axis='X',axis_ref='ax',
                   count=2,spacing=10,second_direction=True,second_axis='Y',
                   second_axis_ref='ay',second_count=2,second_spacing=15))
        for end,dx,dy in [([5,4,0],6,8),([12,0,0],10,0)]:
            m['features'][3]['end']=end
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),80000-4*90*math.pi,places=5)
            for x,y in [(10,0),(10+dx,dy),(10,15),(10+dx,dy+15)]:
                self.assertFalse(shape.isInside(Vector(x,y,5),1e-6))
        m['features'][3]['end']=[2,-10,0]
        with self.assertRaisesRegex(ValueError,'directions must be distinct'):
            rebuild(m)

    def test_pattern_solid_edge_and_cylinder_axis(self):
        import json
        from cadquery import Vector
        m=doc(*block(),hole())
        edge=next(r for r in preview(m)['edge_refs']
                  if r['kind']=='LINE' and abs(r['measure']-100)<1e-5)
        m['features'].append(dict(id='pat',type='linear_pattern',source='h',
            axis_geometry={'kind':'edge','ref':edge},count=3,spacing=10))
        for depth in (10,):
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),80000-270*math.pi,places=5)
            for x in (10,20,30):
                self.assertFalse(shape.isInside(Vector(x,0,5),1e-6))
        data=preview(m,before_feature='pat')
        self.assertAlmostEqual(data['properties']['volume'],80000-90*math.pi,places=5)
        m['features'][-1]['axis_geometry']['ref']['kind']='CIRCLE'
        with self.assertRaises(ValueError):rebuild(m)

        m=doc(dict(id='s',type='sketch',kind='circle',x=5,y=0,r=40),
              dict(id='e',type='extrude',sketch='s',distance=10),hole(x=15))
        row=max((row for row in preview(m)['face_meshes'] if row['ref']['kind']=='CYLINDER'),
                key=lambda row:row['ref']['measure'])
        self.assertAlmostEqual(row['pattern_axis']['origin'][0],5,places=6)
        m['features'].append(dict(id='pat',type='circular_pattern',source='h',
            axis_geometry={'kind':'face','ref':row['ref']},count=4,angle=360))
        shape=rebuild(json.loads(json.dumps(m)))
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),(1600-36)*10*math.pi,places=5)
        for x,y in [(15,0),(5,10),(-5,0),(5,-10)]:
            self.assertFalse(shape.isInside(Vector(x,y,5),1e-6))
        m['features'][-1]['axis_ref']='conflicting'
        with self.assertRaisesRegex(ValueError,'Choose one pattern axis reference'):
            rebuild(m)

    def test_variable_fillet_intermediate_stations(self):
        import json
        m=doc(*block())
        edge=next(r for r in preview(m)['edge_refs']
                  if r['kind']=='LINE' and abs(r['measure']-10)<1e-5)
        m['features'].append(dict(id='fil',type='fillet',size=1,end_radius=1,
              fillet_mode='variable',edge_refs=[edge],
              radius_stations=[dict(position=.5,radius=2)]))
        s=rebuild(json.loads(json.dumps(m)))
        self.assertTrue(s.isValid())
        self.assertLess(s.Volume(),80000-10*(1-math.pi/4))
        m['features'][-1]['radius_stations']=[dict(position=.8,radius=2),dict(position=.4,radius=1)]
        with self.assertRaisesRegex(ValueError,'strictly increasing'):
            rebuild(m)

    def test_native_tangent_contour_receipts(self):
        m=doc(*block(),dict(id='round',type='fillet',size=3,edges='vertical'))
        data=preview(m)
        groups=data['tangent_edge_groups']
        self.assertTrue(any(len(g)>=8 for g in groups))
        for group in groups:
            self.assertEqual(len(set(group)),len(group))
            self.assertTrue(all(0<=i<len(data['edge_refs']) for i in group))
