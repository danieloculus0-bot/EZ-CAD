import math, unittest
from ezcad.kernel import rebuild
from ezcad.motion import Assembly, scan
from ezcad.mechanisms import coupling_factor, fourbar, inverse_kinematics, sequence, swept_envelope
from test_motion import assembly, part

class Mechanisms(unittest.TestCase):
    def test_couplings(self):
        self.assertEqual(coupling_factor(dict(kind='gear',driver_teeth=24,driven_teeth=48),'revolute','revolute'),-.5)
        self.assertAlmostEqual(coupling_factor(dict(kind='rack',pitch_radius=10),'revolute','slider')*180,10*math.pi)
        self.assertEqual(coupling_factor(dict(kind='screw',lead=4),'revolute','slider')*360,4)
        m=assembly();m['features'].append(dict(type='component',id='driven',document=part(),parent='base',tx=40,joint=dict(kind='revolute',axis=[0,0,1],value=0,min=-90,max=90,coupling=dict(kind='gear',source='arm',driver_teeth=24,driven_teeth=48))))
        a=Assembly(m,rebuild);_,q=a.frames({'arm':60});self.assertEqual(q['driven'],-30)
        with self.assertRaises(ValueError):a.frames({'driven':10})
    def test_coupled_travel_chain_and_ik(self):
        m=assembly()
        m['features'].append(dict(type='component',id='gear',document=part(),parent='base',tx=40,
            joint=dict(kind='revolute',min=-30,max=30,coupling=dict(kind='ratio',source='arm',ratio=-0.5,offset=5))))
        m['features'].append(dict(type='component',id='nut',document=part(),parent='base',tx=70,
            joint=dict(kind='slider',axis=[1,0,0],min=-1,max=2,coupling=dict(kind='screw',source='gear',lead=36))))
        a=Assembly(m,rebuild)
        self.assertEqual(a.travel_limits('arm'),(-30,30))
        for angle in (-30,30):
            _,q=a.frames({'arm':angle})
            self.assertAlmostEqual(q['nut'],2 if angle==-30 else -1)
        self.assertEqual(len(scan(a,'arm',-30,30,3)['frames']),3)
        with self.assertRaisesRegex(ValueError,'outside limits'):
            scan(a,'arm',0,31,3)
        with self.assertRaisesRegex(ValueError,'independent'):
            a.travel_limits('gear')
        r=inverse_kinematics(a,'arm',[0,0,0],[0,20,0],['arm'])
        self.assertFalse(r['passed'])
        self.assertAlmostEqual(r['joint_values']['arm'],30,places=3)
        t=math.radians(20)
        r=inverse_kinematics(a,'arm',[0,0,0],[20*math.cos(t),20*math.sin(t),0],['arm'])
        self.assertTrue(r['passed'])
        self.assertAlmostEqual(r['joint_values']['arm'],20,places=3)

    def test_zero_ratio_travel(self):
        m=assembly()
        joint=dict(kind='revolute',min=-10,max=10,coupling=dict(kind='ratio',source='arm',ratio=0,offset=5))
        m['features'].append(dict(type='component',id='driven',document=part(),parent='base',tx=40,joint=joint))
        self.assertEqual(Assembly(m,rebuild).travel_limits('arm'),(-90,90))
        joint['coupling']['offset']=15
        with self.assertRaisesRegex(ValueError,'No feasible'):
            Assembly(m,rebuild).travel_limits('arm')

    def test_fourbar(self):
        r=fourbar(40,10,40,10,60);self.assertTrue(r['passed']);p,a,b,d=r['joints_mm'];self.assertAlmostEqual(math.dist(a,b),40);self.assertAlmostEqual(math.dist(b,d),10);self.assertFalse(fourbar(100,10,20,20,0)['passed'])
    def test_ik(self):
        a=Assembly(assembly(),rebuild);r=inverse_kinematics(a,'arm',[0,0,0],[0,20,0],['arm']);self.assertTrue(r['passed']);self.assertAlmostEqual(r['joint_values']['arm'],90,places=3)
        self.assertFalse(inverse_kinematics(a,'arm',[0,0,0],[0,50,0],['arm'])['passed'])
    def test_sequence(self):
        a=Assembly(assembly('slider'),rebuild);r=sequence(a,[{'time':0,'joints':{'arm':0}},{'time':1,'joints':{'arm':-20}}],5);self.assertEqual(len(r['frames']),5);self.assertFalse(r['passed']);self.assertEqual(r['frames'][-1]['time'],1)
    def test_envelope(self):
        a=Assembly(assembly('slider'),rebuild);r=swept_envelope(a,'arm',[{'arm':0},{'arm':-10},{'arm':-20}],['base']);self.assertAlmostEqual(r['volume_mm3'],3000);self.assertAlmostEqual(r['interferences'][0]['volume_mm3'],1000);self.assertTrue(r['sampled_only'])
