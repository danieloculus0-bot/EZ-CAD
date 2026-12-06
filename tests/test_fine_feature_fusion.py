import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from ezcad.fine_feature_observations import hand_points,face_points
from ezcad.detail_closeup import register,fuse


class FineFeatureFusion(unittest.TestCase):
    def test_hand_side_association_and_all_digits(self):
        hand=[SimpleNamespace(x=.25+i*.001,y=.4) for i in range(21)]
        points=hand_points([hand],800,600,{'b15':[200,240],'b16':[600,240]})
        self.assertEqual(len(points),20)
        self.assertTrue(all(k.startswith('left_hand_') for k in points))
        self.assertEqual(hand_points([hand],800,600,{'b15':[200,240],'b16':[201,240]}),{})
        self.assertEqual(hand_points([hand,hand],800,600,{},'right'),{})
        self.assertEqual(len(hand_points([hand],800,600,{},'right')),20)
        self.assertEqual(face_points({'1':[20,30],'152':[40,50]})['nose_tip'],[20,30])

    def fixture(self):
        rng=np.random.default_rng(492)
        anchors={str(i):p for i,p in enumerate(rng.uniform(-5,5,(12,3)))}
        K=np.array([[600.,0,250],[0,600.,250],[0,0,1.]])
        P=K@np.column_stack((np.eye(3),[0,0,40]))
        pixels={}
        for k,p in anchors.items():
            q=P@np.r_[p,1.];pixels[k]=(q[:2]/q[2]).tolist()
        return anchors,P,{'same_pose_reviewed':True,'intrinsics':K.tolist(),'registration_points':pixels},np.ones((500,500),bool)

    def test_closeup_camera_and_heldout_rejection(self):
        anchors,P,spec,mask=self.fixture()
        estimated,r=register(spec,anchors,mask)
        np.testing.assert_allclose(estimated,P,atol=1e-6)
        self.assertLess(r['holdout_max_px'],1e-7)
        self.assertFalse(set(r['training_labels'])&set(r['holdout_labels']))
        key=r['holdout_labels'][0]
        spec['registration_points'][key][0]+=30
        with self.assertRaisesRegex(ValueError,'held-out'):register(spec,anchors,mask)

    def test_closeup_requires_established_geometry_and_review(self):
        anchors,P,spec,mask=self.fixture()
        with self.assertRaisesRegex(ValueError,'eight'):register(spec,{},mask)
        spec['same_pose_reviewed']=False
        with self.assertRaisesRegex(ValueError,'same-pose'):register(spec,anchors,mask)

    def test_closeup_registration_points_not_reused_as_new_evidence(self):
        anchors,P,spec,mask=self.fixture()
        key='nose_tip'
        anchors[key]=anchors.pop('0')
        spec['registration_points'][key]=spec['registration_points'].pop('0')
        baseline={'landmarks':{},'evidence':{},'chains':{}}
        observed=[{}, {}, {}, {key:[100,100],'nose_bridge':[110,110]}]
        with patch('ezcad.anatomical_features.reconstruct',side_effect=[baseline,{'landmarks':{},'evidence':{},'chains':{}}]) as rec:
            r=fuse(observed,{0:P,1:P,2:P},[mask]*4,[0,1,2],20.,{3:spec},anchors)
        self.assertTrue(r['closeup_registration'][3]['accepted'])
        self.assertNotIn(key,rec.call_args.args[0][3])
        self.assertIn('nose_bridge',rec.call_args.args[0][3])
        self.assertFalse(r['closeup_used_for_global_hull'])
