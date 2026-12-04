import copy
import unittest
from ezcad.region_arrangement import detect_regions
from ezcad.region_identity import retain_line_region_ids
from ezcad.entity_constraints import solve_entities

def rectangle(w=10,h=5):
    return [[[0,0],[w,0]],[[w,0],[w,h]],[[w,h],[0,h]],[[0,h],[0,0]]]

class RegionIdentity(unittest.TestCase):
    def test_dimension_edit_and_reorder(self):
        a,b=rectangle(),rectangle(20)
        old,new=detect_regions(a),detect_regions(b)
        self.assertNotEqual(old[0]['id'],new[0]['id'])
        stable=retain_line_region_ids(a,old,b,new)
        self.assertEqual(stable[0]['id'],old[0]['id'])
        self.assertEqual(stable[0]['outer'],new[0]['outer'])
        self.assertEqual(retain_line_region_ids(b,stable,b,new),stable)
    def test_partition_changed(self):
        a=rectangle();b=a+[[[5,0],[5,5]]]
        old,new=detect_regions(a),detect_regions(b)
        self.assertEqual(retain_line_region_ids(a,old,b,new),new)
    def test_ambiguous_split_sources(self):
        a=rectangle()+[[[5,0],[5,5]]];b=rectangle(20)+[[[5,0],[5,5]]]
        self.assertEqual(retain_line_region_ids(a,detect_regions(a),b,detect_regions(b)),detect_regions(b))
    def test_drag_temporary_constraint(self):
        e=[[[0,0],[10,0]]]
        c=[{'type':'fixed','a':0,'target':[0,0]},{'type':'horizontal','a':0}]
        result,report=solve_entities(e,c,drag={'a':0,'point_a':'end','target':[20,0]})
        self.assertAlmostEqual(result[0][1][0],20,places=5)
        self.assertEqual(report['degrees_of_freedom'],1)
        self.assertEqual(report['fixed_entities'],[False])
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            solve_entities(e,c,drag={'a':0,'point_a':'end','target':[20,2]})
        _,report=solve_entities(e,c+[{'type':'length','a':0,'value':10}])
        self.assertEqual(report['fixed_entities'],[True])
