import unittest
import numpy as np
from ezcad.skeletal_pose import normalize,segment_transform,evaluate_groups


class SkeletalPose(unittest.TestCase):
    def fixture(self):
        canonical={'b11':[0,0,0],'b13':[3,0,0],'b15':[5,0,0]}
        posed={'b11':[1,2,3],'b13':[1,5,3],'b15':[1,5,5]}
        return canonical,posed

    def test_segment_length_and_shared_joint(self):
        canonical,posed=self.fixture()
        result=normalize(canonical,posed,20.)
        arm=result['chains']['left_arm']
        self.assertEqual(arm['status'],'axis_normalized')
        self.assertLess(arm['shared_joint_residual'],1e-12)
        for s in arm['segments']:
            R=np.asarray(s['rotation']);t=np.asarray(s['translation'])
            np.testing.assert_allclose(R.T@R,np.eye(3),atol=1e-12)
            self.assertAlmostEqual(np.linalg.det(R),1.)
            for k in (s['from'],s['to']):
                np.testing.assert_allclose(R@posed[k]+t,canonical[k],atol=1e-12)
            self.assertFalse(s['surface_mapping_authorized'])
        self.assertFalse(result['canonical_modified'])
        self.assertEqual(result['chains']['right_leg']['status'],'insufficient_joint_evidence')

    def test_length_conflict_and_ambiguous_axis(self):
        canonical,posed=self.fixture();posed['b15']=[1,5,6]
        self.assertEqual(normalize(canonical,posed,20.)['chains']['left_arm']['status'],'rejected')
        with self.assertRaisesRegex(ValueError,'Antiparallel'):
            segment_transform([[0,0,0],[1,0,0]],[[0,0,0],[-1,0,0]],20.)

    def test_alternate_group_triangulation_and_holdout(self):
        canonical,posed=self.fixture()
        K=np.array([[300.,0,100],[0,300.,100],[0,0,1.]])
        cameras=[];observations=[]
        for C in ([0,0,-75],[75,0,0],[0,75,0]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C)
            up=np.array([0.,1,0]) if abs(z[1])<.9 else np.array([1.,0,0])
            x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);P=K@np.column_stack((R,-R@C))
            cameras.append(P.tolist())
            row={}
            for k,p in posed.items():
                q=P@np.r_[p,1.];row[k]=(q[:2]/q[2]).tolist()
            observations.append(row)
        groups=[{'same_alternate_pose_reviewed':True,'views':[0,1,2],'projections':cameras}]
        masks=[np.ones((200,200),bool)]*3
        result=evaluate_groups(groups,canonical,observations,masks,{0,1,2},20.)
        self.assertEqual(result['groups'][0]['chains']['left_arm']['status'],'axis_normalized')
        self.assertFalse(result['alternate_pose_used_for_global_hull'])
        observations[2]['b13'][0]+=20
        result=evaluate_groups(groups,canonical,observations,masks,{0,1,2},20.)
        self.assertEqual(result['groups'][0]['joint_evidence']['b13']['status'],'reprojection_conflict')
        self.assertEqual(result['groups'][0]['chains']['left_arm']['status'],'insufficient_joint_evidence')
        with self.assertRaisesRegex(ValueError,'noncanonical'):
            evaluate_groups(groups,canonical,observations,masks,{1,2},20.)
