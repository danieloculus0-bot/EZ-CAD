import unittest
from ezcad.kernel import rebuild
from ezcad.motion import Assembly, scan, collisions
from ezcad.agent import execute


def part():
    return {'version':1,'features':[{'type':'sketch','id':'s','kind':'rectangle','x':0,'y':0,'w':10,'h':10},{'type':'extrude','id':'e','sketch':'s','distance':10}]}


def assembly(kind='revolute'):
    return {'version':1,'features':[{'id':'base','type':'component','document':part()}, {'id':'arm','type':'component','document':part(),'parent':'base','tx':20,'joint':{'kind':kind,'axis':[0,0,1] if kind=='revolute' else [1,0,0],'pivot':[0,0,0],'min':-90,'max':90,'value':0}}]}

class Motion(unittest.TestCase):
    def test_revolute(self):
        a=Assembly(assembly(),rebuild);s=a.pose({'arm':90})['arm'];self.assertAlmostEqual(s.Center().x,0);self.assertAlmostEqual(s.Center().y,20);self.assertAlmostEqual(s.Volume(),1000)
    def test_slider_collision(self):
        a=Assembly(assembly('slider'),rebuild);r=scan(a,'arm',0,-20,5);self.assertFalse(r['passed']);self.assertEqual([f['value'] for f in r['frames'] if f['interferences']],[-15,-20]);self.assertAlmostEqual(r['frames'][-1]['interferences'][0]['volume_mm3'],1000)
    def test_chain(self):
        m=assembly();m['features'].append({'id':'tip','type':'component','document':part(),'parent':'arm','tx':10});s=Assembly(m,rebuild).pose({'arm':90})['tip'];self.assertAlmostEqual(s.Center().x,0);self.assertAlmostEqual(s.Center().y,30)
    def test_omitted_slider_limits_are_not_angle_limits(self):
        m=assembly('slider')
        joint=m['features'][1]['joint']
        del joint['min']; del joint['max']
        a=Assembly(m,rebuild)
        self.assertAlmostEqual(a.pose({'arm':254})['arm'].Center().x,274)
        self.assertAlmostEqual(a.pose({'arm':-254})['arm'].Center().x,-234)
        joint['max']=25.4
        with self.assertRaisesRegex(ValueError,'outside limits'):
            Assembly(m,rebuild).pose({'arm':26})
        m=assembly()
        del m['features'][1]['joint']['min']; del m['features'][1]['joint']['max']
        with self.assertRaisesRegex(ValueError,'outside limits'):
            Assembly(m,rebuild).pose({'arm':181})

    def test_limits(self):
        a=Assembly(assembly(),rebuild)
        with self.assertRaises(ValueError):a.pose({'arm':91})
        with self.assertRaises(ValueError):scan(a,'arm',0,90,102)
    def test_persistence(self):
        m=assembly();m['features'][1]['joint']['value']=90;s=rebuild(m);self.assertAlmostEqual(s.Volume(),2000);self.assertAlmostEqual(s.BoundingBox().ymax,25)
    def test_bad_parent(self):
        m=assembly();m['features'][1]['parent']='arm'
        with self.assertRaises(ValueError):rebuild(m)
    def test_agent(self):
        r=execute({'version':1,'operation':'motion_scan','model':assembly('slider'),'driver':'arm','start':0,'end':-20,'samples':5});self.assertFalse(r['passed']);self.assertTrue(r['sampled_only'])
