import unittest
import numpy as np
from ezcad.anatomical_features import reconstruct,CHAINS,REGION_LABELS,LABELS


class AnatomicalFeatures(unittest.TestCase):
    def fixture(self):
        K=np.array([[300.,0,100],[0,300.,100],[0,0,1.]])
        projections={}
        for i,C in enumerate(([0,0,-75],[75,0,0],[0,75,0])):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C)
            up=np.array([0.,1,0]) if abs(z[1])<.9 else np.array([1.,0,0])
            x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);projections[i]=K@np.column_stack((R,-R@C))
        labels=CHAINS['left_index']
        points={k:np.array([i*.4,1.,2.]) for i,k in enumerate(labels)}
        observations=[]
        for P in projections.values():
            observations.append({k:(lambda q:q[:2]/q[2])(P@np.r_[v,1.]).tolist() for k,v in points.items()})
        masks=[np.ones((200,200),bool) for _ in range(3)]
        return observations,projections,masks,points

    def test_individual_digit_reconstruction_and_no_invented_points(self):
        o,P,m,truth=self.fixture()
        r=reconstruct(o,P,m,[0,1,2],20.)
        self.assertEqual(set(r['landmarks']),set(truth))
        for k,p in truth.items():np.testing.assert_allclose(r['landmarks'][k],p,atol=1e-9)
        self.assertEqual(r['chains']['left_index']['status'],'complete_landmark_chain')
        self.assertEqual(len(r['chains']['left_index']['segments']),3)
        self.assertEqual(r['chains']['left_middle']['status'],'unobserved')
        self.assertFalse(r['missing_features_synthesized'])
        self.assertFalse(r['surface_accuracy_verified'])

    def test_conflicting_holdout_and_duplicate_camera(self):
        o,P,m,truth=self.fixture();key=next(iter(truth))
        o[2][key][0]+=20
        r=reconstruct(o,P,m,[0,1,2],20.)
        self.assertNotIn(key,r['landmarks'])
        self.assertEqual(r['evidence'][key]['status'],'reprojection_conflict')
        o,P,m,_=self.fixture()
        P[2]=P[0];o[2]=o[0].copy()
        r=reconstruct(o,P,m,[0,1,2],20.)
        self.assertFalse(r['landmarks'])

    def test_cropped_and_excluded_views_are_not_evidence(self):
        o,P,m,truth=self.fixture();key=next(iter(truth))
        m[2][:]=False
        r=reconstruct(o,P,m,[0,1,2],20.)
        self.assertFalse(r['landmarks'])
        self.assertEqual(r['evidence'][key]['outside_mask_views'],[2])
        self.assertFalse(reconstruct(o,P,m,[0,1],20.)['landmarks'])

    def test_schema_contains_all_digit_chains(self):
        for side in ('left','right'):
            self.assertEqual(len(REGION_LABELS[side+'_hand_detail']),20)
            self.assertEqual(len(REGION_LABELS[side+'_foot_detail']),10)
            self.assertIn(side+'_ear_tragus',LABELS)
        o,P,m,_=self.fixture();o[0]['unknown']=[0,0]
        with self.assertRaisesRegex(ValueError,'Unknown'):reconstruct(o,P,m,[0,1,2],20.)
