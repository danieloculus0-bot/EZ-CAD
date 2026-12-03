import unittest
import numpy as np
from ezcad.expression_geometry import fuse

class ExpressionGeometry(unittest.TestCase):
    def fixture(self):
        ref={'a':[-20,0,0],'b':[22,0,1],'c':[0,20,5],'d':[0,-10,3],'e':[10,9,8],
             'lip_left':[-12,-24,7],'lip_right':[14,-23,9]}
        captures=[]
        for i in range(5):
            theta=.15*i;R=np.array([[np.cos(theta),-np.sin(theta),0],[np.sin(theta),np.cos(theta),0],[0,0,1]])
            p={k:np.asarray(v,dtype=float).copy() for k,v in ref.items()}
            if i>=2:
                p['lip_left']+=[0,8,3];p['lip_right']+=[1,4,2];p['unseen_neutral']=np.array([0.,-30,5])
            if i==4:p['e']+=[0,10,0]
            captures.append({k:(R@v+[i*4,-i,2*i]).tolist() for k,v in p.items()})
        return ref,captures
    def test_expression_separation(self):
        ref,c=self.fixture();r=fuse(c,list('abcde'),[0,1],.5)
        self.assertTrue(all(x['accepted'] for x in r['captures']))
        self.assertNotIn('e',r['captures'][4]['stable_inliers'])
        for k,p in ref.items():np.testing.assert_allclose(r['landmarks'][k]['xyz_mm'],p,atol=1e-8)
        self.assertEqual(r['landmarks']['lip_left']['fused_captures'],[0,1])
        self.assertAlmostEqual(r['landmarks']['lip_left']['max_expression_displacement_mm'],np.sqrt(73))
        self.assertIn('unseen_neutral',r['excluded'])
        print('max neutral error mm:',max(np.linalg.norm(np.array(r['landmarks'][k]['xyz_mm'])-p) for k,p in ref.items()))
        print('left lip expression displacement mm:',r['landmarks']['lip_left']['max_expression_displacement_mm'])
    def test_disagreeing_neutral(self):
        _,c=self.fixture();c[1]['lip_left'][2]+=4
        r=fuse(c,list('abcde'),[0,1],.5)
        self.assertIn('lip_left',r['excluded'])
    def test_reject_invalid(self):
        _,c=self.fixture()
        for indices in ([],[False],[9]):
            with self.assertRaises(ValueError):fuse(c,list('abcde'),indices,.5)
        with self.assertRaises(ValueError):fuse(c,['a']*4,[0],.5)
        with self.assertRaises(ValueError):fuse([{k:[i,0,0] for i,k in enumerate('abcde')}]*3,list('abcde'),[0],.5)
