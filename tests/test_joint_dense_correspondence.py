import unittest
import numpy as np
import trimesh
from unittest.mock import patch
from ezcad.joint_dense_correspondence import consensus,correspond,_pairs,extract


class JointDenseCorrespondence(unittest.TestCase):
    def fixture(self):
        mesh=trimesh.creation.icosphere(subdivisions=4,radius=1)
        mesh.vertices*=np.array([10.,2.,2.])
        v=mesh.vertices.copy();n=mesh.vertex_normals
        return mesh,v,n,v+.03*n

    def test_independent_consensus_and_outlier_rejection(self):
        m,v,n,c=self.fixture()
        a=np.vstack((c,[[80,80,80]]));b=c+.002*n
        agreed=consensus(a,b,.05)
        self.assertEqual(len(agreed),len(v))
        np.testing.assert_allclose(agreed,v+.031*n,atol=1e-9)
        self.assertEqual(len(consensus(a,b+[100,0,0],.05)),0)

    def test_correspondence_budget_and_no_vertex_reuse(self):
        m,v,n,c=self.fixture()
        a=consensus(c,c+.002*n,.05);used=set()
        x,y,count=correspond(m,a,c+.01*n,[-10,0,0],[0,0,0],20.,used)
        self.assertGreater(count,128)
        self.assertEqual(len(x),128);self.assertEqual(len(used),128)
        x2,y2,_=correspond(m,a,c+.01*n,[-10,0,0],[0,0,0],20.,used)
        self.assertEqual(len(x2),128);self.assertFalse(set(x)&set(x2))
        self.assertFalse(correspond(m,a,c+100,[-10,0,0],[0,0,0],20.)[0])
        np.testing.assert_array_equal(v,m.vertices)

    def test_adaptive_correspondence_weights_and_budget(self):
        m,v,n,c=self.fixture()
        p,q=consensus(c,c+.002*n,.05,pixel_spacing=.05,span=10.)
        weights={}
        x,y,count=correspond(m,p,p,[-10,0,0],[0,0,0],20.,quality=[q,q],weights_out=weights)
        self.assertGreater(count,256)
        self.assertGreater(len(x),128)
        self.assertLessEqual(len(x),256)
        self.assertEqual(set(x),set(weights))
        low=np.full(len(q),.1);lower={}
        a,b,_=correspond(m,p,p,[-10,0,0],[0,0,0],20.,quality=[low,low],weights_out=lower)
        self.assertLess(len(a),len(x))
        self.assertTrue(all(.0<w<=.1 for w in lower.values()))

    def test_pairs_need_disjoint_unique_camera_centers(self):
        K=np.array([[500.,0,250],[0,500.,250],[0,0,1.]])
        def camera(angle):
            r=np.deg2rad(angle);C=40*np.array([np.sin(r),0.,-np.cos(r)])
            z=-C/40;x=np.cross([0,1.,0],z);y=np.cross(z,x)
            R=np.stack([x,y,z])
            return K@np.column_stack((R,-R@C))
        views=[(i,camera(a)) for i,a in enumerate([0,12,70,82])]
        pairs=_pairs(views,np.zeros(3))
        self.assertEqual(len(pairs),2)
        self.assertEqual(len({i for p in pairs for i in p[1:3]}),4)
        self.assertFalse(_pairs(views[:3],np.zeros(3)))
        duplicate=[(i,camera(a)) for i,a in enumerate([0,12,0,12])]
        self.assertFalse(_pairs(duplicate,np.zeros(3)))

    def test_pair_quality_and_image_shape_qualification(self):
        K=np.array([[500.,0,250],[0,500.,250],[0,0,1.]])
        views=[]
        for i,angle in enumerate([0,12,24,60,72,84]):
            r=np.deg2rad(angle);C=40*np.array([np.sin(r),0.,-np.cos(r)])
            z=-C/40;x=np.cross([0,1.,0],z);y=np.cross(z,x)
            R=np.stack([x,y,z])
            views.append((i,K@np.column_stack((R,-R@C))))
        quality={i:(.1 if i in (0,3) else .9) for i in range(6)}
        shapes={i:(500,500) for i in range(6)}
        pairs=_pairs(views,np.zeros(3),quality,shapes)
        self.assertEqual({i for p in pairs for i in p[1:3]},{1,2,4,5})
        shapes={i:(500+i,500) for i in range(6)}
        self.assertFalse(_pairs(views,np.zeros(3),quality,shapes))

    def test_manual_evidence_precedence(self):
        m,v,n,c=self.fixture()
        group={'dense_surface_auto':True}
        record={'accepted':True,'segment':'left_forearm','surface_blend_reviewed':True}
        with patch('ezcad.joint_dense_correspondence._cloud') as cloud:
            receipts=extract(m,[group],[record],{}, {},[],20.)
        cloud.assert_not_called()
        self.assertFalse(receipts[0]['accepted'])
        self.assertIn('Manual surface evidence',receipts[0]['reason'])
        self.assertTrue(record['surface_blend_reviewed'])
