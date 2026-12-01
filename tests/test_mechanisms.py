import math, unittest
from ezcad.kernel import rebuild
from ezcad.motion import Assembly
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
    def test_fourbar(self):
        r=fourbar(40,10,40,10,60);self.assertTrue(r['passed']);p,a,b,d=r['joints_mm'];self.assertAlmostEqual(math.dist(a,b),40);self.assertAlmostEqual(math.dist(b,d),10);self.assertFalse(fourbar(100,10,20,20,0)['passed'])
    def test_ik(self):
        a=Assembly(assembly(),rebuild);r=inverse_kinematics(a,'arm',[0,0,0],[0,20,0],['arm']);self.assertTrue(r['passed']);self.assertAlmostEqual(r['joint_values']['arm'],90,places=3)
        self.assertFalse(inverse_kinematics(a,'arm',[0,0,0],[0,50,0],['arm'])['passed'])
    def test_sequence(self):
        a=Assembly(assembly('slider'),rebuild);r=sequence(a,[{'time':0,'joints':{'arm':0}},{'time':1,'joints':{'arm':-20}}],5);self.assertEqual(len(r['frames']),5);self.assertFalse(r['passed']);self.assertEqual(r['frames'][-1]['time'],1)
    def test_envelope(self):
        a=Assembly(assembly('slider'),rebuild);r=swept_envelope(a,'arm',[{'arm':0},{'arm':-10},{'arm':-20}],['base']);self.assertAlmostEqual(r['volume_mm3'],3000);self.assertAlmostEqual(r['interferences'][0]['volume_mm3'],1000);self.assertTrue(r['sampled_only'])
