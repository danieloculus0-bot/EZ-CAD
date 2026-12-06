import unittest
import numpy as np
import trimesh
from ezcad.anatomical_gap_completion import complete,protected_vertices


class GapCompletion(unittest.TestCase):
    def fixture(self):
        m=trimesh.creation.icosphere(subdivisions=2,radius=10)
        r=m.copy();r.vertices*=1.008
        K=np.array([[300.,0,128],[0,300.,128],[0,0,1.]])
        def cam(C):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C)
            x=np.cross([0,1.,0],z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);return K@np.column_stack((R,-R@C))
        P=[cam(c) for c in [[0,0,-60],[6,0,-60],[-6,0,-60]]]
        masks=[]
        import cv2
        for camera in P:
            q=m.vertices@camera[:,:3].T+camera[:,3]
            xy=np.rint(q[:,:2]/q[:,2,None]*16).astype(np.int32)
            mask=np.zeros((256,256),np.uint8)
            for face in m.faces:cv2.fillConvexPoly(mask,xy[face],1,lineType=cv2.LINE_8,shift=4)
            masks.append(mask.astype(bool))
        return m,r,masks,P,cam

    def test_hidden_surface_only(self):
        m,r,masks,P,_=self.fixture();original=m.vertices.copy()
        protected=protected_vertices(m,masks,P)
        out,receipt=complete(m,r,masks,P,{})
        self.assertTrue(receipt['accepted'],receipt)
        self.assertGreater(receipt['changed_vertices'],0)
        np.testing.assert_array_equal(out.vertices[protected],original[protected])
        np.testing.assert_array_equal(m.vertices,original)
        np.testing.assert_array_equal(out.faces,m.faces)
        self.assertTrue(out.is_volume)
        self.assertLessEqual(receipt['max_displacement_relative'],.005+1e-9)
        print('completion',receipt,'volume ratio',out.volume/m.volume)

    def test_complete_coverage_and_unrelated_reference(self):
        m,r,masks,P,cam=self.fixture()
        # Add opposing viewpoints so no safely unsupported vertex remains.
        cameras=P+[cam(c) for c in [[0,0,60],[60,0,0],[-60,0,0]]]
        out,receipt=complete(m,r,masks*2,cameras,{})
        self.assertIs(out,m)
        self.assertFalse(receipt['accepted'])
        r.apply_translation([100,0,0])
        out,receipt=complete(m,r,masks,P,{})
        self.assertIs(out,m)
        self.assertEqual(receipt['reason'],'no_qualified_reference_correction')

    def test_duplicate_cameras_rejected(self):
        m,r,masks,P,_=self.fixture()
        with self.assertRaisesRegex(ValueError,'distinct'):complete(m,r,masks,[P[0]]*3,{})

if __name__=='__main__':unittest.main()
