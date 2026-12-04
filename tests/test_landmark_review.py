"""Photo-bound review validation fixtures; no personal photographs."""
import unittest
import numpy as np
from ezcad.landmark_review import validate


class LandmarkReview(unittest.TestCase):
    def fixture(self):
        rows=[{'sha256':str(i)*64,'gray':np.zeros((100,200),np.uint8)} for i in range(3)]
        review={'schema':1,'scope':'body','views':[{'source_sha256':r['sha256'],
            'coarse':{'b0':[20,30],'b11':[40,50]},'detail':{'nose_tip':[20,30]}} for r in rows]}
        return review,rows

    def test_exclusions_preserved(self):
        review,rows=self.fixture()
        del review['views'][1]['coarse']['b0']
        review['views'][1]['detail']={}
        coarse,detail=validate(review,rows,'body')
        self.assertNotIn('b0',coarse[1])
        self.assertEqual(detail[1],{})
        self.assertEqual(coarse[0]['b0'],[20.,30.])

    def test_photo_order_and_scope(self):
        review,rows=self.fixture()
        with self.assertRaisesRegex(ValueError,'photo identity'):validate(review,rows[::-1],'body')
        with self.assertRaisesRegex(ValueError,'scope'):validate(review,rows,'head')

    def test_out_of_bounds_and_unknown_labels(self):
        review,rows=self.fixture()
        review['views'][0]['coarse']['b0']=[200,30]
        with self.assertRaisesRegex(ValueError,'outside'):validate(review,rows,'body')
        review['views'][0]['coarse']={'bogus':[20,30]}
        with self.assertRaisesRegex(ValueError,'labels'):validate(review,rows,'body')

if __name__=='__main__':unittest.main()
