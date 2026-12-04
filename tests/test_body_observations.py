import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from ezcad.body_observations import candidate_points,LABELS,screen,joint_candidates
from test_human_generate import fixture
from ezcad.human_generate import execute


class BodyObservations(unittest.TestCase):
    def test_confidence_and_occlusion(self):
        pose=[SimpleNamespace(x=.4,y=.6,visibility=.9,presence=.9,z=9999) for _ in range(33)]
        pose[15].visibility=.2;pose[27].presence=.1;pose[31].x=1.1
        p,state=candidate_points([pose],800,600)
        self.assertEqual(p['b11'],[320.,360.])
        self.assertNotIn('b15',p);self.assertNotIn('b27',p);self.assertNotIn('b31',p)
        self.assertEqual(len(p),30)
        self.assertEqual(candidate_points([pose,pose],800,600),({},'multiple_bodies'))

    def test_body_dispatch_and_region_rejection(self):
        photos,obs,report,_=fixture()
        labels=list(LABELS)[:24]
        keys=list(report['fixed_anchors'])
        mapping=dict(zip(keys,labels))
        report['fixed_anchors']={mapping[k]:v for k,v in report['fixed_anchors'].items()}
        obs=[{mapping[k]:v[:] for k,v in row.items()} for row in obs]
        self.assertIn('left_elbow',joint_candidates(report))
        for k in ('b13','b15','b17','b19','b21'):
            if k in obs[2]:obs[2][k][0]+=30
        self.assertEqual(screen(obs,report,list(range(6)))['rejected_surface_views'],[2])
        req={'operation':'human_generate','scope':'body','allow_estimate':True,
             'images':photos,'observations':obs,'neutral_indices':list(range(6)),
             'stable_labels':labels,'resolution':64,'dense_detail':False}
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report):
            result=execute(req)
        self.assertEqual(result['scope'],'body')
        self.assertTrue(result['quality']['watertight'])
        self.assertNotIn(2,result['reconstruction']['hull_views'])
        self.assertIn('left_elbow',result['reconstruction']['articulation_landmark_candidates'])
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report):
            with_prior=execute({**req,'anatomical_prior':{}})
        self.assertEqual(with_prior['artifact_sha256'],result['artifact_sha256'])
        self.assertFalse(with_prior['reference_candidate']['available'])
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report):
            with_detail=execute({**req,'detail_observations':[{} for _ in photos]})
        self.assertEqual(with_detail['artifact_sha256'],result['artifact_sha256'])
        self.assertFalse(with_detail['reconstruction']['fine_anatomical_features']['landmarks'])
        self.assertNotIn('fine_feature_candidate',with_detail)
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report),patch('ezcad.fine_feature_observations.detect',side_effect=ValueError('fixture detector unavailable')):
            normalized=execute({**req,'normalize_pose':True})
        self.assertEqual(normalized['artifact_sha256'],result['artifact_sha256'])
        normalization=normalized['reconstruction']['fine_anatomical_features']['pose_normalization']
        self.assertFalse(normalization['canonical_landmarks_modified'])
        self.assertFalse(normalization['alternate_pose_used_for_global_hull'])
        self.assertEqual(normalization['added_labels'],[])
        with self.assertRaisesRegex(ValueError,'Choose same-pose'):
            execute({**req,'normalize_pose':True,'auto_closeups':True})
