import unittest
import copy
from ezcad.parameters import resolve

class NamedSketchDimensions(unittest.TestCase):
    def test_nested_dimensions_in_inches(self):
        s={'id':'s','type':'sketch','kind':'regions','offset':0,
           'region_constraints':[{'type':'radius','value':5,'parameter_id':'radius1'}],
           'region_patterns':[{'parameter_id':'pattern1','options':{'type':'rectangular','dx':10,'dy':0}}]}
        m={'version':1,'units':'in','features':[s,{'id':'e','type':'extrude','distance':4}],
           'parameters':{'radius':{'feature':'s','field':'constraint/radius1/value','expression':'1/4 in'},
                         'pitch':{'feature':'s','field':'pattern/pattern1/dx','expression':'radius*4'},
                         'depth':{'feature':'e','field':'distance','expression':'radius/2'}}}
        original=copy.deepcopy(m)
        result,receipt=resolve(m)
        self.assertEqual(m,original)
        self.assertAlmostEqual(result['features'][0]['region_constraints'][0]['value'],6.35)
        self.assertAlmostEqual(result['features'][0]['region_patterns'][0]['options']['dx'],25.4)
        self.assertAlmostEqual(result['features'][1]['distance'],3.175)
        self.assertAlmostEqual(receipt['pitch']['value'],1)
    def test_missing_or_duplicate_id(self):
        s={'id':'s','type':'sketch','kind':'regions','region_constraints':[]}
        m={'version':1,'features':[s],'parameters':{'r':{'feature':'s','field':'constraint/r/value','expression':'1'}}}
        with self.assertRaises(ValueError):resolve(m)
        s['region_constraints']=[{'type':'radius','parameter_id':'r','value':2}]*2
        with self.assertRaises(ValueError):resolve(m)
    def test_center_and_reordered_rows(self):
        s={'id':'s','type':'sketch','kind':'regions','region_patterns':[
             {'parameter_id':'a','options':{'type':'circular','center':[0,0]}},
             {'parameter_id':'b','options':{'type':'circular','center':[1,1]}}]}
        m={'version':1,'units':'mm','features':[s],'parameters':{'center':{'feature':'s','field':'pattern/b/cy','expression':'8'}}}
        s['region_patterns'].reverse()
        result,_=resolve(m)
        self.assertEqual(result['features'][0]['region_patterns'][0]['options']['center'],[1,8])
