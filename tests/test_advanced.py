import math, unittest
from ezcad.kernel import rebuild
from ezcad.advanced import path_points, path_wire
import cadquery as cq

def model(*f): return {'version':1,'features':list(f)}
def circle(i,r,z=0): return dict(type='sketch',id=i,kind='circle',x=0,y=0,r=r,offset=z)
def path(i,pts,curve='polyline'): return dict(type='path',id=i,path=pts,curve=curve)
def sweep(**kw): return dict(type='sweep',id='sweep',sketch='a',path_id='p')|kw
class Advanced(unittest.TestCase):
    def test_reusable_path(self):
        for length in (20,40):
            s=rebuild(model(circle('a',2),path('p',[[0,0,0],[0,0,length]]),sweep()))
            self.assertAlmostEqual(s.Volume(),math.pi*4*length)
    def test_spline(self):
        p=path('p',[[0,0,0],[0,0,20],[15,0,40],[30,0,45]],'spline')
        s=rebuild(model(circle('a',2),p,sweep()))
        self.assertTrue(s.isValid())
        self.assertAlmostEqual(s.Volume(),path_wire(cq.Plane.XY(),p).Length()*math.pi*4,delta=.1)
    def test_missing_path(self):
        with self.assertRaises(ValueError): rebuild(model(circle('a',2),sweep()))
    def test_loft(self):
        for r in (5,8):
            s=rebuild(model(circle('a',10),circle('b',r,30),dict(type='loft',id='l',sections=['a','b'])))
            self.assertAlmostEqual(s.Volume(),math.pi*10*(100+10*r+r*r))
    def test_bad_loft(self):
        with self.assertRaises(ValueError): rebuild(model(circle('a',10),dict(type='loft',id='l',sections=['a','a'])))
    def test_profiles(self):
        for kind,area in [('ellipse',math.pi*10*5),('slot',10*10+math.pi*25)]:
            s=dict(type='sketch',id='a',kind=kind,x=2,y=3,w=20,h=10,rotation=30)
            self.assertAlmostEqual(rebuild(model(s,dict(type='extrude',id='e',sketch='a',distance=10))).Volume(),area*10)
