import math, tempfile, unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, preview, export_model

def model(*features): return dict(version=1,features=list(features))
def rect(id='s',**kw): return dict(type='sketch',id=id,kind='rectangle',x=0,y=0,w=40,h=20)|kw
def ext(id='e',sketch='s',**kw): return dict(type='extrude',id=id,sketch=sketch,distance=10)|kw
class Geometry(unittest.TestCase):
    def test_extrude(self): self.assertAlmostEqual(rebuild(model(rect(),ext())).Volume(),8000)
    def test_edit_rebuild(self): self.assertAlmostEqual(rebuild(model(rect(w=50),ext())).Volume(),10000)
    def test_cut(self):
        s=dict(type='sketch',id='c',kind='circle',x=0,y=0,r=4)
        self.assertAlmostEqual(rebuild(model(rect(),ext(),s,ext('cut','c',operation='cut'))).Volume(),8000-math.pi*16*10)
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
    def test_missing_dependencies_explain_recovery(self):
        for features, label in [
            ([rect(suppressed=True), ext()], 'Sketch'),
            ([rect(), dict(type='sweep', id='sw', sketch='s', path_id='deleted')], 'Sweep path'),
            ([rect(), ext(), dict(type='linear_pattern', id='p', source='deleted')], 'Pattern or mirror source'),
            ([rect(), dict(type='loft', id='l', sections=['s', 'deleted'])], 'Loft section')
        ]:
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, label + ' reference.*earlier active feature'):
                rebuild(model(*features))

    def test_suppression(self):self.assertIsNone(rebuild(model(rect(),ext(suppressed=True))))
if __name__=='__main__':unittest.main()

class NativeRigidPlacement(unittest.TestCase):
    def move(self,**kw):
        return dict(type='move_copy',id='m',action='move',pivot='origin',tx=0,ty=0,tz=0,rx=0,ry=0,rz=0)|kw

    def test_move_rotate_equation_edit_and_step(self):
        import json
        doc=model(rect(),ext(),self.move(rz=90,ty=50))
        doc['units']='in'
        doc['parameters']={'width':{'feature':'s','field':'w','expression':'1 1/2 in'},
                           'shift':{'feature':'m','field':'tx','expression':'=width*2'}}
        solid=rebuild(json.loads(json.dumps(doc)))
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(),38.1*20*10,places=5)
        self.assertAlmostEqual(solid.Center().x,76.2,places=5)
        self.assertAlmostEqual(solid.Center().y,50,places=5)
        self.assertAlmostEqual(solid.BoundingBox().xlen,20,places=5)
        self.assertAlmostEqual(solid.BoundingBox().ylen,38.1,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'moved.step'
            export_model(doc,path,'STEP')
            imported=cq.importers.importStep(str(path)).val()
            self.assertAlmostEqual(imported.Volume(),solid.Volume(),places=5)
            self.assertAlmostEqual(imported.Center().x,76.2,places=5)
        doc['parameters']['width']['expression']='2 in'
        self.assertAlmostEqual(rebuild(doc).Center().x,101.6,places=5)

    def test_copy_is_independent_and_rejects_overlap_touching(self):
        doc=model(rect(),ext(),self.move(action='copy',tx=60))
        solid=rebuild(doc)
        self.assertEqual(len(solid.Solids()),2)
        self.assertAlmostEqual(solid.Volume(),16000,places=5)
        self.assertEqual(sorted(round(b.Center().x,6) for b in solid.Solids()),[0,60])
        for shift in (0,20,40):
            with self.subTest(shift=shift),self.assertRaisesRegex(ValueError,'separated|overlaps'):
                rebuild(model(rect(),ext(),self.move(action='copy',tx=shift)))
        doc['features'].append(self.move(id='m2',action='copy',tx=200))
        with self.assertRaisesRegex(ValueError,'exactly one'):
            rebuild(doc)

    def test_center_rotation_and_suppress(self):
        doc=model(rect(x=10,y=20),ext(),self.move(pivot='center',rz=90))
        shape=rebuild(doc)
        self.assertAlmostEqual(shape.Center().x,10)
        self.assertAlmostEqual(shape.Center().y,20)
        self.assertAlmostEqual(shape.BoundingBox().xlen,20)
        doc['features'][-1]['suppressed']=True
        self.assertAlmostEqual(rebuild(doc).BoundingBox().xlen,40)

class ExtrusionExtents(unittest.TestCase):
    def test_two_sided_all_planes_and_symmetric(self):
        for plane in ('XY','XZ','YZ'):
            for mode,front,back,expected_center,total in (
                    ('two_sided',12,3,9.5,15),
                    ('symmetric',16,0,5,16)):
                with self.subTest(plane=plane,mode=mode):
                    doc=model(rect(plane=plane,offset=5),ext(extent=mode,distance=front,back_distance=back))
                    solid=rebuild(doc)
                    self.assertTrue(solid.isValid())
                    self.assertAlmostEqual(solid.Volume(),40*20*total,places=5)
                    normal=cq.Plane.named(plane).zDir
                    self.assertAlmostEqual(solid.Center().dot(normal),expected_center,places=5)

    def test_equations_persistent_edge_and_step(self):
        import json
        doc=model(rect(),ext(extent='two_sided',distance=10,back_distance=5))
        ref=next(r for r in preview(doc)['edge_refs'] if r['topology']['role']==['min','max','mid'])
        doc['features'].append(dict(id='c',type='chamfer',size=1,edge_refs=[ref]))
        doc['units']='in'
        doc['parameters']={'front':dict(feature='e',field='distance',expression='1/2 in'),
                           'back':dict(feature='e',field='back_distance',expression='=front/2')}
        expected=40*20*19.05-.5*19.05
        shape=rebuild(json.loads(json.dumps(doc)))
        self.assertAlmostEqual(shape.Volume(),expected,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'two-sided.step'
            export_model(doc,p,'STEP')
            self.assertAlmostEqual(cq.importers.importStep(str(p)).val().Volume(),expected,places=5)

    def test_bidirectional_cut_and_invalid_inputs(self):
        doc=model(rect(),ext(),dict(id='h',type='sketch',kind='circle',x=0,y=0,r=3,offset=5),
                  ext('cut','h',operation='cut',extent='two_sided',distance=6,back_distance=6))
        self.assertAlmostEqual(rebuild(doc).Volume(),8000-90*math.pi,places=5)
        for kwargs in (dict(extent='symmetric',distance=-1),dict(extent='two_sided',back_distance=0),dict(extent='unknown')):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                rebuild(model(rect(),ext(**kwargs)))

class AdvancedNativeFeatures(unittest.TestCase):
    def test_taper_and_angled_plane(self):
        import math
        a=math.tan(math.radians(5))
        expected=8000-6000*a+4000/3*a*a
        for plane in ('XY','XZ','YZ'):
            shape=rebuild(model(rect(plane=plane),ext(taper=5)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),expected,places=4)
        shape=rebuild(model(rect(tilt_x=30),ext()))
        self.assertAlmostEqual(shape.Volume(),8000,places=5)
        self.assertAlmostEqual(shape.Center().y,-2.5,places=5)
        self.assertAlmostEqual(shape.Center().z,5*math.cos(math.radians(30)),places=5)

    def test_through_all_and_parallel_face(self):
        base=model(rect(),ext())
        bore=dict(id='h',type='sketch',kind='circle',x=0,y=0,r=3,offset=5)
        cut=ext('cut','h',operation='cut',extent='through_all',direction='both')
        base['features'] += [bore,cut]
        self.assertAlmostEqual(rebuild(base).Volume(),8000-90*math.pi,places=5)
        base=model(rect(),ext())
        top=next(f['ref'] for f in preview(base)['face_meshes'] if f['ref']['topology']['role']==['mid','mid','max'])
        bore['offset']=0
        base['features'] += [bore,ext('cut','h',operation='cut',extent='to_face',termination_face=top)]
        self.assertAlmostEqual(rebuild(base).Volume(),8000-90*math.pi,places=5)

    def test_unequal_chamfer(self):
        base=model(rect(),ext())
        data=preview(base)
        edge=next(r for r in data['edge_refs'] if r['topology']['role']==['min','max','mid'])
        face=next(f['ref'] for f in data['face_meshes'] if f['ref']['topology']['role']==['min','mid','mid'])
        base['features'].append(dict(id='c',type='chamfer',chamfer_mode='two_distance',size=2,second_size=3,edge_refs=[edge],chamfer_face=face))
        shape=rebuild(base)
        self.assertAlmostEqual(shape.Volume(),7970,places=5)
        base['features'][0]['w']=50
        self.assertAlmostEqual(rebuild(base).Volume(),9970,places=5)
