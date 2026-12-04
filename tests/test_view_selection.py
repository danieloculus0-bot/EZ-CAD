"""Synthetic ground-truth tests for calibrated view coherence and selection.

All scenes, cameras and silhouettes are generated analytically in code. They
measure the silhouette pipeline against known geometry, not real captures.
"""
import base64,io,itertools,unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion
from ezcad import reconstruction_benchmark as rb
from ezcad.view_selection import Coherence,greedy_carving,reject_incoherent,select_views
from ezcad.visual_hull import prepare_views,reconstruct

BOUNDS=np.array([[-16,-12,-9],[16,12,12]],float)


class ViewSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene=rb.asymmetric_part()
        cls.cameras=rb.camera_rings()  # 3 elevation rings x 8 azimuths, capture order
        cls.masks=[cls.scene.silhouette(P,(256,256)) for P in cls.cameras]
        cls.truth=cls.scene.surface_points(20000)

    def hull_metrics(self,idx,cameras=None):
        cameras=self.cameras if cameras is None else cameras
        m,_=reconstruct([self.masks[i] for i in idx],[cameras[i] for i in idx],BOUNDS,64)
        metrics=rb.surface_metrics(m,self.truth,n=20000)
        metrics['carved_object']=rb.carved_object_fraction([self.masks[i] for i in idx],[cameras[i] for i in idx],self.scene,BOUNDS)
        return metrics

    def test_exact_silhouette_matches_analytic_sphere(self):
        D,r,f=80.,10.,250.
        mask=rb.Scene([rb.Sphere([0,0,0],r)]).silhouette(rb.look_at([D,0,0],focal_px=f),(256,256))
        # Perspective sphere outline: circle of radius f*r/sqrt(D^2-r^2) about the principal point.
        radius=f*r/np.sqrt(D*D-r*r)
        self.assertLess(abs(mask.sum()-np.pi*radius**2)/(np.pi*radius**2),.01)
        rows,cols=np.nonzero(mask)
        self.assertAlmostEqual(cols.mean(),127.5,delta=.05);self.assertAlmostEqual(rows.mean(),127.5,delta=.05)

    def test_exact_views_are_coherent(self):
        prepared,_,_=prepare_views(self.masks,self.cameras,BOUNDS)
        coherence=Coherence(prepared,self.masks,BOUNDS)
        self.assertEqual([coherence.score(i,range(24)) for i in range(24)],[0.]*24)
        active,rejected,_=reject_incoherent(coherence,range(24))
        self.assertEqual(rejected,[]);self.assertEqual(active,list(range(24)))

    def test_exclusion_scores_match_brute_force(self):
        cams=list(self.cameras);cams[4]=rb.perturb_camera(cams[4],2,(1,1,0))
        prepared,_,_=prepare_views(self.masks,cams,BOUNDS);c=Coherence(prepared,self.masks,BOUNDS)
        active=list(range(0,24,3))+[4]
        brute=[[0. if a==b else c.score(i,[x for x in active if x!=k]) for b,i in enumerate(active)] for a,k in enumerate(active)]
        np.testing.assert_array_equal(c.exclusion_scores(active),brute)

    def test_rejects_pose_errors_and_restores_containment(self):
        cams=list(self.cameras)
        cams[4]=rb.perturb_camera(cams[4],2,(1,1,0));cams[13]=rb.perturb_camera(cams[13],1,(0,1,1))
        naive,_=select_views(self.masks,cams,BOUNDS,8,reject_inconsistent=False)
        chosen,report=select_views(self.masks,cams,BOUNDS,8)
        self.assertEqual(sorted(r['view'] for r in report['rejected_incoherent']),[4,13])
        self.assertTrue({4,13}&set(naive))  # greedy alone prefers views that wrongly carve more
        self.assertFalse({4,13}&set(chosen))
        before,after=self.hull_metrics(naive,cams),self.hull_metrics(chosen,cams)
        self.assertGreater(before['carved_object'],.05)
        self.assertLess(after['carved_object'],.01)
        self.assertGreater(after['fscore'],before['fscore']+.04)
        self.assertLess(after['chamfer_mm'],before['chamfer_mm'])

    def test_detects_small_shift_and_blames_undersegmented_mask(self):
        cams=list(self.cameras);cams[13]=rb.perturb_camera(cams[13],0,shift_px=(2,0))
        prepared,_,_=prepare_views(self.masks,cams,BOUNDS)
        _,rejected,_=reject_incoherent(Coherence(prepared,self.masks,BOUNDS),range(24))
        self.assertEqual([r['view'] for r in rejected],[13])
        masks=list(self.masks);masks[7]=binary_erosion(masks[7],iterations=3)
        prepared,_,_=prepare_views(masks,self.cameras,BOUNDS);c=Coherence(prepared,masks,BOUNDS)
        scores=[c.score(i,range(24)) for i in range(24)]
        # The shrunken mask is itself coherent; it makes *other* views incoherent.
        self.assertEqual(scores[7],0.);self.assertGreater(max(scores),.1)
        _,rejected,_=reject_incoherent(c,range(24))
        self.assertEqual([r['view'] for r in rejected],[7])

    def test_greedy_carving_beats_capture_order_and_stride(self):
        chosen,report=select_views(self.masks,self.cameras,BOUNDS,6)
        steps=report['hull_volume_by_step_mm3']
        self.assertEqual(len(steps),6);self.assertTrue(all(a>=b for a,b in zip(steps,steps[1:])))
        self.assertGreater(report['carved_fraction_of_all_coherent'],.95)
        greedy=self.hull_metrics(chosen)
        for baseline in (list(range(6)),[0,5,9,14,18,23]):
            other=self.hull_metrics(baseline)
            self.assertLess(greedy['chamfer_mm'],other['chamfer_mm']-.05)
            self.assertGreater(greedy['fscore'],other['fscore']+.04)
        self.assertLess(greedy['carved_object'],.01)
        # An evenly strided capture-order subset of a ring capture can be coplanar.
        with self.assertRaisesRegex(ValueError,'independent'):
            reconstruct([self.masks[i] for i in range(0,24,4)],[self.cameras[i] for i in range(0,24,4)],BOUNDS,64)

    def test_greedy_meets_max_coverage_bound(self):
        rng=np.random.default_rng(5)
        for _ in range(20):
            occ=rng.random((9,120))<.6
            order,counts=greedy_carving(occ,3)
            best=max(120-np.count_nonzero(np.all(occ[list(s)],axis=0)) for s in itertools.combinations(range(9),3))
            self.assertGreaterEqual(120-counts[-1],(1-1/np.e)*best)
            self.assertEqual(counts[-1],np.count_nonzero(np.all(occ[order],axis=0)))

    def test_orthographic_views(self):
        dims=np.array([20.,12.,8.]);rows,cols=np.mgrid[:128,:128];masks=[];cameras=[]
        for i,j in ((0,1),(0,2),(1,2),(0,1)):
            p=np.zeros((2,4));p[0,i]=4;p[1,j]=4;p[:,3]=63.5
            masks.append((abs(cols-63.5)<2*dims[i])&(abs(rows-63.5)<2*dims[j]));cameras.append(p)
        bounds=[[-12,-9,-7],[12,9,7]]
        chosen,report=select_views(masks,cameras,bounds,3)
        self.assertEqual(chosen,[0,1,2]);self.assertEqual(report['rejected_incoherent'],[])
        masks[3]=np.roll(masks[3],4,axis=1)
        chosen,report=select_views(masks,cameras,bounds,3)
        self.assertEqual([r['view'] for r in report['rejected_incoherent']],[3])

    def test_api_contract(self):
        from ezcad.visual_hull import execute
        idx=list(range(0,24,2))+[1,7,13,19]  # 16 candidates, more than one hull may use
        encoded=[]
        for i in idx:
            b=io.BytesIO();Image.fromarray(self.masks[i].astype(np.uint8)*255).save(b,format='PNG')
            encoded.append(base64.b64encode(b.getvalue()).decode())
        req={'allow_estimate':True,'masks':encoded,'cameras':[self.cameras[i].tolist() for i in idx],
             'bounds_mm':BOUNDS.tolist(),'resolution':64}
        with self.assertRaisesRegex(ValueError,'3–12'):execute(req)
        result=execute({**req,'view_selection':{'count':6}})
        report=result['view_selection']
        self.assertEqual(len(report['selected']),6);self.assertEqual(result['reconstruction']['views'],6)
        self.assertEqual(len(result['source_hashes']),16)
        self.assertEqual(report['selected_source_hashes'],[result['source_hashes'][i] for i in report['selected']])
        self.assertTrue(result['quality']['watertight'])
        for bad in ({'count':2},{'count':13},{'unknown':1},{'resolution':50},{'reject_inconsistent':1},{'tolerance_px':0}):
            with self.assertRaises(ValueError):execute({**req,'view_selection':bad})
        with self.assertRaisesRegex(ValueError,'bounds_mm'):
            execute({**{k:v for k,v in req.items() if k!='bounds_mm'},'view_selection':{}})

    def test_marker_pipeline_forwards_selection(self):
        from ezcad.marker_reconstruction import execute
        from ezcad.calibration import execute as calibrate
        req={'operation':'marker_hull','allow_estimate':True,'images':['a']*3,'masks':['d']*3,'marker_map':{},'intrinsic':[],
             'distortion':[],'bounds_mm':[[-1,-1,-1],[1,1,1]],'view_selection':{'count':3}}
        views=[{'source_sha256':str(i),'mask_source_sha256':str(i),'inlier_rms_px':.1} for i in range(3)]
        with patch('ezcad.calibration.execute',return_value={'views':views,'cameras':[1,2,3],'masks':[4,5,6],'method':'m'}),\
             patch('ezcad.visual_hull.execute',return_value={'glb':'g'}) as hull:
            execute(req)
        self.assertEqual(hull.call_args[0][0]['view_selection'],{'count':3})
        with self.assertRaisesRegex(ValueError,'3–12'):calibrate({'images':['x']*13})
        with self.assertRaisesRegex(ValueError,'3–24'):calibrate({'images':['x']*25,'view_selection':{}})
        with self.assertRaises(ValueError) as caught:calibrate({'images':['x']*13,'view_selection':{}})
        self.assertNotIn('Choose',str(caught.exception))  # count accepted; fails later on the fake image


if __name__=='__main__':
    unittest.main()
