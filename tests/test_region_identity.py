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
    def test_intersecting_split_sources(self):
        a=rectangle()+[[[5,0],[5,5]]];b=rectangle(20)+[[[5,0],[5,5]]]
        old,new=detect_regions(a),detect_regions(b)
        self.assertEqual({r['id'] for r in retain_line_region_ids(a,old,b,new)},{r['id'] for r in old})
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

    def test_curved_and_intersecting_identity(self):
        from ezcad.curved_arrangement import detect_curved_regions
        for a,b in [
            ([{'circle':[0,0,10]}],[{'circle':[0,0,15]}]),
            ([{'circle':[0,0,10]},[[-10,0],[10,0]]],[{'circle':[0,0,15]},[[-15,0],[15,0]]]),
            ([{'circle':[0,0,10]},{'circle':[8,0,10]}],[{'circle':[0,0,10]},{'circle':[9,0,10]}])
        ]:
            with self.subTest(a=a,b=b):
                old,new=detect_curved_regions(a),detect_curved_regions(b)
                kept=retain_line_region_ids(a,old,b,new)
                self.assertEqual({r['id'] for r in kept},{r['id'] for r in old})
                self.assertEqual([r['outer'] for r in kept],[r['outer'] for r in new])
