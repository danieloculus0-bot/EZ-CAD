import unittest
import numpy as np
import trimesh
from ezcad.surface_coverage import Visibility,evaluate,rank

class Coverage(unittest.TestCase):
    def test_occlusion(self):
        front=trimesh.creation.box(extents=[2,2,2]);rear=front.copy();rear.apply_translation([0,0,4]);mesh=trimesh.util.concatenate([front,rear])
        result=Visibility(mesh).occluded(np.array([0.,0.,-10.]),np.array([[0,0,-1],[0,0,3],[3,0,3]]))
        np.testing.assert_array_equal(result,[False,True,False])
    def test_opposite_views(self):
        mesh=trimesh.creation.icosphere(subdivisions=2,radius=1)
        K=np.array([[200.,0,100],[0,200.,100],[0,0,1.]])
        def cam(C):
            C=np.array(C,float);z=-C/np.linalg.norm(C);x=np.cross([0.,1,0],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z]);return K@np.column_stack((R,-R@C))
        P={0:cam([0,0,-5]),1:cam([0,0,5]),2:cam([5,0,0])};rows=[{'mask':np.ones((200,200),bool)}]*3
        a=evaluate(mesh,rows,P,[0],budget=1024);b=evaluate(mesh,rows,P,[0,1,2],budget=1024)
        self.assertGreater(a['overall']['unseen_fraction'],b['overall']['unseen_fraction'])
        self.assertGreater(b['overall']['independent_view_fraction'],0)
        self.assertFalse(b['depth_measured_by_this_check'])
        print(a['overall'],b['overall'])
    def test_redundant_views_rank_last(self):
        vis={0:np.array([1,0,0],bool),1:np.array([1,0,0],bool),2:np.array([0,1,1],bool)}
        ray=np.tile([0.,0.,1.],(3,1));rays={i:ray for i in vis}
        out=list(rank(vis,rays,np.ones(3)/3))
        self.assertEqual([x[0]['view'] for x in out],[2,0,1]);self.assertEqual(out[-1][0]['new_area_fraction'],0)
if __name__=='__main__':unittest.main()
