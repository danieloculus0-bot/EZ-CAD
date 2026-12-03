import unittest
import numpy as np
import trimesh
from ezcad.landmark_surface import refine

class LandmarkSurface(unittest.TestCase):
    def fixture(self):
        m=trimesh.creation.icosphere(subdivisions=3,radius=40)
        v=m.vertices.copy();ids=[np.argmax(v[:,0]),np.argmax(v[:,1]),np.argmax(v[:,2])]
        anchors=[{'label':str(i),'source_mm':v[i].tolist(),'target_mm':(v[i]+d).tolist()} for i,d in zip(ids,[[2,0,0],[0,1,0],[0,0,.5]])]
        return m,anchors
    def test_local_asymmetric_deformation(self):
        m,a=self.fixture();v=m.vertices.copy();f=m.faces.copy()
        out,r=refine(m,a,12,3,.1)
        self.assertTrue(out.is_volume and np.array_equal(out.faces,f) and np.array_equal(m.vertices,v))
        self.assertLess(r['mean_error_after_mm'],1e-10)
        self.assertLessEqual(r['max_displacement_mm'],2+1e-9)
        self.assertTrue(np.array_equal(out.vertices[np.argmin(v[:,0])],v[np.argmin(v[:,0])]))
        self.assertLess(r['moved_vertices'],len(v)//2)
    def test_reject_bad_anchors(self):
        m,a=self.fixture()
        for bad in (a+[a[0]],[{**a[0],'target_mm':[100,100,100]},*a[1:]]):
            with self.assertRaises(ValueError):refine(m,bad,12,3,.1)
    def test_native_api(self):
        import base64
        from ezcad.landmark_surface import execute
        from ezcad.hybrid import load_body
        m,_=self.fixture()
        prior={'source':base64.b64encode(m.export(file_type='stl')).decode(),'format':'stl','size_mm':80,'tx':0,'ty':0,'tz':-40,'rx':0,'ry':0,'rz':0}
        mesh,_=load_body(prior);v=mesh.vertices
        ids=[np.argmax(v[:,i]) for i in range(3)]
        source={str(i):v[i].tolist() for i in ids}
        target={str(i):v[i]+d for i,d in zip(ids,[[2,0,0],[0,1,0],[0,0,.5]])}
        cameras=[];obs=[];K=np.array([[800.,0,320],[0,800.,240],[0,0,1.]])
        for x in (-50,-25,25,50):
            P=K@np.column_stack([np.eye(3),[-x,0,240]])
            cameras.append(P.tolist())
            q={k:P[:,:3]@p+P[:,3] for k,p in target.items()}
            obs.append({k:(p[:2]/p[2]).tolist() for k,p in q.items()})
        r=execute({'operation':'human_refine','allow_estimate':True,'prior':prior,'cameras':cameras,'observations':obs,'source_landmarks':source,'radius_mm':12,'max_shift_mm':3,'snap_mm':.1})
        self.assertTrue(r['quality']['watertight'])
        self.assertLess(r['reconstruction']['mean_error_after_mm'],1e-6)
        self.assertTrue(r['native_import'])
