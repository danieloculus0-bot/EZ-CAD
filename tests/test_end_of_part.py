"""Synthetic exact geometry history preview tests."""
import copy
import math
import unittest
from ezcad.kernel import preview

class EndOfPart(unittest.TestCase):
    def setUp(self):
        self.model = {'version':1,'units':'in','features':[
            {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':20},
            {'id':'e','type':'extrude','sketch':'s','distance':10},
            {'id':'h','type':'hole','plane':'XY','x':0,'y':0,'offset':10,'diameter':4,'depth':10},
        ], 'parameters':{'width':{'feature':'s','field':'w','expression':'diameter * 10'},
                          'diameter':{'feature':'h','field':'diameter','expression':'1/4 in'}}}
    def test_exact_preview_and_later_parameter(self):
        original=copy.deepcopy(self.model)
        self.assertIsNone(preview(self.model,history_before='s')['properties'])
        before=preview(self.model,history_before='h')
        self.assertAlmostEqual(before['properties']['volume'],63.5*20*10,places=5)
        self.assertAlmostEqual(preview(self.model)['properties']['volume'],63.5*20*10-math.pi*3.175**2*10,places=5)
        self.assertEqual(self.model,original)
    def test_unknown_and_conflicting_markers(self):
        with self.assertRaisesRegex(ValueError,'Unknown or ambiguous'):
            preview(self.model,history_before='missing')
        with self.assertRaisesRegex(ValueError,'only one'):
            preview(self.model,before_feature='h',history_before='h')
    def test_insertion_and_final_regeneration(self):
        self.model['features'].insert(2,{'id':'s2','type':'sketch','kind':'circle','plane':'XY','x':15,'y':0,'r':2,'offset':0})
        self.model['features'].insert(3,{'id':'cut','type':'extrude','sketch':'s2','distance':10,'operation':'cut'})
        before=preview(self.model,history_before='h')
        self.assertAlmostEqual(before['properties']['volume'],63.5*20*10-math.pi*4*10,places=5)
        self.assertAlmostEqual(preview(self.model)['properties']['volume'],63.5*20*10-math.pi*(4+3.175**2)*10,places=5)
