import unittest
import numpy as np
from ezcad.expression_screen import assess,REGIONS


class ExpressionScreen(unittest.TestCase):
    def fixture(self):
        K=np.array([[900.,0,320],[0,900.,240],[0,0,1.]])
        rng=np.random.default_rng(19)
        stable=[f's{i}' for i in range(12)]
        points={k:rng.uniform(-20,20,3) for k in stable}
        points.update({k:np.array([rng.uniform(-15,15),-25.,rng.uniform(-5,5)]) for k in REGIONS['mouth']})
        projections={};obs=[]
        for i,angle in enumerate(np.linspace(-.7,.7,7)):
            C=np.array([400*np.sin(angle),0,-400*np.cos(angle)])
            z=-C/np.linalg.norm(C);x=np.cross([0,1,0],z);x/=np.linalg.norm(x);y=np.cross(z,x)
            R=np.stack([x,y,z]);P=K@np.column_stack([R,-R@C])
            projections[i]=P;row={}
            for k,p in points.items():
                q=P@np.r_[p,1];row[k]=(q[:2]/q[2]).tolist()
            obs.append(row)
        return obs,projections,stable

    def test_mobile_region_outlier_does_not_enter_surface(self):
        obs,P,stable=self.fixture()
        for k in REGIONS['mouth']:obs[3][k][1]+=30.
        r=assess(obs,P,list(P),list(P),stable)
        self.assertEqual(r['rejected_surface_views'],[3])
        self.assertTrue(r['views'][3]['regions']['mouth']['incompatible'])
        self.assertFalse(r['neutral_expression_verified'])

    def test_sparse_and_occluded_not_misrepresented_as_verified(self):
        obs,P,stable=self.fixture()
        obs[0]={k:obs[0][k] for k in stable}
        r=assess(obs,P,list(P),list(P),stable)
        self.assertEqual(r['views'][0]['status'],'insufficient_evidence')
        self.assertEqual(r['rejected_surface_views'],[])
        self.assertFalse(r['neutral_expression_verified'])
