import unittest
import numpy as np
import trimesh
from skimage.measure import marching_cubes
from ezcad.adaptive_field import sample_field


def mesh(field):
    v,f,*_=marching_cubes(field,25,spacing=(2/(field.shape[0]-1),)*3,gradient_direction='ascent',allow_degenerate=False)
    return trimesh.Trimesh(vertices=v-1,faces=f,process=False)


def dense(n,query):
    out=np.empty(n**3,np.float32);axis=np.linspace(0,1,n,dtype=np.float32)
    for start in range(0,len(out),65536):
        i=np.arange(start,min(start+65536,len(out)));out[start:start+len(i)]=query(np.column_stack((axis[i//(n*n)],axis[i//n%n],axis[i%n])))
    return out.reshape((n,)*3)


class AdaptiveField(unittest.TestCase):
    def test_same_surface(self):
        # Two disjoint features, including a small but coarse-probe-visible one.
        def query(p):
            q=2*p-1
            return 25+10*np.maximum(.38**2-((q-[-.3,0,0])**2).sum(1),.11**2-((q-[.47,.14,.12])**2).sum(1))
        n=129;f,r=sample_field(n,query,25,margin=.15);a=mesh(f);b=mesh(dense(n,query));print(r);print('faces',len(a.faces),len(b.faces),'components',a.body_count,b.body_count,'volume',a.volume,b.volume,'max vertex delta',np.max(abs(a.vertices-b.vertices)))
        self.assertTrue(a.is_volume and b.is_volume);self.assertEqual(a.body_count,2);np.testing.assert_array_equal(a.faces,b.faces);np.testing.assert_array_equal(a.vertices,b.vertices);self.assertGreater(r['query_savings_fraction'],.4);self.assertTrue(r['represented_crossing_cells_exact']);self.assertFalse(r['hidden_features_certified'])
    def test_missed_hidden_component_is_disclosed(self):
        # Tiny feature between the stride-8 lattice probes; no bound on its existence.
        def query(p):
            q=2*p-1
            return 25+10*np.maximum(.25**2-((q-[-.4,0,0])**2).sum(1),.018**2-((q-[.53125,.53125,.53125])**2).sum(1))
        n=129;f,r=sample_field(n,query,25,margin=.00001,audit=False);a=mesh(f);b=mesh(dense(n,query));print('hidden fixture',a.body_count,b.body_count,r['uniform_fallback']);self.assertEqual(b.body_count,2);self.assertEqual(a.body_count,1);self.assertFalse(r['hidden_features_certified'])
    def test_audit_recovers_hidden_component(self):
        def query(p):
            q=2*p-1
            return 25+10*np.maximum(.25**2-((q-[-.4,0,0])**2).sum(1),.018**2-((q-[.53125,.53125,.53125])**2).sum(1))
        n=129;f,r=sample_field(n,query,25,margin=.00001);a=mesh(f);b=mesh(dense(n,query))
        self.assertTrue(a.is_volume);self.assertEqual(a.body_count,2)
        np.testing.assert_array_equal(a.faces,b.faces);np.testing.assert_array_equal(a.vertices,b.vertices)
        self.assertGreater(r['audit_discovered_cells'],0);self.assertGreater(r['query_savings_fraction'],.5);self.assertFalse(r['hidden_features_certified']);print('audit recovered',r)
    def test_audit_remaining_blind_spot(self):
        def query(p):
            q=2*p-1
            return 25+10*np.maximum(.25**2-((q-[-.4,0,0])**2).sum(1),.009**2-((q-[.515625,.515625,.515625])**2).sum(1))
        n=129;f,r=sample_field(n,query,25,margin=.00001);a=mesh(f);b=mesh(dense(n,query))
        self.assertEqual(a.body_count,1);self.assertEqual(b.body_count,2);self.assertFalse(r['hidden_features_certified'])
    def test_invalid(self):
        with self.assertRaises(ValueError):sample_field(32,lambda p: np.full(len(p),np.nan),25)
        with self.assertRaises(ValueError):sample_field(32,lambda p: np.zeros(len(p)),25,stride=2)
    def test_exact_boundary(self):
        f,r=sample_field(33,lambda p: np.sum(p,axis=1),1.5,margin=.1,block_size=127)
        a=np.linspace(0,1,33,dtype=np.float32);expected=a[:,None,None]+a[None,:,None]+a[None,None,:]
        for i in (0,-1):
            np.testing.assert_array_equal(f[i],expected[i]);np.testing.assert_array_equal(f[:,i],expected[:,i]);np.testing.assert_array_equal(f[:,:,i],expected[:,:,i])
        self.assertLessEqual(r['max_query_batch'],127)
if __name__=='__main__':unittest.main()
