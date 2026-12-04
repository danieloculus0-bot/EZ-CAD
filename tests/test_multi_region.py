import copy
import json
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, export_model
from ezcad.regions import validate_regions

def square(x,y,size):
    return [[x,y],[x+size,y],[x+size,y+size],[x,y+size]]

def model(ids):
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'regions','plane':'XY','offset':0,'regions':[
            {'id':'frame','outer':square(0,0,20),'holes':[square(5,5,10)]},
            {'id':'island','outer':square(7,7,3)},
            {'id':'other','outer':square(30,0,8)}]},
        {'id':'e','type':'extrude','sketch':'s','distance':5,'region_ids':ids}]}

class MultiRegion(unittest.TestCase):
    def test_selected_regions_and_internal_island(self):
        for ids,volume,count in [(['frame'],1500,1),(['island'],45,1),(['other'],320,1),(['frame','island','other'],1865,3)]:
            with self.subTest(ids=ids):
                shape=rebuild(model(ids))
                self.assertTrue(shape.isValid())
                self.assertAlmostEqual(shape.Volume(),volume,places=5)
                self.assertEqual(len(shape.Solids()),count)

    def test_reorder_reopen_and_step(self):
        m=model(['island','other'])
        m['features'][0]['regions'].reverse()
        m=json.loads(json.dumps(m))
        self.assertAlmostEqual(rebuild(m).Volume(),365,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'regions.step'
            export_model(m,path,'STEP')
            self.assertAlmostEqual(cq.importers.importStep(str(path)).val().Volume(),365,places=5)
        m['features'][0]['regions']=[r for r in m['features'][0]['regions'] if r['id']!='island']
        with self.assertRaisesRegex(ValueError,'Selected region is missing'):
            rebuild(m)

    def test_invalid_selection_and_touching(self):
        for ids in ([],['frame','frame'],['missing'],None):
            with self.assertRaises(ValueError):rebuild(model(ids))
        for origin in ((20,0),(19,0)):
            m=model(['frame'])
            m['features'][0]['regions'][2]['outer']=square(*origin,8)
            with self.assertRaisesRegex(ValueError,'overlap or touch'):rebuild(m)

    def test_cut_selected_only(self):
        m=model(['island','other'])
        s={'id':'base','type':'sketch','kind':'rectangle','plane':'XY','x':20,'y':10,'w':60,'h':40}
        m['features'][:0]=[s,{'id':'plate','type':'extrude','sketch':'base','distance':5}]
        m['features'][-1]['operation']='cut'
        self.assertAlmostEqual(rebuild(m).Volume(),12000-365,places=5)
