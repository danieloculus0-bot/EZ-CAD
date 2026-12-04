import math
import unittest
from ezcad.vector_hole_patterns import pattern_from_centers,proposals,native_plate_plan
from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.kernel import rebuild


class VectorHolePatterns(unittest.TestCase):
    def test_linear_and_centered_bolt_circle(self):
        p=pattern_from_centers([[4,5],[-4,5],[0,5]])
        self.assertEqual((p['type'],p['axis'],p['count'],p['spacing_mm']),('linear','X',3,4))
        p=pattern_from_centers([[20,0],[0,20],[-20,0],[0,-20]])
        self.assertEqual((p['type'],p['count'],p['radius_mm']),('circular',4,20))
        self.assertEqual(pattern_from_centers([[0,0],[1,2],[3,4]])['status'],'no_supported_pattern')
        self.assertEqual(pattern_from_centers([[0,0],[0,0]])['status'],'ambiguous_duplicate_centers')

    def fixture(self):
        profiles=[{'id':0,'kind':'rectangle','bounds_pt':[0,0,100,80]}]
        for i,x in enumerate([20,40,60,80],1):
            profiles.append({'id':i,'kind':'circle','bounds_pt':[x-3,37,x+3,43]})
        return profiles

    def test_callout_to_native_pattern_and_exact_volume(self):
        p=proposals(self.fixture(),'4X DIA 6 THRU',0,100,'mm')
        self.assertEqual(p['proposals'][0]['status'],'candidate_count_match')
        self.assertEqual(p['proposals'][0]['pattern']['spacing_mm'],20)
        with self.assertRaises(ValueError):native_plate_plan(p,5)
        req=native_plate_plan(p,5,True)
        out=compile_assembly(req,'fixture')
        part=out['part_definitions']['plate']
        self.assertEqual(part['features'][-1]['type'],'linear_pattern')
        self.assertAlmostEqual(rebuild(part).Volume(),100*80*5-4*math.pi*3**2*5,places=5)

    def test_conflicting_or_missing_counts_never_auto_compile(self):
        for text in ('3X DIA 6 THRU','4X DIA 6 THRU\n4X DIA 6 THRU'):
            p=proposals(self.fixture(),text,0,100,'mm')
            with self.assertRaises(ValueError):native_plate_plan(p,5,True)
