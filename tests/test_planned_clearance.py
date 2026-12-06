import copy
import unittest
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.trajectory_plan import plan
from ezcad.mechanisms import sequence
from test_trajectory_plan import fixture,part


class PlannedClearance(unittest.TestCase):
    def test_clearance_and_sequence_import(self):
        m=fixture();m['features'].append(part('obstacle',[4,4,4],(6,0,0)))
        before=copy.deepcopy(m);a=Assembly(m,rebuild)
        goal={'x':12,'tip':0};res={'x':2,'tip':2};pairs=[['tip','obstacle']]
        r=plan(a,goal,res,minimum_clearance_mm=2,clearance_pairs=pairs,trace_component='tip')
        self.assertTrue(r['passed'])
        self.assertGreaterEqual(min(f['minimum_clearance_mm'] for f in r['frames']),2-1e-7)
        rows=[{'time':i,'joints':q} for i,q in enumerate(r['keyframes'])]
        q=sequence(a,rows,r['samples_per_segment'],minimum_clearance_mm=2,clearance_pairs=pairs,trace_component='tip')
        self.assertTrue(q['passed']);self.assertTrue(all(f['clearance_violations']==[] for f in q['frames']))
        self.assertAlmostEqual(q['frames'][-1]['trace_mm'][0]-q['frames'][0]['trace_mm'][0],12,places=6)
        self.assertEqual(m,before)
        self.assertEqual(plan(a,goal,res,minimum_clearance_mm=4,clearance_pairs=pairs)['failure_reason'],'start_clearance')
        direct=sequence(a,[{'time':0,'joints':{'x':0,'tip':0}},{'time':1,'joints':goal}],13,minimum_clearance_mm=2,clearance_pairs=pairs)
        self.assertFalse(direct['passed']);self.assertTrue(any(f['clearance_violations'] for f in direct['frames']))
        with self.assertRaises(ValueError):plan(a,goal,res,minimum_clearance_mm=2)
