import copy
import json
import math
import unittest
from ezcad.kernel import preview, rebuild
from ezcad.part_material import PRESETS, material_info, appearance_info

def part():
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':50.8,'h':25.4},
        {'id':'e','type':'extrude','sketch':'s','distance':12.7}]}

class PartMaterial(unittest.TestCase):
    def test_material_unassigned_and_appearance_independent(self):
        m=part()
        self.assertIsNone(preview(m)['part_properties']['mass_kg'])
        m['appearance']={'color':[50,100,150]}
        p=preview(m)['part_properties']
        self.assertEqual(p['appearance']['color'],[50,100,150])
        self.assertIsNone(p['mass_kg'])
        self.assertAlmostEqual(rebuild(m).Volume(),25.4**3)

    def test_mass_and_com_follow_geometry_and_density(self):
        m=part()
        m['material']={'name':PRESETS['steel'][0],'density_kg_m3':7850}
        first=preview(m)['part_properties']
        self.assertAlmostEqual(first['mass_kg'],25.4**3*7850/1e9)
        for actual,expected in zip(first['center_of_mass_mm'],[0,0,6.35]):
            self.assertAlmostEqual(actual,expected)
        m['features'][1]['distance']*=2
        m['appearance']={'color':[10,20,30]}
        p=preview(json.loads(json.dumps(m)))['part_properties']
        self.assertAlmostEqual(p['mass_kg'],2*first['mass_kg'])
        self.assertAlmostEqual(p['center_of_mass_mm'][2],12.7)
        m['material']={'name':'Custom aluminum','density_kg_m3':2700}
        p=preview(m)['part_properties']
        self.assertAlmostEqual(p['mass_kg'],2*25.4**3*2700/1e9)
        self.assertEqual(p['appearance']['color'],[10,20,30])
        self.assertAlmostEqual(rebuild(m).Volume(),2*25.4**3)

    def test_invalid_assignments(self):
        for bad in (0,-1,float('nan'),float('inf'),True,'7850',100001):
            m=part();m['material']={'name':'Test','density_kg_m3':bad}
            with self.assertRaisesRegex(ValueError,'density'):material_info(m)
        for bad in ([256,0,0],[-1,0,0],[1,2],['0',0,0],[True,0,0]):
            with self.assertRaisesRegex(ValueError,'RGB'):appearance_info({'appearance':{'color':bad}})

    def test_no_assembly_mass_assumption(self):
        m={'version':1,'features':[{'type':'component','id':'c','document':part()}],
           'material':{'name':'Test','density_kg_m3':7850}}
        from ezcad.part_material import physical_properties
        self.assertIsNone(physical_properties(m,rebuild(part()))['mass_kg'])
