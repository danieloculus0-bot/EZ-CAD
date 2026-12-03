import unittest
from types import SimpleNamespace
from unittest.mock import patch
from ezcad.face_observations import candidate_points,reviewed_observations,detect,configured_model

class FaceObservations(unittest.TestCase):
    def test_candidate_conversion(self):
        face=[SimpleNamespace(x=.25,y=.75,z=1000000.) for _ in range(478)]
        face[7]=SimpleNamespace(x=float('nan'),y=.5,z=0)
        face[8]=SimpleNamespace(x=1.1,y=.5,z=0)
        points,status=candidate_points([face],640,480)
        self.assertEqual(status,'review_required')
        self.assertEqual(points['0'],[160.,360.])
        self.assertEqual(len(points),476)
        self.assertNotIn('7',points)
        self.assertNotIn('8',points)
        self.assertEqual(candidate_points([],640,480),({},'no_face'))
        self.assertEqual(candidate_points([face,face],640,480),({},'multiple_faces'))
        with self.assertRaises(ValueError):candidate_points([face[:4]],640,480)
    def test_review_required(self):
        c=[{'0':[12,34],'1':[56,78]} for _ in range(3)]
        r=reviewed_observations(c,[['1']]*3)
        self.assertEqual(r,[{'1':[56.,78.]}]*3)
        for invalid in ([['9']]*3,[['1','1']]*3,[[]]*3):
            with self.assertRaises(ValueError):reviewed_observations(c,invalid)
    def test_missing_runtime(self):
        with patch.dict('os.environ',{'EZCAD_FACE_LANDMARK_MODEL':'','EZCAD_FACE_LANDMARK_SHA256':''}):
            self.assertIsNone(configured_model())
            with self.assertRaisesRegex(ValueError,'not configured'):
                detect({'images':['a'],'allow_estimate':True})
        with self.assertRaisesRegex(ValueError,'Confirm'):
            detect({'images':['a']})
