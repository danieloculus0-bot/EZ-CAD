import json
import math
import unittest
from ezcad.sketch_patterns import expand_patterns
from ezcad.kernel import rebuild
from ezcad.curved_arrangement import detect_curved_regions

class DrivingPatterns(unittest.TestCase):
    def test_seed_changes_and_spacing(self):
        seed=[{'circle':[0,0,1]}]
        p=[{'indices':[0],'options':{'type':'rectangular','nx':3,'ny':1,'dx':5,'dy':0}}]
        expanded=expand_patterns(seed,p)
        rows=detect_curved_regions(expanded)
        sketch={'id':'s','type':'sketch','kind':'regions','plane':'XY','region_entities':seed,'region_patterns':p,'region_materialized_entities':expanded,'regions':rows,'region_partition':True}
        model={'version':1,'units':'mm','features':[sketch,{'id':'e','type':'extrude','sketch':'s','region_ids':[r['id'] for r in rows],'distance':2}]}
        self.assertAlmostEqual(rebuild(model).Volume(),6*math.pi,places=5)
        sketch['region_entities'][0]['circle'][2]=1.5
        p[0]['options']['dx']=6
        self.assertAlmostEqual(rebuild(json.loads(json.dumps(model))).Volume(),13.5*math.pi,places=5)
    def test_pattern_bound(self):
        with self.assertRaises(ValueError):
            expand_patterns([{'circle':[0,0,1]}],[{'indices':[0],'options':{'type':'rectangular','nx':100,'ny':2,'dx':5,'dy':5}}])

    def test_projected_point_and_radius(self):
        from ezcad.entity_constraints import solve_entities
        e=[{'circle':[0,0,1]}]
        c=[{'type':'projected_point','a':0,'point_a':'center','projected_index':0,'point_b':'center'},
           {'type':'projected_radius','a':0,'projected_index':0}]
        for target in ([3,4,2],[5,8,3]):
            result,report=solve_entities(e,c,projected=[{'circle':target}])
            self.assertLess(math.dist(result[0]['circle'],target),1e-6)
            self.assertEqual(report['degrees_of_freedom'],0)
        with self.assertRaisesRegex(ValueError,'Projected reference missing'):
            solve_entities(e,c,projected=[])
    def test_projected_line_endpoint_order(self):
        from ezcad.entity_constraints import solve_entities
        c=[{'type':'projected_point','a':0,'point_a':'start','projected_index':0,'point_b':'min'}]
        for edge in ([[2,4],[5,4]],[[5,4],[2,4]]):
            result,_=solve_entities([[[0,0],[1,0]]],c,projected=[edge])
            self.assertLess(math.dist(result[0][0],[2,4]),1e-6)
