import copy
import math
import unittest
import numpy as np
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.mechanisms import inverse_kinematics
from ezcad.cartesian_motion import follow
from ezcad.agent import execute


def part(id,parent=None,t=(0,0,0),j=None):
    return dict(id=id,type='component',parent=parent,tx=t[0],ty=t[1],tz=t[2],document={'version':1,'units':'mm','features':[dict(id='s',type='sketch',kind='circle',plane='XY',x=0,y=0,r=1),dict(id='e',type='extrude',sketch='s',distance=2)]},joint=j or {'kind':'fixed'})


def coord(t,r):return dict(translation_mm=t,rotation_deg=r)


def fixture():
    return dict(version=1,units='mm',features=[part('base'),part('x','base',(0,0,10),dict(kind='slider',axis=[1,0,0],min=0,max=20,value=0)),part('y','x',(0,0,10),dict(kind='slider',axis=[0,1,0],min=0,max=20,value=0)),part('tip','y',(0,0,10),dict(kind='cylindrical',axis=[0,0,1],pivot=[0,0,10],min=coord(-5,-360),max=coord(20,360),value=coord(0,0)))])


class CartesianMotion(unittest.TestCase):
    def test_pose_ik_and_unreachable_orientation(self):
        m=fixture();before=copy.deepcopy(m);a=Assembly(m,rebuild);js=['x','y','tip'];goal=[10,5,37]
        fit=execute(dict(version=1,operation='inverse_kinematics',model=m,parameters=dict(tip='tip',point=[0,0,0],target=goal,joints=js,tolerance=1e-7,orientation_deg=[0,0,60],orientation_tolerance_deg=1e-6)))
        self.assertTrue(fit['passed']);self.assertEqual(fit['coordinate_count'],4)
        np.testing.assert_allclose([fit['joint_values']['x'],fit['joint_values']['y'],fit['joint_values']['tip']['translation_mm'],fit['joint_values']['tip']['rotation_deg']],[10,5,7,60],atol=1e-6)
        self.assertTrue(a.compound(fit['joint_values']).isValid());self.assertEqual(m,before)
        bad=inverse_kinematics(a,'tip',[0,0,0],goal,js,1e-6,[30,0,60],1e-4)
        self.assertFalse(bad['passed']);self.assertAlmostEqual(bad['orientation_error_deg'],30,places=5)

    def test_straight_path_and_collision_stop(self):
        m=fixture();before=copy.deepcopy(m);js=['x','y','tip'];waypoints=[dict(time=2,position_mm=[10,5,37],orientation_deg=[0,0,60])]
        args=dict(tip='tip',point=[0,0,0],joints=js,waypoints=waypoints,samples_per_segment=5,tolerance=1e-6,orientation_tolerance_deg=1e-5)
        r=execute(dict(version=1,operation='cartesian_path',model=m,parameters=args))
        self.assertTrue(r['passed']);self.assertEqual(r['accepted_samples'],5);self.assertEqual(m,before)
        np.testing.assert_allclose(r['frames'][2]['position_mm'],[5,2.5,33.5],atol=1e-6)
        m['features'].append(part('obstacle',t=(5,2.5,33.5)))
        blocked=execute(dict(version=1,operation='cartesian_path',model=m,parameters=args))
        self.assertFalse(blocked['passed']);self.assertEqual(blocked['failure_reason'],'interference')
        self.assertEqual(blocked['accepted_samples'],2);self.assertEqual(len(blocked['frames']),3)
        self.assertAlmostEqual(blocked['frames'][-1]['interferences'][0]['volume_mm3'],2*math.pi,places=6)

    def test_shortest_orientation_interpolation_and_unreachable_path(self):
        m=fixture();m['features'][-1]['joint']['value']=coord(0,170)
        r=follow(Assembly(m,rebuild),'tip',[0,0,0],['tip'],[dict(time=1,position_mm=[0,0,30],orientation_deg=[0,0,-170])],5,1e-6,1e-5)
        self.assertTrue(r['passed'])
        np.testing.assert_allclose([f['joints']['tip']['rotation_deg'] for f in r['frames']],[170,175,180,185,190],atol=1e-6)
        a=Assembly(fixture(),rebuild);r=follow(a,'tip',[0,0,0],['x','y','tip'],[dict(time=1,position_mm=[40,0,30])],5,1e-6)
        self.assertFalse(r['passed']);self.assertEqual(r['failure_reason'],'unreachable_or_unresolved_pose')
        self.assertEqual(r['accepted_samples'],3)
