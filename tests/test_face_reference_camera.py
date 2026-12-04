"""Reference-seeded camera regression: synthetic observations only."""
import unittest
import cv2
import numpy as np
from ezcad.face_reference_camera import initialize
from ezcad.face_reference_points import POINTS


class FaceReferenceCamera(unittest.TestCase):
    def fixture(self,prior=False):
        labels='1,4,5,6,19,94,168,197,195,98,327,2,97,326,64,294,129,358,49,279,122,351,196,419'.split(',')
        X=np.array([POINTS[k] for k in labels])
        X=X*np.array([1.12,.9,1.15]);X[:,2]+=.08*X[:,0]**2
        K=np.array([[800.,0,499.5],[0,800.,499.5],[0,0,1.]])
        views=[]
        for y in [-.65,-.2,.25,.7]:
            p=cv2.projectPoints(X,np.array([.05,y,0.]),np.array([0.,0.,42.]),K,None)[0].reshape(-1,2)
            view={'dimensions':[1000,1000],'observations':dict(zip(labels,p.tolist()))}
            if prior:view['focal_px_prior']=800.
            views.append(view)
        return views,labels

    def test_subject_shape_and_unknown_focal(self):
        views,labels=self.fixture()
        r=initialize(views,labels,list(range(4)))
        self.assertEqual(len(r['fixed_anchors']),24)
        self.assertEqual(r['seed_fov_ratio'],.8)
        self.assertFalse(r['reference_initialization']['generic_coordinates_exported'])
        self.assertFalse(set(r['reference_initialization']['training_labels'])&set(r['reference_initialization']['held_out_labels']))
        self.assertTrue(all(v['held_out_inliers']==v['held_out_count']==5 for v in r['camera_estimates']))
        self.assertLess(max(v['rms_px'] for v in r['views']),.02)
        self.assertFalse(r['scale_calibrated'])

    def test_corrupt_holdouts_rejected(self):
        views,labels=self.fixture()
        for k in sorted(labels,key=int)[::5]:views[0]['observations'][k][0]+=35.
        with self.assertRaisesRegex(ValueError,'independent landmark'):initialize(views,labels,list(range(4)))

    def test_insufficient_independent_labels(self):
        views,labels=self.fixture()
        with self.assertRaisesRegex(ValueError,'Insufficient shared'):initialize(views,labels[:12],list(range(4)))

if __name__=='__main__':unittest.main()
