import unittest
from unittest.mock import patch
import numpy as np
import trimesh
from ezcad.body_prior_fit import fit,_warp,silhouette_scores
from ezcad.body_region_coverage import raster


class BodyPriorFit(unittest.TestCase):
    def fixture(self):
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
        rng=np.random.default_rng(129)
        xyz=rng.uniform(-5,5,(20,3))
        # Deliberately nonuniform proportions; independently evaluated points.
        dest=xyz.copy();dest[:,0]*=1.22;dest[:,1]*=.90
        src={str(i):v.tolist() for i,v in enumerate(xyz)}
        dst={str(i):v.tolist() for i,v in enumerate(dest)}
        holdout=['2','7','12','17']
        cameras=[]
        K=np.array([[300.,0,96],[0,300.,96],[0,0,1.]])
        for C in ([0,0,-75],[75,0,0],[0,75,0]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C);up=np.array([0,1.,0]) if abs(z[1])<.9 else np.array([1.,0,0])
            x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);cameras.append(K@np.column_stack((R,-R@C)))
        truth=mesh.copy();truth.vertices=mesh.vertices*np.array([1.22,.90,1.])
        masks=[raster(truth,P,(192,192)) for P in cameras]
        return mesh,src,dst,holdout,masks,cameras

    def test_holdout_and_silhouette_fit(self):
        args=self.fixture();mesh=args[0];original=mesh.vertices.copy()
        # Real geometric fitting and held-out landmarks. Controlled raster score
        # fixture isolates the acceptance path from the renderer here.
        a=[{'iou':.80,'missing_fraction':.1,'excess_fraction':.1}]*3
        b=[{'iou':.90,'missing_fraction':.05,'excess_fraction':.05}]*3
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[a,b]):
            candidate,r=fit(*args)
        self.assertTrue(r['accepted'],r)
        self.assertLess(r['holdout_rms_after'],r['holdout_rms_before'])
        self.assertTrue(candidate.is_volume)
        np.testing.assert_array_equal(mesh.vertices,original)
        self.assertFalse(r['observed_reconstruction_replaced'])

    def test_actual_projection_and_conflicting_reference(self):
        mesh,src,dst,holdout,masks,P=self.fixture()
        scores=silhouette_scores(mesh,masks,P)
        self.assertTrue(all(0<v['iou']<=1 for v in scores))
        a=[{'iou':.90,'missing_fraction':.05,'excess_fraction':.05}]*3
        b=[{'iou':.50,'missing_fraction':.4,'excess_fraction':.3}]*3
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[a,b]):
            candidate,r=fit(mesh,src,dst,holdout,masks,P)
        self.assertIsNone(candidate);self.assertEqual(r['reason'],'silhouette_evidence_conflict')
        with self.assertRaisesRegex(ValueError,'variation'):
            fit(mesh,src,dst,holdout,masks,P,['left_arm'],[])

    def test_exact_alignment_accepts_without_deformation(self):
        mesh,src,_,holdout,_,P=self.fixture()
        masks=[raster(mesh,p,(192,192)) for p in P]
        candidate,r=fit(mesh,src,src,holdout,masks,P)
        self.assertTrue(r['accepted'],r)
        self.assertTrue(r['alignment_only'])
        self.assertLess(r['holdout_max_relative'],1e-6)
        self.assertLess(r['max_displacement_relative'],1e-6)
        np.testing.assert_allclose(candidate.vertices,mesh.vertices,atol=1e-10)

    def test_improvement_alone_does_not_pass_large_absolute_error(self):
        mesh,src,_,holdout,masks,P=self.fixture()
        dst={k:list(v) for k,v in src.items()}
        for k in holdout:
            dst[k][0]+=5
        with patch('ezcad.body_prior_fit._warp',return_value=lambda p:np.asarray(p)+[2,0,0]),patch('ezcad.body_prior_fit.silhouette_scores') as score:
            candidate,r=fit(mesh,src,dst,holdout,masks,P)
        self.assertIsNone(candidate)
        self.assertEqual(r['reason'],'absolute_holdout_error_exceeds_bound')
        self.assertLess(r['holdout_rms_after'],r['holdout_rms_before'])
        self.assertGreater(r['holdout_max_relative'],.08)
        score.assert_not_called()

    def test_regional_windows_detect_local_missing_material(self):
        from ezcad.body_prior_fit import regional_windows,regional_gate
        m=np.zeros((200,200),bool)
        m[30:170,70:130]=True
        m[60:80,130:170]=True
        q=m.copy();q[60:80,145:170]=False
        P=np.array([[100.,0,100,0],[0,100.,100,0],[0,0,1.,0]])
        anchors={'b15':[4.,-3.,10.],'b19':[6.,-3.,10.]}
        before=regional_windows(m,m,P,anchors)
        after=regional_windows(m,q,P,anchors)
        self.assertGreater((m&q).sum()/(m|q).sum(),.94)
        self.assertLess(after['left_hand']['iou'],.7)
        self.assertNotIn('right_hand',after)
        self.assertEqual(regional_gate([{'regions':before}],[{'regions':after}])['left_hand']['status'],'ambiguous')
        self.assertNotIn('left_hand',regional_windows(m,q,P,{'b15':anchors['b15']}))
        self.assertNotIn('left_hand',regional_windows(m,q,P,{'b15':[9.,-3.,10.],'b19':[10.,-3.,10.]}))

    def test_regional_conflict_blocks_otherwise_acceptable_fit(self):
        from ezcad.body_prior_fit import regional_gate
        def rows(value,directions):
            return [{'iou':.94,'missing_fraction':.02,'excess_fraction':.02,
                     'regions':{'left_hand':{'iou':value,'missing_fraction':1-value,
                         'excess_fraction':0.,'view_direction':d}}} for d in directions]
        directions=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]
        a=rows(.92,directions);b=rows(.60,directions)
        self.assertEqual(regional_gate(a,b)['left_hand']['status'],'conflict')
        self.assertEqual(regional_gate(a,b)['right_hand']['status'],'insufficient_evidence')
        duplicate=[[1.,0.,0.],[-1.,0.,0.],[1.,0.,0.]]
        self.assertEqual(regional_gate(rows(.92,duplicate),rows(.60,duplicate))['left_hand']['status'],'ambiguous')
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[a,b]):
            candidate,receipt=fit(*self.fixture())
        self.assertIsNone(candidate)
        self.assertEqual(receipt['reason'],'regional_silhouette_evidence_conflict')
        self.assertFalse(receipt['observed_reconstruction_replaced'])

    def test_local_residual_is_compact_bounded_and_training_only(self):
        from ezcad.body_prior_fit import local_residual_field
        labels=['b15','b19','b16','b20']
        positions=np.array([[0.,0,0],[5.,0,0],[60.,0,0],[65.,0,0]])
        targets=positions+np.array([[0.,4,0],[0.,4,0],[0.,50,0],[0.,50,0]])
        field=local_residual_field(labels,positions,targets,['left_hand'],100.)
        pts=np.array([[0.,0,0],[2.5,0,0],[5.,0,0],[20.,0,0],[60.,0,0]])
        moved=field(pts)
        np.testing.assert_allclose(moved[[0,2],1],[2.,2.])
        self.assertGreater(moved[1,1],0.)
        self.assertLessEqual(np.linalg.norm(moved-pts,axis=1).max(),2.)
        np.testing.assert_array_equal(moved[3:],pts[3:])
        np.testing.assert_array_equal(positions[:,1],np.zeros(4))
        self.assertIsNone(local_residual_field(labels[:1],positions[:1],targets[:1],['left_hand'],100.))
        self.assertIsNone(local_residual_field(labels,positions,positions,['left_hand'],100.))

    def test_local_gate_rejects_neighbor_damage_and_missing_windows(self):
        from copy import deepcopy
        from ezcad.body_prior_fit import local_evidence_improves
        def row(iou):
            return {'iou':iou,'missing_fraction':1-iou,'excess_fraction':0.}
        before=[{**row(.95),'regions':{'left_hand':row(.6),'left_arm':row(.9)}}]*3
        after=deepcopy(before)
        for v in after:v['regions']['left_hand']=row(.66)
        self.assertTrue(local_evidence_improves(before,after,['left_hand']))
        self.assertFalse(local_evidence_improves(before,before,['left_hand']))
        after[0]['regions']['left_arm']=row(.87)
        self.assertFalse(local_evidence_improves(before,after,['left_hand']))
        after[0]['regions'].pop('left_arm')
        self.assertFalse(local_evidence_improves(before,after,['left_hand']))

    def test_local_correction_cannot_accept_unchanged_geometry(self):
        mesh,src,dst,holdout,masks,P=self.fixture()
        def rows(value):
            return [{'iou':.94,'missing_fraction':.02,'excess_fraction':.02,
                     'regions':{'left_hand':{'iou':value,'missing_fraction':1-value,
                         'excess_fraction':0.,'view_direction':d}}}
                    for d in ([1.,0.,0.],[0.,1.,0.],[0.,0.,1.])]
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[rows(.92),rows(.60)]) as score,patch('ezcad.body_prior_fit.local_residual_field',return_value=lambda p:p.copy()):
            candidate,r=fit(mesh,src,dst,holdout,masks,P)
        self.assertIsNone(candidate)
        self.assertEqual(r['local_correction']['reason'],'no_surface_vertices_in_support')
        self.assertFalse(r['local_correction']['accepted'])
        self.assertEqual(score.call_count,2)

    def test_bounded_trial_acceptance_path_preserves_original(self):
        mesh,src,dst,holdout,masks,P=self.fixture()
        original=mesh.vertices.copy()
        def rows(value):
            return [{'iou':.94,'missing_fraction':.02,'excess_fraction':.02,
                     'regions':{'left_hand':{'iou':value,'missing_fraction':1-value,
                         'excess_fraction':0.,'view_direction':d}}}
                    for d in ([1.,0.,0.],[0.,1.,0.],[0.,0.,1.])]
        # Controlled score/field fixture isolates integration acceptance; the
        # actual compact field and regional raster have separate numerical tests.
        def surface_trial(p):
            p=np.asarray(p,float).copy()
            p[:,0]+=.01*np.clip(np.linalg.norm(p,axis=1)-8.,0.,1.)
            return p
        with patch('ezcad.body_prior_fit.silhouette_scores',side_effect=[rows(.92),rows(.60),rows(.90)]),patch('ezcad.body_prior_fit.local_residual_field',return_value=surface_trial):
            candidate,r=fit(mesh,src,dst,holdout,masks,P)
        self.assertTrue(r['accepted'],r)
        self.assertTrue(r['local_correction']['accepted'])
        self.assertGreater(r['local_correction']['changed_vertices'],0)
        self.assertTrue(candidate.is_volume)
        np.testing.assert_array_equal(mesh.vertices,original)

    def test_no_candidate_without_authorized_reference(self):
        from ezcad.multiview import execute
        with self.assertRaisesRegex(ValueError,'authorization'):
            execute({'operation':'human_fit_reference','allow_estimate':True})
