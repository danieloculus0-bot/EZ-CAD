import copy
import math
import unittest
import numpy as np
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.mechanisms import inverse_kinematics, sequence
from ezcad.agent import execute


def part(id,parent=None,t=(0,0,0),j=None):
    return dict(id=id,type='component',parent=parent,tx=t[0],ty=t[1],tz=t[2],document={'version':1,'units':'mm','features':[dict(id='s',type='sketch',kind='circle',plane='XY',x=0,y=0,r=1),dict(id='e',type='extrude',sketch='s',distance=2)]},joint=j or {'kind':'fixed'})


def coord(t,r):return dict(translation_mm=t,rotation_deg=r)


def fixture():
    return dict(version=1,units='mm',features=[part('base'),part('c','base',(0,0,10),dict(kind='cylindrical',axis=[0,0,1],pivot=[0,0,10],value=coord(0,0),min=coord(-5,-90),max=coord(20,90))),part('tip','c',(10,0,0),dict(kind='slider',axis=[1,0,0],value=0,min=0,max=10))])


class MixedJointIK(unittest.TestCase):
    def test_mixed_ik_and_sequence(self):
        model=fixture();before=copy.deepcopy(model);a=Assembly(model,rebuild)
        target=[7.5,15*math.sin(math.pi/3),17]
        r=execute(dict(version=1,operation='inverse_kinematics',model=model,parameters=dict(tip='tip',point=[0,0,0],target=target,joints=['c','tip'],tolerance=1e-6)))
        self.assertTrue(r['passed']);self.assertEqual(r['coordinate_count'],3)
        np.testing.assert_allclose([r['joint_values']['c']['translation_mm'],r['joint_values']['c']['rotation_deg'],r['joint_values']['tip']],[7,60,5],atol=1e-5)
        self.assertTrue(a.compound(r['joint_values']).isValid());self.assertEqual(model,before)
        seq=sequence(a,[dict(time=0,joints={'c':coord(0,0),'tip':0}),dict(time=1,joints=r['joint_values'])],5)
        self.assertTrue(seq['passed'])
        np.testing.assert_allclose([seq['frames'][2]['joints']['c']['translation_mm'],seq['frames'][2]['joints']['c']['rotation_deg'],seq['frames'][2]['joints']['tip']],[3.5,30,2.5],atol=1e-5)
        bad=inverse_kinematics(a,'tip',[0,0,0],[100,0,100],['c','tip'])
        self.assertFalse(bad['passed'])
        self.assertAlmostEqual(bad['joint_values']['c']['translation_mm'],20,places=5)
        self.assertAlmostEqual(bad['joint_values']['tip'],10,places=5)

    def test_locked_coordinate_and_coupled_travel(self):
        m=fixture();m['features'][1]['joint']['min']['rotation_deg']=0;m['features'][1]['joint']['max']['rotation_deg']=0
        r=inverse_kinematics(Assembly(m,rebuild),'tip',[0,0,0],[13,0,15],['c','tip'],1e-6)
        self.assertTrue(r['passed']);self.assertEqual(r['coordinate_count'],2)
        self.assertEqual(r['joint_values']['c']['rotation_deg'],0)
        b=part('driver','base',(10,0,10),dict(kind='revolute',axis=[0,0,1],pivot=[0,0,10],value=0,min=0,max=90))
        s=part('nut','driver',(0,0,10),dict(kind='slider',axis=[0,0,1],value=0,min=0,max=2,coupling=dict(kind='screw',source='driver',lead=36,sign=1)))
        a=Assembly(dict(version=1,features=[part('base'),b,s]),rebuild)
        r=inverse_kinematics(a,'driver',[0,0,0],[0,10,10],['driver'])
        self.assertFalse(r['passed']);self.assertAlmostEqual(r['joint_values']['driver'],20,places=5)
