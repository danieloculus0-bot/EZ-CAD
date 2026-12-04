import unittest
import numpy as np
from ezcad.anatomy_reference import reference


class AnatomyReference(unittest.TestCase):
    def fixture(self):
        a={'b11':[-2,2,0],'b12':[2,2,0],'b23':[-1,-2,0],'b24':[1,-2,0],
           'b13':[-3,0,0],'b15':[-4,-1,0]}
        # Two distinct camera directions, masks enclosing the left side but
        # excluding the hypothesized right elbow and wrist.
        P=np.array([[100.,0,64,640],[0,100.,64,640],[0,0,1,10.]])
        Q=np.array([[100.,0,64,832],[0,100.,64,832],[0,0,1,13.]])
        # Shift the second camera in Y to establish angular independence.
        Q[1,3]=1082
        m=np.zeros((128,128),bool);m[15:115,12:75]=True
        return a,[m,m],[P,Q]

    def test_subject_reference_and_rejected_missing_hypothesis(self):
        a,m,P=self.fixture()
        r=reference(a,m,P)
        self.assertEqual(r['landmarks']['b14']['xyz'],[3.,0.,0.])
        self.assertEqual(r['landmarks']['b14']['status'],'contradicted')
        self.assertEqual(r['landmarks']['b14']['outside_views'],2)
        self.assertEqual(r['regions']['right_arm']['status'],'partial_or_uncertain')
        self.assertFalse(r['geometry_modified'])
        self.assertFalse(r['learned_shape_prior'])

    def test_confirmed_variation_blocks_completion(self):
        a,m,P=self.fixture()
        r=reference(a,m,P,['right_arm'])
        self.assertNotIn('b14',r['landmarks'])
        self.assertNotIn('b16',r['landmarks'])
        self.assertEqual(r['regions']['right_arm']['status'],'confirmed_variation')
        self.assertIn('right_hand',r['confirmed_absent_regions'])
        self.assertIn('b12',r['landmarks'])
        self.assertEqual(r['landmarks']['b12']['status'],'observed_estimated')

    def test_silhouette_compatibility_not_measurement(self):
        a,m,P=self.fixture()
        for mask in m:mask[5:123,5:123]=True
        r=reference(a,m,P)
        self.assertEqual(r['landmarks']['b14']['status'],'silhouette_compatible_unverified')
        self.assertEqual(r['typical_reference']['fingers_per_hand'],5)
        self.assertFalse(r['physical_accuracy_verified'])

    def test_single_negative_view_is_ambiguous(self):
        a,m,P=self.fixture()
        m[1]=np.ones_like(m[1])
        r=reference(a,m,P)
        self.assertEqual(r['landmarks']['b14']['status'],'ambiguous')
        self.assertEqual(r['landmarks']['b14']['outside_views'],1)
