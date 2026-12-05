import math
import json
import unittest
from ezcad.sketch_chain import offset_closed_chain
from ezcad.region_arrangement import detect_regions
from ezcad.curved_arrangement import detect_curved_regions
from ezcad.kernel import rebuild

class ChainProjection(unittest.TestCase):
    def test_rectangular_offsets(self):
        e=[[[0,0],[10,0]],[[10,0],[10,5]],[[10,5],[0,5]],[[0,5],[0,0]]]
        for side,expected in ((1,84),(-1,24)):
            rows=detect_regions(offset_closed_chain(e,1,side))
            from shapely.geometry import Polygon
            self.assertAlmostEqual(Polygon(rows[0]['outer']).area,expected,places=6)
        with self.assertRaises(ValueError):offset_closed_chain(e[:-1],1)
    def test_circle_offsets(self):
        for side,r in ((1,6),(-1,4)):
            result=offset_closed_chain([{'circle':[0,0,5]}],1,side)
            self.assertEqual(len(result),1)
            self.assertAlmostEqual(result[0]['circle'][2],r,places=6)
    def test_projection_rebuild(self):
        m={'version':1,'units':'mm','features':[
            {'id':'source','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':10,'h':5},
            {'id':'project','type':'sketch','kind':'regions','plane':'XY','offset':2,'region_projection_source':'source','regions':[]},
            {'id':'extrude','type':'extrude','sketch':'project','region_ids':['linked_profile'],'distance':3}]}
        self.assertAlmostEqual(rebuild(m).Volume(),150,places=6)
        m['features'][0]['w']=20
        self.assertAlmostEqual(rebuild(json.loads(json.dumps(m))).Volume(),300,places=6)
        m['features'][0]['suppressed']=True
        with self.assertRaises(ValueError):rebuild(m)
