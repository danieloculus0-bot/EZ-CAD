import base64
import copy
import unittest
import numpy as np
import trimesh
from ezcad.hybrid import load_body
from ezcad.multiview import execute


class ExpressionSurface(unittest.TestCase):
    def fixture(self):
        # Synthetic asymmetric deformation, no real face or template assets.
        mesh=trimesh.creation.icosphere(subdivisions=3,radius=40)
        prior={'source':base64.b64encode(mesh.export(file_type='stl')).decode(),'format':'stl',
               'size_mm':80,'tx':0,'ty':0,'tz':-40,'rx':0,'ry':0,'rz':0}
        original,_=load_body(prior);v=original.vertices
        ids=[np.argmin(v[:,0]),np.argmin(v[:,1]),np.argmax(v[:,1]),np.argmax(v[:,2]),np.argmax(v[:,0]),np.argmin(v[:,2])]
        labels=['a','b','c','d','left','right']
        source={k:v[i].tolist() for k,i in zip(labels,ids)}
        neutral={k:np.array(p) for k,p in source.items()}
        neutral['left']+=np.array([-2.,0,0])
        neutral['right']+=np.array([0,0,1.])
        K=np.array([[800.,0,320],[0,800.,240],[0,0,1.]])
        groups=[]
        for j in range(4):
            angle=.08*j;R=np.array([[np.cos(angle),-np.sin(angle),0],[np.sin(angle),np.cos(angle),0],[0,0,1.]])
            moved={k:p.copy() for k,p in neutral.items()}
            if j>=2:
                moved['left']+=np.array([5.,2.,0])
                moved['right']+=np.array([0.,0.,6.])
            moved={k:R@p+np.array([j*3.,-j,2*j]) for k,p in moved.items()}
            cameras=[];observations=[]
            for x in (-50,-25,25,50):
                P=K@np.column_stack([np.eye(3),[-x,0,240]])
                cameras.append(P.tolist())
                q={k:P[:,:3]@p+P[:,3] for k,p in moved.items()}
                observations.append({k:(p[:2]/p[2]).tolist() for k,p in q.items()})
            groups.append({'cameras':cameras,'observations':observations})
        req={'operation':'human_expression_refine','allow_estimate':True,'prior':prior,
             'captures':groups,'stable_labels':labels[:4],'neutral_indices':[0,1],
             'prior_reference_capture':0,'source_landmarks':source,'tolerance_mm':.5,
             'radius_mm':12,'max_shift_mm':3,'snap_mm':.1}
        return req,original,neutral,ids
    def test_end_to_end(self):
        from scipy.spatial import cKDTree
        req,original,neutral,ids=self.fixture()
        before=copy.deepcopy(req)
        result=execute(req)
        self.assertEqual(req,before)
        self.assertEqual(result['kind'],'human_expression_refine')
        self.assertTrue(result['native_import'] and result['quality']['watertight'])
        rec=result['reconstruction']
        self.assertEqual(rec['accepted_captures'],4)
        self.assertEqual(rec['expression_variable_anchors'],2)
        self.assertLess(rec['mean_error_after_mm'],1e-6)
        self.assertGreater(rec['mean_error_before_mm'],.4)
        self.assertAlmostEqual(rec['max_observed_expression_displacement_mm'],6.,places=5)
        bounds=result['calibrated_bounds_mm']
        out,_=load_body({'source':result['glb'],'format':'glb','source_sha256':result['artifact_sha256'],
            'size_mm':result['calibrated_longest_extent_mm'],'tx':(bounds[0][0]+bounds[1][0])/2,
            'ty':(bounds[0][1]+bounds[1][1])/2,'tz':bounds[0][2]})
        self.assertTrue(out.is_volume)
        self.assertEqual(len(out.faces),len(original.faces))
        tree=cKDTree(out.vertices)
        self.assertLess(max(tree.query(p)[0] for p in neutral.values()),1e-4)
        # Existing geometry well outside both active anchor regions remains unchanged.
        distant=original.vertices[(original.vertices[:,0]<-20)&(original.vertices[:,2]>0)]
        self.assertGreater(len(distant),10)
        self.assertLess(tree.query(distant)[0].max(),1e-4)
    def test_reject_misaligned_prior_and_missing_anchor(self):
        req,*_=self.fixture()
        req['prior_reference_capture']=1
        with self.assertRaisesRegex(ValueError,'aligned'):execute(req)
        req['prior_reference_capture']=0
        del req['source_landmarks']['a']
        with self.assertRaisesRegex(ValueError,'stable landmarks'):execute(req)
