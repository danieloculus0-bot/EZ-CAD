import unittest
from unittest.mock import patch
import numpy as np
import trimesh
from ezcad.body_contour_refine import normal_steps,split_views,propose,refine
from ezcad.body_region_coverage import raster


class BodyContourRefine(unittest.TestCase):
    def cameras(self):
        K=np.array([[300.,0,96],[0,300.,96],[0,0,1.]])
        out=[]
        for C in ([0,0,-75],[75,0,0],[0,75,0]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C)
            up=np.array([0.,1,0]) if abs(z[1])<.9 else np.array([1.,0,0])
            x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);out.append(K@np.column_stack((R,-R@C)))
        return out

    def test_reserved_view_and_duplicate_rejection(self):
        P=self.cameras()
        self.assertEqual(split_views(P,[0,0,0]),([0,1],2))
        self.assertIsNone(split_views([P[0],P[0],P[1]],[0,0,0]))

    def test_normal_displacement_direction(self):
        P=np.array([[100.,0,100,0],[0,100.,100,0],[0,0,1.,0]])
        rendered=np.zeros((200,200),bool);rendered[70:131,70:131]=True
        larger=np.zeros_like(rendered);larger[65:136,65:136]=True
        smaller=np.zeros_like(rendered);smaller[75:126,75:126]=True
        v=np.array([[3.,0.,10.],[0.,0.,10.]])
        n=np.array([[1.,0,0],[1.,0,0]])
        a,b=normal_steps(v,n,rendered,larger,P)
        self.assertGreater(a[0],0);self.assertGreater(b[0],0)
        self.assertEqual(b[1],0)
        a,b=normal_steps(v,n,rendered,smaller,P)
        self.assertLess(a[0],0);self.assertGreater(b[0],0)

    def test_proposal_bound_and_frozen_joint(self):
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
        P=self.cameras();truth=mesh.copy();truth.vertices*=1.15
        masks=[raster(truth,p,(192,192)) for p in P]
        v=mesh.vertices.copy();p=v[np.argmax(v[:,0])]
        trial=propose(mesh,masks,P,[0,1],[p],[p],20.)
        delta=np.linalg.norm(trial-v,axis=1)
        self.assertLessEqual(delta.max(),.10000001)
        self.assertEqual(delta[np.argmax(v[:,0])],0)
        np.testing.assert_array_equal(trial[np.linalg.norm(v-p,axis=1)>=2.4],v[np.linalg.norm(v-p,axis=1)>=2.4])
        np.testing.assert_array_equal(mesh.vertices,v)

    def test_multires_budget_frozen_vertices_and_fixed_order(self):
        from ezcad.body_contour_refine import multires_proposal,LEVELS
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
        origin=mesh.vertices.copy()
        frozen=origin[0].copy()
        calls=[]
        def proposal(current,masks,P,train,points,protected,extent,**options):
            calls.append((options['resolution'],list(train)))
            return current.vertices+current.vertex_normals*extent*options['step_relative']
        with patch('ezcad.body_contour_refine.propose',side_effect=proposal):
            trial,levels=multires_proposal(mesh,[],[],[0,2],[],[frozen],20.)
        self.assertEqual(calls,[(128,[0,2]),(256,[0,2]),(512,[0,2])])
        self.assertTrue(all(r['accepted'] for r in levels),levels)
        self.assertLessEqual(np.linalg.norm(trial.vertices-origin,axis=1).max(),.1000001)
        np.testing.assert_array_equal(trial.vertices[0],origin[0])
        np.testing.assert_array_equal(mesh.vertices,origin)
        self.assertAlmostEqual(sum(level[2] for level in LEVELS),.005)
        self.assertTrue(trial.is_volume)

    def test_multires_rejects_overbudget_proposal(self):
        from ezcad.body_contour_refine import multires_proposal
        mesh=trimesh.creation.icosphere(subdivisions=1,radius=10)
        with patch('ezcad.body_contour_refine.propose',side_effect=lambda current,*a,**kw:current.vertices*2):
            trial,levels=multires_proposal(mesh,[],[],[0,1],[],[],20.)
        self.assertIs(trial,mesh)
        self.assertTrue(all(r['reason']=='displacement_budget' for r in levels))

    def test_no_independent_gain_rolls_back(self):
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
        P=self.cameras();masks=[raster(mesh,p,(192,192)) for p in P]
        def row(d):
            return {'iou':.95,'missing_fraction':.03,'excess_fraction':.02,
                    'regions':{'left_hand':{'iou':.8,'missing_fraction':.2,'excess_fraction':0.,'view_direction':d}}}
        baseline=[row(d) for d in ([1,0,0],[0,1,0],[0,0,1])]
        with patch('ezcad.body_contour_refine.propose',return_value=mesh.vertices*1.001),patch('ezcad.body_prior_fit.silhouette_scores',return_value=baseline) as validation:
            result,scores,report=refine(mesh,masks,P,{'b15':[0,0,0],'b19':[1,0,0]},[],baseline,20.)
        self.assertEqual(validation.call_count,1)
        self.assertIs(result,mesh);self.assertIs(scores,baseline)
        self.assertEqual(report['reason'],'no_independent_contour_gain')
        self.assertFalse(report['accepted'])
