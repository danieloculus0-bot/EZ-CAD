import copy
import json
import unittest
import numpy as np
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.loop_closure import scan,ClosureFailure
from ezcad.mechanisms import point_world,inverse_kinematics
from ezcad.agent import execute


def part(i,length,parent=None,t=(0,0,0),pivot=None,q=0,limits=(-180,180)):
    d=dict(version=1,units='mm',features=[dict(id='s',type='sketch',kind='rectangle',plane='XY',x=length/2,y=0,w=length,h=2),dict(id='e',type='extrude',sketch='s',distance=1)])
    f=dict(id=i,type='component',document=d,parent=parent,tx=t[0],ty=t[1],tz=t[2])
    if pivot is not None:f['joint']=dict(kind='revolute',axis=[0,0,1],pivot=pivot,value=q,min=limits[0],max=limits[1])
    return f


def fixture():
    return dict(version=1,units='mm',features=[part('base',40),part('crank',10,'base',(0,0,10),[0,0,10],30,(0,150)),part('coupler',40,'crank',(10,0,10),[10,0,10],-30),part('rocker',10,'coupler',(40,0,10),[40,0,10],-150)],loop_closure={'passive_joints':['coupler','rocker'],'constraints':[dict(kind='point',a='rocker',b='base',point_a=[10,0,0],point_b=[40,0,30]),dict(kind='parallel',a='rocker',b='base',axis_a=[0,0,1],axis_b=[0,0,1])]})


class NativeLoopClosure(unittest.TestCase):
    def test_parallelogram_closes_and_reopens(self):
        m=fixture();before=copy.deepcopy(m);a=Assembly(m,rebuild)
        r=execute(dict(version=1,operation='closed_loop_scan',model=m,parameters=dict(driver='crank',start=30,end=120,samples=7)))
        self.assertTrue(r['passed']);self.assertEqual(r['closed_samples'],7)
        for f in r['frames']:
            q=f['value'];steps,v=a.frames({'crank':q})
            np.testing.assert_allclose(point_world([10,0,0],steps['rocker']),[40,0,30],atol=1e-6)
            np.testing.assert_allclose([v['coupler'],v['rocker']],[-q,q-180],atol=1e-5)
            self.assertEqual(f['closure']['passive_rank'],2)
            self.assertFalse(f['interferences']);self.assertTrue(a.compound({'crank':q}).isValid())
        self.assertEqual(m,before)
        m=json.loads(json.dumps(m));m['features'][1]['joint']['value']=120
        self.assertAlmostEqual(rebuild(m).Volume(),200,places=5)
        with self.assertRaisesRegex(ValueError,'passive'):a.frames({'coupler':0})
        with self.assertRaisesRegex(ValueError,'closed-loop'):inverse_kinematics(a,'rocker',[0,0,0],[0,0,0],['crank'])

    def test_impossible_closure_fails_closed(self):
        m=fixture();m['features'][3]['joint'].update(min=-160,max=-140)
        a=Assembly(m,rebuild);r=scan(a,'crank',30,120,7)
        self.assertFalse(r['passed']);self.assertEqual(r['closed_samples'],1)
        self.assertEqual(r['frames'][-1]['value'],45)
        self.assertGreater(r['frames'][-1]['closure']['position_residual_mm'],.7)
        self.assertIsNone(r['frames'][-1]['interferences'])
        with self.assertRaises(ClosureFailure):a.compound({'crank':120})
