import copy
import unittest
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.trajectory_plan import plan
from ezcad.timed_trajectory import timed
from ezcad.agent import execute
from test_trajectory_plan import fixture,part


class TimedTrajectory(unittest.TestCase):
    def test_clearance_route_limits_and_adaptive_sampling(self):
        m=fixture();m['features'].append(part('obstacle',[4,4,4],(6,0,0)))
        before=copy.deepcopy(m);a=Assembly(m,rebuild);pairs=[['tip','obstacle']]
        route=plan(a,{'x':12,'tip':0},{'x':2,'tip':2},minimum_clearance_mm=2,clearance_pairs=pairs)
        self.assertTrue(route['passed'])
        args=dict(waypoints=route['keyframes'],velocity_limits={'x':6,'tip':3},acceleration_limits={'x':12,'tip':6},
                  resolution={'x':1,'tip':1},max_dt_s=.25,minimum_clearance_mm=2,clearance_pairs=pairs,trace_component='tip')
        plain=timed(a,**args)
        out=execute(dict(version=1,operation='timed_trajectory',model=m,parameters={**args,'clearance_refine_mm':2}))
        self.assertTrue(out['passed']);self.assertGreater(len(out['frames']),len(plain['frames']))
        self.assertAlmostEqual(out['duration_s'],11.25,places=6)
        self.assertGreaterEqual(min(f['minimum_clearance_mm'] for f in out['frames']),2-1e-7)
        for f in out['frames']:
            self.assertFalse(f['interferences'] or f['clearance_violations'])
            for k in ('x','tip'):
                self.assertLessEqual(abs(f['velocity'][k]),args['velocity_limits'][k]+1e-9)
                self.assertLessEqual(abs(f['acceleration'][k]),args['acceleration_limits'][k]+1e-9)
        for s in out['segments']:
            f=min(out['frames'],key=lambda f:abs(f['time_s']-s['start_s']))
            self.assertAlmostEqual(f['time_s'],s['start_s'],places=9)
            self.assertTrue(all(v==0 for v in f['velocity'].values()))
            self.assertTrue(all(v==0 for v in f['acceleration'].values()))
        blocked=timed(a,**{**args,'waypoints':[{'x':0,'tip':0},{'x':12,'tip':0}]})
        self.assertFalse(blocked['passed']);self.assertEqual(blocked['segments'],[])
        budget=timed(a,**args,max_samples=2)
        self.assertEqual(budget['failure_reason'],'sample_budget_exhausted')
        self.assertEqual(budget['segments'],[]);self.assertEqual(m,before)

    def test_mixed_cylindrical_limits(self):
        m=fixture()
        def pair(t,r):return dict(translation_mm=t,rotation_deg=r)
        m['features'][-1]['joint']=dict(kind='cylindrical',axis=[0,1,0],pivot=[0,0,10],
                                       min=pair(-6,-90),max=pair(6,90),value=pair(0,0))
        a=Assembly(m,rebuild)
        args=dict(waypoints=[dict(x=0,tip=pair(0,0)),dict(x=12,tip=pair(4,60))],
                  velocity_limits=dict(x=6,tip=pair(3,30)),acceleration_limits=dict(x=12,tip=pair(6,60)),
                  resolution=dict(x=1,tip=pair(1,5)),max_dt_s=.25)
        r=timed(a,**args);self.assertTrue(r['passed'])
        self.assertAlmostEqual(r['duration_s'],3.75,places=6)
        self.assertAlmostEqual(r['segments'][0]['peak_velocity']['tip']['rotation_deg'],30)
        self.assertEqual(r['frames'][-1]['joints'],args['waypoints'][-1])
        self.assertTrue(a.compound(r['frames'][-1]['joints']).isValid())
        with self.assertRaises(ValueError):timed(a,**{**args,'velocity_limits':dict(x=0,tip=pair(3,30))})
