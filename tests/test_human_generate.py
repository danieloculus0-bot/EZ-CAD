import base64
import hashlib
import io
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
from ezcad.human_generate import execute,build_surface,_camera,_load
from ezcad.multiview import execute as multiview_execute


def encoded(im):
    f=io.BytesIO();im.save(f,format='PNG')
    return base64.b64encode(f.getvalue()).decode()


def fixture():
    # Exact analytic sphere silhouettes at six noncoplanar camera positions.
    # These are synthetic masks, not evidence of actual human reconstruction.
    w=h=256;f=300.;K=np.array([[f,0,127.5],[0,f,127.5],[0,0,1.]])
    centers=np.array([[0,0,-450],[450,0,0],[0,450,0],[0,0,450],[-450,0,0],[0,-450,0]],float)
    rng=np.random.default_rng(42)
    anchors={str(i):p.tolist() for i,p in enumerate(rng.uniform(-25,25,(24,3)))}
    yy,xx=np.indices((h,w));pixels=np.stack([(xx-127.5)/f,(yy-127.5)/f,np.ones_like(xx)],axis=-1)
    photos=[];observations=[];projections=[];estimates=[]
    for i,C in enumerate(centers):
        z=-C/np.linalg.norm(C);up=np.array([0,1.,0]) if abs(z[1])<.9 else np.array([1.,0,0])
        x=np.cross(up,z);x/=np.linalg.norm(x);y=np.cross(z,x)
        R=np.stack([x,y,z]);P=K@np.column_stack([R,-R@C])
        direction=pixels@R
        t=-(direction@C)/np.sum(direction**2,axis=-1)
        closest=C+direction*t[:,:,None]
        mask=(np.linalg.norm(closest,axis=-1)<=60)&(t>0)
        rgba=np.zeros((h,w,4),np.uint8);rgba[:,:,:3]=[40+i,50,60];rgba[:,:,3]=mask*255
        photos.append(encoded(Image.fromarray(rgba,'RGBA')))
        obs={}
        for k,p in anchors.items():
            q=P@np.r_[p,1.];obs[k]=(q[:2]/q[2]).tolist()
        observations.append(obs)
        projections.append({'view':i,'accepted':True,'projection':P.tolist()})
        estimates.append({'view':i,'accepted':True,'intrinsics':K.tolist()})
    report={'fixed_anchors':anchors,'camera_estimates':estimates,'views':projections}
    return photos,observations,report,centers


class HumanGenerate(unittest.TestCase):
    def test_camera_hull_and_native_export(self):
        photos,observations,report,centers=fixture()
        rows=_load(photos,None)
        for i,p in enumerate(report['views']):
            np.testing.assert_allclose(_camera(p['projection'],report['camera_estimates'][i]['intrinsics'])[:3,3],centers[i],atol=1e-8)
        mesh,receipt=build_surface(rows,report,list(range(6)),64,False)
        self.assertTrue(mesh.is_volume)
        self.assertEqual(receipt['dense_status'],'disabled')
        self.assertEqual(receipt['silhouette_selection']['rejected_photo_indices'],[])
        self.assertTrue(np.all(mesh.extents>110))
        self.assertTrue(np.all(mesh.extents<145))
        # The geometry and native serialization are real; only camera estimation
        # is isolated by replacing it with exact analytic projections.
        req={'operation':'human_generate','allow_estimate':True,'images':photos,'observations':observations,
             'neutral_indices':list(range(6)),'stable_labels':list(report['fixed_anchors']),'resolution':64,'dense_detail':False}
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report):
            result=multiview_execute(req)
        self.assertTrue(result['native_import'])
        self.assertTrue(result['quality']['watertight'])
        self.assertTrue(result['geometry_only'])
        self.assertFalse(result['scale_calibrated'])
        self.assertEqual(result['reconstruction']['hull_views'],receipt['hull_views'])
        self.assertEqual(result['source_hashes'],[hashlib.sha256(base64.b64decode(x)).hexdigest() for x in photos])

    def test_shared_camera_mode_and_rejection_reach_surface_and_receipt(self):
        photos,observations,report,_=fixture()
        report['camera_model']='shared_intrinsics'
        report['shared_focal']={'focal_px':300.,'focal_std_px':2.}
        report['camera_estimates'][5]['accepted']=False
        # The canonical pose is intentionally still accepted; the orchestration
        # must honor the stricter camera consensus. Real hull and GLB export.
        req={'operation':'human_generate','allow_estimate':True,'images':photos,
             'observations':observations,'neutral_indices':list(range(6)),
             'stable_labels':list(report['fixed_anchors']),'resolution':64,
             'dense_detail':False,'shared_focal':True,'silhouette_coherence':False}
        with patch('ezcad.auto_camera.auto_bootstrap',return_value=report) as solve:
            result=multiview_execute(req)
        self.assertIs(solve.call_args.args[-1],True)
        receipt=result['reconstruction']
        self.assertEqual(receipt['camera_model'],'shared_intrinsics')
        self.assertEqual(receipt['shared_focal']['focal_std_px'],2.)
        self.assertNotIn(5,receipt['accepted_pose_views'])
        self.assertNotIn(5,receipt['hull_views'])
        self.assertTrue(result['native_import'])

    def test_forced_shared_camera_failure_does_not_use_reference_fallback(self):
        photos,observations,report,_=fixture()
        req={'allow_estimate':True,'images':photos,'observations':observations,
             'neutral_indices':list(range(6)),'stable_labels':list(report['fixed_anchors']),
             'shared_focal':True}
        with patch('ezcad.auto_camera.auto_bootstrap',side_effect=ValueError('shared camera failed')),patch('ezcad.face_reference_camera.initialize') as fallback:
            with self.assertRaisesRegex(ValueError,'shared camera failed'):
                execute(req)
            fallback.assert_not_called()

    def test_rejected_silhouette_does_not_carve_neutral_mesh(self):
        photos,_,report,_=fixture()
        rows=_load(photos,None)
        clean,_=build_surface(rows,report,list(range(6)),64,False,False)
        rows[2]['mask']=np.roll(rows[2]['mask'],12,axis=1)
        damaged,_=build_surface(rows,report,list(range(6)),64,False,False)
        repaired,receipt=build_surface(rows,report,list(range(6)),64,False,True)
        self.assertIn(2,receipt['silhouette_selection']['rejected_photo_indices'])
        self.assertNotIn(2,receipt['hull_views'])
        # A bad mask can remove true material and coincidentally improve
        # total volume. Measure actual missing interior points instead.
        from ezcad.human_fidelity import SurfaceIndex
        xyz=np.random.default_rng(81).uniform(-60,60,(2000,3))
        xyz=xyz[np.linalg.norm(xyz,axis=1)<58]
        missing=lambda mesh:np.count_nonzero(SurfaceIndex(mesh).query(xyz)[1]>0)
        self.assertLess(missing(repaired),missing(damaged))
        self.assertTrue(repaired.is_volume)
        self.assertTrue(clean.is_volume)

    def test_no_fake_mesh_and_duplicate_rejection(self):
        photos,observations,report,_=fixture()
        with self.assertRaises(ValueError):_load([photos[0]]*3,None)
        rows=_load(photos,None)
        with self.assertRaises(ValueError):build_surface(rows,report,[0,1],64,False)
        with self.assertRaises(ValueError):execute({'images':photos})
        from ezcad.multiview import RUN_LOCK
        with self.assertRaises(ValueError):multiview_execute({'operation':'human_generate','images':photos})
        self.assertFalse(RUN_LOCK.locked())
