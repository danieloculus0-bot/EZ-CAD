import copy
import unittest
from ezcad.motion import Assembly,collisions
from ezcad.kernel import rebuild
from ezcad.trajectory_plan import plan
from ezcad.agent import execute


def part(i,size,xyz=(0,0,0),parent=None,joint=None):
    w,h,d=size
    doc={'version':1,'units':'mm','features':[
        {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':w,'h':h},
        {'id':'e','type':'extrude','sketch':'s','distance':d}]}
    return dict(id=i,type='component',document=doc,tx=xyz[0],ty=xyz[1],tz=xyz[2],parent=parent,joint=joint or {'kind':'fixed'})


def slide(axis,lo,hi):return dict(kind='slider',axis=axis,min=lo,max=hi,value=0)


def fixture():
    return {'version':1,'units':'mm','features':[
        part('base',[1,1,1],(0,0,-20)),
        part('x',[1,1,1],(0,0,10),'base',slide([1,0,0],0,12)),
        part('tip',[2,2,2],(0,0,10),'x',slide([0,1,0],-6,6))]}


class TrajectoryPlanning(unittest.TestCase):
    def test_direct_and_obstacle_detour(self):
        model=fixture();goal={'x':12,'tip':0};resolution={'x':2,'tip':2}
        direct=plan(Assembly(model,rebuild),goal,resolution)
        self.assertTrue(direct['passed']);self.assertFalse(direct['direct_blocked'])
        self.assertEqual(len(direct['frames']),13)
        model['features'].append(part('obstacle',[4,4,4],(6,0,0)))
        before=copy.deepcopy(model)
        out=execute({'version':1,'operation':'trajectory_plan','model':model,'parameters':{'goal':goal,'resolution':resolution}})
        self.assertTrue(out['passed']);self.assertTrue(out['direct_blocked'])
        self.assertEqual(out['keyframes'][0],{'x':0,'tip':0});self.assertEqual(out['keyframes'][-1],goal)
        self.assertEqual(model,before)
        a=Assembly(model,rebuild)
        for f in out['frames']:
            self.assertEqual(collisions(a.pose(f['joints'])),[])
            self.assertTrue(a.compound(f['joints']).isValid())
        self.assertEqual(plan(a,goal,resolution,max_checks=2)['failure_reason'],'pose_check_budget_exhausted')
        self.assertEqual(plan(a,{'x':6,'tip':0},resolution)['failure_reason'],'goal_interference')
        model['features'][-1]=part('obstacle',[4,20,4],(6,0,0))
        self.assertEqual(plan(Assembly(model,rebuild),goal,resolution)['failure_reason'],'no_route_on_sampled_grid')

    def test_cylindrical_coordinate_and_explicit_bounds(self):
        m=fixture()
        def pair(t,r):return {'translation_mm':t,'rotation_deg':r}
        m['features'][-1]['joint']=dict(kind='cylindrical',axis=[0,1,0],pivot=[0,0,10],
                                        min=pair(-6,-90),max=pair(6,90),value=pair(0,0))
        a=Assembly(m,rebuild);goal={'x':12,'tip':pair(4,60)};resolution={'x':2,'tip':pair(2,15)}
        out=plan(a,goal,resolution,{'x':{'min':0,'max':12},'tip':{'min':pair(0,0),'max':pair(4,60)}})
        self.assertTrue(out['passed']);self.assertEqual(out['keyframes'][-1],goal)
        self.assertTrue(a.compound(goal).isValid())
        with self.assertRaises(ValueError):plan(a,goal,{'x':0,'tip':pair(2,15)})
        with self.assertRaises(ValueError):plan(a,goal,resolution,{'x':{'min':0,'max':10},'tip':{'min':pair(0,0),'max':pair(4,60)}})
