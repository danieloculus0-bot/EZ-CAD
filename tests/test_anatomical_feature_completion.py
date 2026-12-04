import unittest
import numpy as np
import trimesh
from ezcad.anatomical_feature_completion import region,validate,complete,propose
from unittest.mock import patch
from ezcad.body_region_coverage import raster

def solid(extra=False):
    X=[-10,-.8,.8,10];Y=X;Z=[-10,10,12];axes=[X,Y,Z]
    occupied={(i,j,0) for i in range(3) for j in range(3)}
    if extra:occupied.add((1,1,1))
    v=[];f=[];lookup={}
    for cell in sorted(occupied):
        for axis in range(3):
            for sign in (-1,1):
                neighbor=list(cell);neighbor[axis]+=sign
                if tuple(neighbor) in occupied:continue
                u=(axis+1)%3;w=(axis+2)%3;face=[]
                for a,b in [(0,0),(1,0),(1,1),(0,1)]:
                    q=list(cell);q[axis]+=int(sign>0);q[u]+=a;q[w]+=b
                    pt=tuple(axes[k][q[k]] for k in range(3))
                    if pt not in lookup:lookup[pt]=len(v);v.append(pt)
                    face.append(lookup[pt])
                if sign<0:face=face[::-1]
                f.extend([[face[0],face[1],face[2]],[face[0],face[2],face[3]]])
    return trimesh.Trimesh(vertices=v,faces=f,process=False)

class FeatureCompletion(unittest.TestCase):
    def fixture(self):
        m=solid();r=solid(True);K=np.array([[600.,0,256],[0,600.,256],[0,0,1.]])
        P=[]
        for C in ([0,-70,10],[70,0,10],[0,70,10]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C);x=np.cross([0.,0,1],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z]);P.append(K@np.column_stack((R,-R@C)))
        anchors={'left_hand_index_mcp':[0,0,9.8],'left_hand_index_tip':[0,0,11.9]}
        bounds=region('left_index',anchors,20,[])
        masks=[raster(r,p,(512,512)) for p in P]
        return m,r,P,anchors,bounds,masks
    def test_local_added_geometry(self):
        m,r,P,a,b,masks=self.fixture();receipt=validate(m,r,b,masks,P,20.)
        self.assertTrue(receipt['accepted'],receipt)
        self.assertTrue(r.is_volume);self.assertGreater(len(r.faces),len(m.faces))
        self.assertGreater(receipt['protected_outside_faces'],0)
        print('accepted',receipt)
    def test_conflict_and_redundancy(self):
        m,r,P,a,b,masks=self.fixture()
        self.assertEqual(validate(m,r,b,[raster(m,p,(512,512)) for p in P],P,20.)['reason'],'silhouette_conflict')
        self.assertEqual(validate(m,r,b,[masks[0]]*3,[P[0]]*3,20.)['reason'],'insufficient_independent_silhouette_gain')
        r.vertices[0]+=[.01,0,0]
        self.assertEqual(validate(m,r,b,masks,P,20.)['reason'],'outside_region_surface_changed')
    def test_confirmed_absence_and_missing_landmarks(self):
        m,r,P,a,b,masks=self.fixture()
        for absent in ('left_index','left_arm','left_middle'):
            with self.assertRaisesRegex(ValueError,'absence'):region('left_index',a,20,[absent])
        with self.assertRaisesRegex(ValueError,'endpoints'):region('left_index',{},20,[])
    def test_automatic_ranking_and_absent_neighbor(self):
        m,r,P,a,b,masks=self.fixture()
        with patch('ezcad.anatomical_feature_completion.complete',return_value=(r,{'accepted':True})) as solver:
            out,receipt=propose(m,r,a,masks,P)
            self.assertIs(out,r);self.assertEqual(solver.call_count,1)
            self.assertEqual(receipt['ranked_feature_count'],1)
        with patch('ezcad.anatomical_feature_completion.complete') as solver:
            out,receipt=propose(m,r,a,masks,P,['left_middle'])
            self.assertIs(out,m);solver.assert_not_called()
            self.assertFalse(receipt['accepted'])
        with patch('ezcad.anatomical_feature_completion.complete') as solver:
            out,receipt=propose(m,r,a,[raster(m,p,(512,512)) for p in P],P)
            self.assertIs(out,m);solver.assert_not_called()

    def test_actual_boolean_when_available(self):
        try:import manifold3d
        except ImportError:self.skipTest('Manifold runtime unavailable')
        m,r,P,a,b,masks=self.fixture()
        out,receipt=complete(m,r,'left_index',a,masks,P)
        # Manifold may simplify coplanar faces outside the repair. The strict
        # locality gate deliberately rejects this, rather than silently accept.
        if receipt['accepted']:
            self.assertTrue(out.is_volume)
            self.assertAlmostEqual(out.volume,r.volume,places=3)
        else:
            self.assertEqual(receipt['reason'],'outside_region_surface_changed',receipt)
            self.assertIs(out,m)
if __name__=='__main__':unittest.main()
