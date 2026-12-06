import json
import math
import unittest
from ezcad.entity_constraints import solve_entities
from ezcad.kernel import rebuild
from ezcad.region_arrangement import detect_regions

def rectangle():
    e=[[[0,0],[9,1]],[[9,1],[9,6]],[[9,6],[0,6]],[[0,6],[0,0]]]
    c=[{'type':'coincident','a':i,'b':(i+1)%4,'point_a':'end','point_b':'start'} for i in range(4)]
    c += [{'type':'horizontal','a':0},{'type':'vertical','a':1},{'type':'parallel','a':0,'b':2},
          {'type':'perpendicular','a':2,'b':3},{'type':'equal','a':0,'b':2},
          {'type':'fixed','a':0,'target':[0,0]},{'type':'length','a':0,'value':10},{'type':'length','a':1,'value':5}]
    return e,c

class EntityConstraints(unittest.TestCase):
    def test_rank_rectangle_and_reopen(self):
        e,c=rectangle()
        solved,r=solve_entities(e,c)
        self.assertEqual(r['degrees_of_freedom'],0)
        self.assertEqual(r['rank'],16)
        self.assertLess(r['max_residual'],1e-6)
        self.assertTrue(all(solved[i][-1]==solved[(i+1)%4][0] for i in range(4)))
        rows=detect_regions(solved)
        m={'version':1,'units':'mm','features':[{'id':'s','type':'sketch','kind':'regions','plane':'XY','regions':rows,
            'region_entities':solved,'region_constraints':c,'region_partition':True},
            {'id':'e','type':'extrude','sketch':'s','distance':3,'region_ids':[rows[0]['id']]}]}
        self.assertAlmostEqual(rebuild(json.loads(json.dumps(m))).Volume(),150,places=5)
    def test_conflict(self):
        e,c=rectangle()
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            solve_entities(e,c+[{'type':'length','a':0,'value':12}])
    def test_tangent_and_concentric(self):
        e=[[[0,0],[10,0]],{'arc':[[10,0],[17,3],[20,10]]}]
        s,r=solve_entities(e,[{'type':'tangent','a':0,'b':1,'point_a':'end','point_b':'start'}])
        self.assertEqual(s[0][-1],s[1]['arc'][0])
        self.assertLess(r['max_residual'],1e-6)
        s,r=solve_entities([{'circle':[0,0,5]},{'circle':[2,1,3]}],[{'type':'concentric','a':0,'b':1},{'type':'equal','a':0,'b':1}])
        self.assertLess(math.dist(s[0]['circle'],s[1]['circle']),1e-6)
    def test_internal_external_tangency(self):
        for mode,d in [('external',8),('internal',2)]:
            s,r=solve_entities([{'circle':[0,0,5]},{'circle':[7,0,3]}],
                [{'type':'fixed','a':0,'point_a':'center','target':[0,0]},{'type':'radius','a':0,'value':5},
                 {'type':'radius','a':1,'value':3},{'type':'tangent','a':0,'b':1,'mode':mode}])
            self.assertAlmostEqual(math.dist(s[0]['circle'][:2],s[1]['circle'][:2]),d,places=5)
