import copy
import unittest
from ezcad.entity_constraints import solve_entities
from ezcad.parameters import resolve

class FinalConstraintPolish(unittest.TestCase):
    def test_transitive_coincidence_is_exact(self):
        lines=[[[0,0],[1,0]],[[1+2e-10,0],[2,1]],[[1-2e-10,0],[3,1]]]
        rows=[{'type':'coincident','a':1,'b':2,'point_a':'start','point_b':'start'},
              {'type':'coincident','a':0,'b':1,'point_a':'end','point_b':'start'}]
        source=copy.deepcopy(lines)
        for c in (rows,rows[::-1]):
            solved,receipt=solve_entities(lines,c)
            self.assertEqual(solved[0][1],solved[1][0])
            self.assertEqual(solved[1][0],solved[2][0])
            self.assertLessEqual(receipt['max_residual'],1e-6)
        self.assertEqual(lines,source)
    def test_invalid_equation_does_not_mutate_document(self):
        m={'units':'in','features':[{'id':'s','type':'sketch','w':25.4}],
            'parameters':{'width':{'feature':'s','field':'w','expression':'(2+'}}}
        source=copy.deepcopy(m)
        with self.assertRaisesRegex(ValueError,'width.*syntax'):resolve(m)
        self.assertEqual(m,source)
    def test_damaged_named_target_is_controlled_error(self):
        m={'features':[{'id':'s','type':'sketch','kind':'regions','region_constraints':[{'type':'radius','parameter_id':'a'}]}],
            'parameters':{'width':{'feature':'s','field':'constraint/a/value','expression':'2'}}}
        with self.assertRaises(ValueError):resolve(m)
