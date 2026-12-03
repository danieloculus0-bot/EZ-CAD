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
    def test_asymmetric_chamfer(self):
        from ezcad.modeling import reference
        base = rebuild(doc(*block()))
        edge = next(e for e in base.Edges() if abs(e.Length()-10)<1e-5)
        faces = [f for f in base.Faces() if any(e.isSame(edge) for e in f.Edges())]
        feature = dict(id='c',type='chamfer',size=2,size2=4,
                       edge_refs=[reference(edge)],face_ref=reference(faces[0]),
                       chamfer_mode='two_distances')
        normal = rebuild(doc(*block(),feature))
        flipped = rebuild(doc(*block(),dict(feature,chamfer_orientation='flipped')))
        for result in (normal,flipped):
            self.assertTrue(result.isValid())
            self.assertAlmostEqual(result.Volume(),79960)
        self.assertGreater(math.dist(normal.Center().toTuple(),flipped.Center().toTuple()),1e-5)
        opposite = rebuild(doc(*block(),dict(feature,face_ref=reference(faces[1]))))
        self.assertLess(math.dist(opposite.Center().toTuple(),flipped.Center().toTuple()),1e-7)
        angled = rebuild(doc(*block(),dict(feature,chamfer_mode='distance_angle',
                                          chamfer_angle=math.degrees(math.atan(2)))))
        self.assertAlmostEqual(angled.Volume(),79960)
        self.assertLess(math.dist(normal.Center().toTuple(),angled.Center().toTuple()),1e-7)
        for update in (dict(size2=0),dict(edge_refs=[]),dict(chamfer_mode='distance_angle',chamfer_angle=90),
                       dict(face_ref=reference(next(f for f in base.Faces() if not any(f.isSame(a) for a in faces))))):
            with self.assertRaises(ValueError):
                rebuild(doc(*block(),dict(feature,**update)))
        m=doc(*block(),feature);m['units']='in'
        m['parameters']={'d1':dict(feature='c',field='size',expression='2 mm'),
                         'd2':dict(feature='c',field='size2',expression='=d1*2')}
        self.assertAlmostEqual(rebuild(m).Volume(),79960)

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

    def test_timeline_prefix(self):
        m=doc(*block(),hole())
        m['units']='mm'
        m['parameters']={'d1':dict(feature='s',field='w',expression='=d2*100/6'),
                         'd2':dict(feature='h',field='diameter',expression='')}
        import copy
        original=copy.deepcopy(m)
        self.assertIsNone(preview(m,timeline_count=0)['properties'])
        self.assertIsNone(preview(m,timeline_count=1)['properties'])
        self.assertAlmostEqual(preview(m,timeline_count=2)['properties']['volume'],80000)
        self.assertAlmostEqual(preview(m,timeline_count=3)['properties']['volume'],80000-90*math.pi)
        self.assertEqual(m,original)
        for bad in (-1,4,1.5,True):
            with self.assertRaisesRegex(ValueError,'timeline position'):
                preview(m,timeline_count=bad)
        with self.assertRaisesRegex(ValueError,'one history preview mode'):
            preview(m,before_feature='h',timeline_count=2)
        with self.assertRaisesRegex(ValueError,'native solid part history'):
            preview(doc(dict(type='component',id='a',document=doc(*block()))),timeline_count=0)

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
