import unittest,math
from ezcad.kernel import rebuild,preview
import cadquery as cq

def rect(id='s',**kw):return dict(id=id,type='sketch',kind='rectangle',plane='XY',offset=0,x=0,y=0,w=40,h=20)|kw
def ext(id='e',sketch='s',**kw):return dict(id=id,type='extrude',sketch=sketch,distance=10)|kw
def doc(*f):return dict(version=1,units='mm',features=list(f))

class ConstructionBoolean(unittest.TestCase):
    def test_angled_datum_reuse(self):
        a=dict(id='d',type='datum_plane',plane='XY',offset=0,tilt_x=30)
        m=doc(a,rect(datum_ref='d'),ext())
        shape=rebuild(m)
        self.assertAlmostEqual(shape.Volume(),8000)
        self.assertAlmostEqual(shape.Center().y,-2.5)
        self.assertAlmostEqual(preview(m)['datums'][0]['normal'][2],math.sqrt(3)/2)
        a['tilt_x']=60;m['features'][0]=a
        self.assertAlmostEqual(rebuild(m).Center().z,2.5)
        a['suppressed']=True
        with self.assertRaisesRegex(ValueError,'earlier active'):rebuild(m)

    def test_point_axis_normal_plane(self):
        m=doc(dict(id='a',type='datum_point',position=[0,0,0]),dict(id='b',type='datum_point',position=[0,10,0]),
              dict(id='axis',type='datum_axis',start_ref='a',end_ref='b'),
              dict(id='p',type='datum_plane',axis_ref='axis',offset=5),
              rect(datum_ref='p'),ext())
        shape=rebuild(m)
        self.assertAlmostEqual(shape.Center().y,10)
        self.assertAlmostEqual(shape.Volume(),8000)
        self.assertEqual(len(preview(m)['construction']),3)

    def test_face_sketch_tracks_source(self):
        m=doc(rect(),ext())
        ref=next(f['ref'] for f in preview(m)['face_meshes'] if f['ref'].get('topology',{}).get('role')==['mid','mid','max'])
        m['features'] += [rect('p',w=10,h=10,face_source='e',sketch_face=ref),ext('e2','p',distance=5)]
        self.assertAlmostEqual(rebuild(m).Volume(),8500)
        m['features'][1]['distance']=20
        shape=rebuild(m)
        self.assertAlmostEqual(shape.Volume(),16500)
        self.assertAlmostEqual(shape.BoundingBox().zmax,25)

    def test_boolean_operands_preserve_other_body(self):
        for op,volume in [('union',12000),('cut',4000),('intersection',4000)]:
            m=doc(rect(),ext(operation='new_body'),rect('s2',x=20),ext('e2','s2',operation='new_body'),
                  rect('s3',x=100,w=10,h=10),ext('e3','s3',operation='new_body'),
                  dict(id='b',type='body_boolean',target='e',tool='e2',operation=op))
            solid=rebuild(m)
            self.assertTrue(solid.isValid())
            self.assertAlmostEqual(solid.Volume(),volume+1000)
            self.assertEqual(len(solid.Solids()),2)
        m['features'][-1]['tool']='e'
        with self.assertRaisesRegex(ValueError,'distinct'):rebuild(m)
