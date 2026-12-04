import math, tempfile, unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, preview, export_model

def model(*features): return dict(version=1,features=list(features))
def rect(id='s',**kw): return dict(type='sketch',id=id,kind='rectangle',x=0,y=0,w=40,h=20)|kw
def ext(id='e',sketch='s',**kw): return dict(type='extrude',id=id,sketch=sketch,distance=10)|kw
class Geometry(unittest.TestCase):
    def test_extrude(self): self.assertAlmostEqual(rebuild(model(rect(),ext())).Volume(),8000)
    def test_symmetric_extrusion(self):
        for plane, coordinate, normal in [('XY', 2, 5), ('XZ', 1, -5), ('YZ', 0, 5)]:
            with self.subTest(plane=plane):
                s = rebuild(model(rect(plane=plane, offset=5), ext(extent='symmetric')))
                self.assertTrue(s.isValid())
                self.assertEqual(len(s.Solids()), 1)
                self.assertAlmostEqual(s.Volume(), 8000)
                self.assertAlmostEqual(s.Center().toTuple()[coordinate], normal)
                bb = s.BoundingBox()
                self.assertAlmostEqual((bb.xlen, bb.ylen, bb.zlen)[coordinate], 10)
        self.assertAlmostEqual(rebuild(model(rect(), ext(distance=-10))).Center().z, -5)
        for extent, distance in [('symmetric', -10), ('symmetric', 0), ('unknown', 10)]:
            with self.subTest(extent=extent, distance=distance), self.assertRaises(ValueError):
                rebuild(model(rect(), ext(extent=extent, distance=distance)))
        bore = dict(type='sketch', id='bore', kind='circle', x=0, y=0, r=4, offset=5)
        part = rebuild(model(rect(), ext(), bore, ext('cut', 'bore', extent='symmetric', operation='cut')))
        self.assertAlmostEqual(part.Volume(), 8000 - math.pi * 16 * 10)
        m = model(rect(), ext(extent='symmetric'))
        m['units'] = 'in'
        m['parameters'] = {'d1': dict(feature='e', field='distance', expression='1/2 in')}
        self.assertAlmostEqual(rebuild(m).Volume(), 40 * 20 * 12.7)
    def test_two_sided_extrusion(self):
        for plane, coordinate, center in [('XY', 2, 8), ('XZ', 1, -8), ('YZ', 0, 8)]:
            with self.subTest(plane=plane):
                solid = rebuild(model(rect(plane=plane, offset=5),
                    ext(extent='two_sides', distance=10, reverse_distance=4)))
                self.assertTrue(solid.isValid())
                self.assertEqual(len(solid.Solids()), 1)
                self.assertAlmostEqual(solid.Volume(), 11200)
                self.assertAlmostEqual(solid.Center().toTuple()[coordinate], center)
        m = model(rect(), ext(extent='two_sides', distance=10, reverse_distance=4))
        m['units'] = 'in'
        m['parameters'] = {'d1': dict(feature='e', field='distance', expression='1/2 in'),
                           'd2': dict(feature='e', field='reverse_distance', expression='=d1/2')}
        self.assertAlmostEqual(rebuild(m).Volume(), 800 * 19.05)
        for forward, reverse in [(0, 4), (-10, 4), (10, 0), (10, -4)]:
            with self.assertRaises(ValueError):
                rebuild(model(rect(), ext(extent='two_sides', distance=forward, reverse_distance=reverse)))

    def test_tapered_extrusion(self):
        angle = 5
        slope = math.tan(math.radians(angle))
        expected = lambda d: 800*d - 60*slope*d*d + 4*slope*slope*d**3/3
        for distance in (10, -10):
            solid = rebuild(model(rect(), ext(distance=distance, taper=angle)))
            self.assertTrue(solid.isValid())
            self.assertAlmostEqual(solid.Volume(), expected(10), places=5)
        solid = rebuild(model(rect(), ext(extent='two_sides', distance=10, reverse_distance=4, taper=angle)))
        self.assertEqual(len(solid.Solids()), 1)
        self.assertAlmostEqual(solid.Volume(), expected(10)+expected(4), places=5)
        solid = rebuild(model(rect(), ext(extent='symmetric', distance=10, taper=angle)))
        self.assertAlmostEqual(solid.Volume(), 2*expected(5), places=5)
        expanded = rebuild(model(rect(), ext(taper=-angle)))
        self.assertTrue(expanded.isValid())
        self.assertGreater(expanded.Volume(), 8000)
        for invalid in (90, -90, float('nan')):
            with self.assertRaises(ValueError):
                rebuild(model(rect(), ext(taper=invalid)))
        annular = dict(type='sketch',id='p',kind='polygon',
                       points=[[0,0],[20,0],[20,20],[0,20]],
                       holes=[[[5,5],[5,15],[15,15],[15,5]]])
        self.assertAlmostEqual(rebuild(model(annular, ext(sketch='p'))).Volume(), 3000)
        with self.assertRaises(ValueError):
            rebuild(model(annular, ext(sketch='p',taper=5)))

    def test_associative_offset_planes(self):
        for base, axis, sign in [('XY',2,1),('XZ',1,-1),('YZ',0,1)]:
            with self.subTest(plane=base):
                d=dict(id='d',type='datum_plane',base_plane=base,offset=25.4)
                child=dict(id='d2',type='datum_plane',datum_ref='d',offset=12.7)
                sketch=rect(datum_ref='d2',offset=2.54)
                m=model(d,child,sketch,ext())
                solid=rebuild(m)
                self.assertAlmostEqual(solid.Volume(),8000)
                self.assertAlmostEqual(solid.Center().toTuple()[axis],sign*45.64)
                d['offset']=50.8
                self.assertAlmostEqual(rebuild(m).Center().toTuple()[axis],sign*71.04)
                self.assertAlmostEqual(preview(m)['datums'][1]['offset'],63.5)
                self.assertEqual(sketch['offset'],2.54)
                self.assertIsNone(preview(m,timeline_count=2)['properties'])
                for bad in (model(sketch,d,child,ext()),model(d,dict(child,suppressed=True),sketch,ext()),model(child,d,sketch,ext())):
                    with self.assertRaises(ValueError):
                        rebuild(bad)
        m=model(dict(id='d',type='datum_plane',base_plane='XY',offset=0),
                rect(datum_ref='d'),ext())
        m['units']='in'
        m['parameters']={'d1':dict(feature='d',field='offset',expression='1 1/2 in')}
        self.assertAlmostEqual(rebuild(m).Center().z,43.1)
    def test_edit_rebuild(self): self.assertAlmostEqual(rebuild(model(rect(w=50),ext())).Volume(),10000)
    def test_cut(self):
        s=dict(type='sketch',id='c',kind='circle',x=0,y=0,r=4)
        self.assertAlmostEqual(rebuild(model(rect(),ext(),s,ext('cut','c',operation='cut'))).Volume(),8000-math.pi*16*10)
    def test_intersect(self):
        tool=rect('t',x=15,w=30,h=20,offset=5)
        feature=ext('i','t',distance=10,operation='intersect')
        m=model(rect(),ext(),tool,feature)
        solid=rebuild(m)
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(),2000)
        self.assertEqual(len(solid.Solids()),1)
        self.assertAlmostEqual(rebuild(model(rect(),ext(),tool,dict(feature,suppressed=True))).Volume(),8000)
        self.assertAlmostEqual(rebuild(model(rect(),ext(),dict(tool,x=5),feature)).Volume(),3000)
        for invalid in (
            model(tool,feature),
            model(rect(),ext(),dict(tool,x=100),feature),
            model(rect(),ext(),dict(tool,offset=10),feature),
            model(rect(),ext(),tool,feature,dict(id='p',type='linear_pattern',source='i',axis='X',count=2,spacing=1)),
        ):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                rebuild(invalid)

    def test_revolve(self):
        a=rect(x=20,w=10,h=20)
        b=dict(type='revolve',id='r',sketch='s',angle=360)
        self.assertAlmostEqual(rebuild(model(a,b)).Volume(),math.pi*(25**2-15**2)*20)
    def test_sweep_straight(self):
        a=dict(type='sketch',id='s',kind='circle',x=12,y=3,r=2,plane='XZ',offset=5)
        f=dict(type='sweep',id='sw',sketch='s',path=[[0,0,0],[0,0,30]])
        self.assertAlmostEqual(rebuild(model(a,f)).Volume(),math.pi*4*30)
    def test_sweep_corner(self):
        a=dict(type='sketch',id='s',kind='circle',x=0,y=0,r=2)
        f=dict(type='sweep',id='sw',sketch='s',path=[[0,0,0],[0,0,20],[30,0,20]])
        b=rebuild(model(a,f)); self.assertTrue(b.isValid()); self.assertAlmostEqual(b.Volume(),math.pi*4*50)
        self.assertTrue(rebuild(model(a,{**f,'transition':'round'})).isValid())
    def test_sweep_cut(self):
        a=dict(type='sketch',id='c',kind='circle',x=0,y=0,r=2)
        f=dict(type='sweep',id='sw',sketch='c',operation='cut',path=[[0,0,0],[0,0,10]])
        self.assertAlmostEqual(rebuild(model(rect(),ext(),a,f)).Volume(),8000-math.pi*4*10)
    def test_invalid_sweep(self):
        for path in [None,[[1,0,0],[1,0,10]],[[0,0,0],[10,0,0]],[[0,0,0],[0,0,0]],[[0,0,0],[0,0,10],[0,0,0]]]:
            with self.subTest(path=path),self.assertRaises(ValueError):
                rebuild(model(rect(),dict(type='sweep',id='sw',sketch='s',path=path)))
    def test_round_and_bevel(self):
        for t in ['fillet','chamfer']:
            with self.subTest(t=t):
                a=rebuild(model(rect(),ext(),dict(type=t,id='f',size=2,edges='vertical')))
                self.assertTrue(a.isValid()); self.assertLess(a.Volume(),8000)
    def test_uniform_scale(self):
        for pivot, expected in [('origin', (20,0,10)), ('center', (10,0,5))]:
            with self.subTest(pivot=pivot):
                f=dict(type='scale',id='scale',factor=2,pivot=pivot)
                a=rebuild(model(rect(x=10),ext(),f))
                self.assertTrue(a.isValid())
                self.assertAlmostEqual(a.Volume(),64000)
                for actual, target in zip(a.Center().toTuple(),expected):
                    self.assertAlmostEqual(actual,target)
                self.assertAlmostEqual(rebuild(model(rect(x=10),ext(),dict(f,suppressed=True))).Volume(),8000)
        for factor in (0,-1,float('nan')):
            with self.assertRaises(ValueError):
                rebuild(model(rect(),ext(),dict(type='scale',id='scale',factor=factor)))
    def test_shell(self):
        a=rebuild(model(rect(),ext(),dict(type='shell',id='f',size=1,side='top')))
        self.assertAlmostEqual(a.Volume(),8000-38*18*9)
    def test_polygon(self):
        a=dict(type='sketch',id='s',kind='polygon',points=[[0,0],[10,0],[0,10]])
        self.assertAlmostEqual(rebuild(model(a,ext())).Volume(),500)
    def test_bad(self):
        for m in [model(rect(w=-1),ext()),model(rect(),ext(distance=0)),model(ext()),model(rect(),ext(),dict(id='f',type='fillet',size=500,edges='vertical'))]:
            with self.subTest(m=m),self.assertRaises(ValueError):rebuild(m)
    def test_empty(self):self.assertIsNone(preview(model())['properties'])
    def test_export(self):
        m=model(rect(),ext())
        with tempfile.TemporaryDirectory() as d:
            for f in ['STEP','STL','SVG','DXF']:
                p=Path(d)/('part.'+f.lower());export_model(m,p,f,'s');self.assertGreater(p.stat().st_size,100)
                if f=='STEP':self.assertAlmostEqual(cq.importers.importStep(str(p)).val().Volume(),8000)
    def test_suppression(self):self.assertIsNone(rebuild(model(rect(),ext(suppressed=True))))
if __name__=='__main__':unittest.main()
