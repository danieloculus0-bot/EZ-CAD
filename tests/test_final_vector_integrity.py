import unittest
from ezcad.vector_hole_patterns import proposals
class FinalVectorIntegrity(unittest.TestCase):
    def test_distorted_circle_is_not_an_editable_hole(self):
        p=[{'id':0,'kind':'rectangle','bounds_pt':[0,0,100,80]},
           {'id':1,'kind':'circle','bounds_pt':[20,20,26,28]}]
        with self.assertRaisesRegex(ValueError,'distorted'):proposals(p,'DIA 6 THRU',0,100,'mm')
    def test_duplicate_profile_id_rejected(self):
        p=[{'id':0,'kind':'rectangle','bounds_pt':[0,0,100,80]},
           {'id':0,'kind':'circle','bounds_pt':[20,20,26,26]}]
        with self.assertRaisesRegex(ValueError,'duplicate'):proposals(p,'DIA 6 THRU',0,100,'mm')
