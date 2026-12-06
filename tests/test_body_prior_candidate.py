import unittest
from unittest.mock import patch
from ezcad.body_prior_candidate import optional_candidate,candidate


class BodyPriorCandidate(unittest.TestCase):
    def test_unauthorized_reference_does_not_abort_observed_generation(self):
        with patch('ezcad.hybrid.load_body') as load:
            result=optional_candidate({}, {}, [], [], None)
        load.assert_not_called()
        self.assertFalse(result['available'])
        self.assertFalse(result['reconstruction']['observed_reconstruction_replaced'])

    def test_uses_session_anchors_and_rejects_unqualified_candidate(self):
        import trimesh
        mesh=trimesh.creation.box()
        prior={'source':'fixture','format':'stl','size_mm':100,'tx':0,'ty':0,'tz':0,'rx':0,'ry':0,'rz':0}
        anchors={'b11':[1,2,3]}
        opt={'reference_authorized':True,'prior':prior,'source_landmarks':{},'holdout_labels':[]}
        with patch('ezcad.hybrid.load_body',return_value=(mesh,'fixture-digest')),patch('ezcad.body_prior_fit.fit',return_value=(None,{'accepted':False,'reason':'fixture'})) as fit:
            result=candidate(opt,{'fixed_anchors':anchors},[1,2,3],[4,5,6],None)
        self.assertIs(fit.call_args.args[2],anchors)
        self.assertFalse(result['available'])
        self.assertNotIn('glb',result)
        self.assertEqual(result['reconstruction']['reference_sha256'],'fixture-digest')
        self.assertFalse(result['reconstruction']['observed_reconstruction_replaced'])
