import math
import unittest
from ezcad.entity_constraints import solve_entities

class SketchSymmetry(unittest.TestCase):
    def test_circle_mirror_and_radius(self):
        src=[{'circle':[3,4,2]},{'circle':[-2,5,1]}]
        c=[{'type':'fixed','a':0,'point_a':'center','target':[3,4]},
           {'type':'radius','a':0,'value':2},
           {'type':'symmetry','a':0,'b':1,'axis':'Y'}]
        result,report=solve_entities(src,c)
        for x,y in zip(result[1]['circle'],[-3,4,2]):self.assertAlmostEqual(x,y,places=5)
        self.assertEqual(report['degrees_of_freedom'],0)
    def test_line_mirror(self):
        src=[[[1,2],[5,3]],[[1,-2],[4,-3]]]
        c=[{'type':'fixed','a':0,'point_a':'start','target':[1,2]},
           {'type':'fixed','a':0,'point_a':'end','target':[5,3]},
           {'type':'symmetry','a':0,'b':1,'axis':'X'}]
        result,report=solve_entities(src,c)
        for a,b in zip(result[1],[[1,-2],[5,-3]]):self.assertLess(math.dist(a,b),1e-6)
        self.assertEqual(report['degrees_of_freedom'],0)
