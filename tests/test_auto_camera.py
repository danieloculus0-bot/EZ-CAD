import unittest
import cv2
import numpy as np
from PIL import Image
from ezcad.auto_camera import camera_hint,fit_focal,auto_bootstrap,_K


class AutoCamera(unittest.TestCase):
    def test_exif_hint(self):
        image=Image.new('RGB',(800,600))
        self.assertIsNone(camera_hint(image)['focal_px_prior'])
        image.getexif()[41989]=35
        hint=camera_hint(image)
        self.assertAlmostEqual(hint['focal_px_prior'],35*1000/np.hypot(36,24))
        self.assertFalse(hint['calibrated'])

    def fixture(self):
        rng=np.random.default_rng(42)
        xyz=rng.uniform([-35,-40,-20],[35,40,20],(30,3))
        return xyz,{f'{i:02d}':p.tolist() for i,p in enumerate(xyz)}

    def test_unknown_focal_with_outlier(self):
        xyz,anchors=self.fixture()
        for f in [540.,890.,1420.]:
            q=cv2.projectPoints(xyz,np.array([.1,.3,-.05]),np.array([5.,-8.,240.]),_K(f,800,600),None)[0].reshape(-1,2)
            q[7]+=30
            obs={f'{i:02d}':p.tolist() for i,p in enumerate(q)}
            result=fit_focal(anchors,obs,[800,600],None,1.)
            self.assertIsNotNone(result)
            self.assertLess(abs(result['focal_px']-f)/f,.02)
            self.assertEqual(result['held_out_inliers'],6)
            self.assertEqual(result['inliers'],29)
        flat={k:[p[0],p[1],0.] for k,p in anchors.items()}
        self.assertIsNone(fit_focal(flat,obs,[800,600]))

    def test_sparse_metadata_views_preserve_coverage_without_inventing_focal(self):
        xyz,anchors=self.fixture()
        for count in (8,9,10,11):
            with self.subTest(count=count):
                f=890.
                q=cv2.projectPoints(xyz[:count],np.array([.1,.3,-.05]),
                    np.array([5.,-8.,240.]),_K(f,800,600),None)[0].reshape(-1,2)
                obs={f'{i:02d}':p.tolist() for i,p in enumerate(q)}
                result=fit_focal(anchors,obs,[800,600],f,1.)
                self.assertIsNotNone(result)
                self.assertEqual(result['focal_method'],'metadata_prior_pose_consensus')
                self.assertEqual(result['focal_px'],f)
                self.assertEqual(result['inliers'],count)
                self.assertEqual(result['held_out_inliers'],result['held_out_count'])
                self.assertFalse(result['calibrated'])
                self.assertIsNone(fit_focal(anchors,obs,[800,600],None,1.))
                bad=dict(obs)
                bad['00']=[q[0,0]+40,q[0,1]]
                self.assertIsNone(fit_focal(anchors,bad,[800,600],f,1.))

    def test_twenty_photos_mixed_metadata(self):
        xyz,anchors=self.fixture()
        xyz=np.vstack([xyz,[2.,9.,26.]])
        keys=list(anchors)+['nose']
        views=[]
        for i in range(20):
            f=650.+15*i
            q=cv2.projectPoints(xyz,np.array([.08*np.sin(i),-.55+1.1*i/19,.04*np.cos(i)]),
                np.array([8*np.sin(i),7*np.cos(i),230.+i]),_K(f,800,600),None)[0].reshape(-1,2)
            views.append({'dimensions':[800,600],'focal_px_prior':f if i in (0,5,10,15,19) else None,
                          'observations':{k:p.tolist() for k,p in zip(keys,q)}})
        result=auto_bootstrap(views,list(anchors),[],['nose'],1.)
        self.assertEqual(sum(v['accepted'] for v in result['camera_estimates']),20)
        self.assertIn('nose',result['landmarks'])
        self.assertFalse(result['intrinsics_calibrated'])
        self.assertFalse(result['scale_calibrated'])
        for view in result['camera_estimates']:
            self.assertLess(abs(view['focal_px']-(650.+15*view['view']))/(650.+15*view['view']),.02)
