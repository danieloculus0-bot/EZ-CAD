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

    def test_native_named_pattern_extrusion_and_reopen(self):
        import math
        import json
        from ezcad.kernel import rebuild
        from ezcad.curved_arrangement import detect_curved_regions
        from ezcad.sketch_patterns import expand_patterns
        seed=[{'circle':[0,0,6.35]}]
        p=[{'parameter_id':'p','indices':[0],'options':{'type':'rectangular','nx':3,'ny':1,'dx':25.4,'dy':0}}]
        e=expand_patterns(seed,p)
        rows=detect_curved_regions(e)
        s={'id':'s','type':'sketch','kind':'regions','plane':'XY','region_entities':seed,
           'region_constraints':[{'parameter_id':'r','type':'radius','a':0,'value':6.35},
                                 {'type':'fixed','a':0,'point_a':'center','target':[0,0]}],
           'region_patterns':p,'region_materialized_entities':e,'regions':rows,'region_partition':True}
        m={'version':1,'units':'in','features':[s,{'id':'e','type':'extrude','sketch':'s','distance':3.175,'region_ids':[r['id'] for r in rows]}],
           'parameters':{'radius':{'feature':'s','field':'constraint/r/value','expression':'1/4 in'},
                         'pitch':{'feature':'s','field':'pattern/p/dx','expression':'radius*4'},
                         'depth':{'feature':'e','field':'distance','expression':'radius/2'}}}
        for expression,radius in [('1/4 in',6.35),('3/8 in',9.525)]:
            m['parameters']['radius']['expression']=expression
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertEqual(len(shape.Solids()),3)
            self.assertAlmostEqual(shape.Volume(),3*math.pi*radius**3/2,places=5)
