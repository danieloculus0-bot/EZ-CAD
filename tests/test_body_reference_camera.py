"""Reference-seeded whole-body camera regression: synthetic observations only."""
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from ezcad.body_reference_camera import initialize,REFERENCE

LABELS=list(REFERENCE)


def _rot(axis,deg):
    return cv2.Rodrigues(np.asarray(axis,float)*np.deg2rad(deg))[0]


def subject(missing=()):
    """Non-reference proportions, asymmetry and an articulated pose."""
    X={k:v.copy() for k,v in REFERENCE.items()}
    for knee,hip,dist in (('b25','b23',('b25','b27','b29','b31')),('b26','b24',('b26','b28','b30','b32'))):
        d=(X[knee]-X[hip])*.10
        for k in dist:X[k]+=d
    d=(X['b16']-X['b14'])*-.08
    for k in ('b16','b18','b20','b22'):X[k]+=d
    R=_rot((1,0,0),-70);c=X['b11'].copy()
    for k in ('b13','b15','b17','b19','b21'):X[k]=c+R@(X[k]-c)
    R=_rot((1,0,0),40);c=X['b26'].copy()
    for k in ('b28','b30','b32'):X[k]=c+R@(X[k]-c)
    R=_rot((0,1,0),25);c=(X['b7']+X['b8'])/2
    for k in ('b0','b7','b8'):X[k]=c+R@(X[k]-c)
    return {k:v for k,v in X.items() if k not in missing}


def capture(X,yaws=(-60,-15,30,150),noise=.4,seed=0):
    rng=np.random.default_rng(seed);out=[];focals=[]
    center=np.mean(list(X.values()),axis=0)
    for n,y in enumerate(yaws):
        # Two devices, resolutions and focal lengths; no metadata supplied.
        w,h,f=(3000,4000,4300.) if n==1 else (1000,1400,1500.)
        R=_rot((0,1,0),y)@_rot((1,0,0),180);t=-R@center+np.array([0,0,520.])
        K=np.array([[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1.]]);obs={}
        for k,p in X.items():
            if k=='b0' and abs(y)>100:continue
            q=K@(R@p+t);uv=q[:2]/q[2]+rng.normal(0,noise,2)
            if 0<=uv[0]<w and 0<=uv[1]<h:obs[k]=uv.tolist()
        out.append({'dimensions':[w,h],'observations':obs});focals.append(f)
    return out,focals


def shape_error(anchors,X):
    keys=sorted(anchors);a=np.array([anchors[k] for k in keys]);b=np.array([X[k] for k in keys])
    a=a-a.mean(0);b=b-b.mean(0)
    U,S,Vt=np.linalg.svd(a.T@b);D=np.diag([1,1,np.sign(np.linalg.det(U@Vt))])
    s=np.trace(np.diag(S)@D)/np.sum(a*a)
    return float(np.sqrt(np.mean(np.sum((s*a@U@D@Vt-b)**2,axis=1))/np.mean(np.sum(b*b,axis=1))))


class BodyReferenceCamera(unittest.TestCase):
    def test_articulated_pose_unknown_focal_mixed_devices(self):
        X=subject();views,focals=capture(X)
        r=initialize(views,LABELS,list(range(4)))
        accepted=[e for e in r['camera_estimates'] if e['accepted']]
        self.assertEqual(len(accepted),4)
        for e in accepted:
            self.assertLess(abs(e['focal_px']/focals[e['view']]-1),.04)
            self.assertEqual(e['held_out_inliers'],e['held_out_count'])
        init=r['reference_initialization']
        self.assertFalse(set(init['training_labels'])&set(init['held_out_labels']))
        self.assertFalse(init['generic_coordinates_exported'])
        self.assertGreaterEqual(len(r['fixed_anchors']),20)
        # The subject's own pose and proportions are recovered, not the reference's.
        self.assertLess(shape_error(r['fixed_anchors'],X),.01)
        self.assertGreater(shape_error(r['fixed_anchors'],REFERENCE),.05)
        self.assertFalse(r['scale_calibrated'])

    def test_inconsistent_view_rejected_without_failing_capture(self):
        X=subject();views,_=capture(X,yaws=(-60,-15,30,70,150))
        rng=np.random.default_rng(3)
        views[3]['observations']={k:[u+rng.normal(0,25),v+rng.normal(0,25)] for k,(u,v) in views[3]['observations'].items()}
        r=initialize(views,LABELS,list(range(5)))
        self.assertIn('3',r['reference_initialization']['rejected_views'])
        self.assertEqual(sorted(v['view'] for v in r['views'] if v['accepted']),[0,1,2,4])
        self.assertLess(shape_error(r['fixed_anchors'],X),.01)

    def test_missing_limb_is_not_filled_from_reference(self):
        gone=('b16','b18','b20','b22');X=subject(gone);views,_=capture(X)
        r=initialize(views,LABELS,list(range(4)))
        self.assertFalse(set(gone)&set(r['fixed_anchors']))
        self.assertLess(shape_error(r['fixed_anchors'],X),.01)

    def test_insufficient_landmarks(self):
        views,_=capture(subject())
        with self.assertRaisesRegex(ValueError,'Insufficient shared body'):
            initialize(views,LABELS[:9],list(range(4)))

    def test_body_generation_falls_back_to_reference_seed(self):
        from test_human_generate import fixture
        from ezcad.body_observations import LABELS as BODY
        from ezcad.human_generate import execute
        photos,obs,report,_=fixture()
        labels=list(BODY)[:24];mapping=dict(zip(report['fixed_anchors'],labels))
        report['fixed_anchors']={mapping[k]:v for k,v in report['fixed_anchors'].items()}
        obs=[{mapping[k]:v[:] for k,v in row.items()} for row in obs]
        report['reference_initialization']={'selected_views':list(range(6)),'rejected_views':{}}
        req={'operation':'human_generate','scope':'body','allow_estimate':True,'images':photos,'observations':obs,
             'neutral_indices':list(range(6)),'stable_labels':labels,'resolution':64,'dense_detail':False}
        with patch('ezcad.auto_camera.auto_bootstrap',side_effect=ValueError('fixture auto failure')),\
             patch('ezcad.body_reference_camera.initialize',return_value=report) as seeded:
            result=execute(req)
        seeded.assert_called_once()
        self.assertTrue(result['quality']['watertight'])
        stage=result['reconstruction']['reference_camera_initialization']
        self.assertIn('fixture auto failure',stage['original_failure'])
        with patch('ezcad.auto_camera.auto_bootstrap',side_effect=ValueError('fixture auto failure')):
            with self.assertRaisesRegex(ValueError,'fixture auto failure'):
                execute({**req,'body_reference_fallback':False})


if __name__=='__main__':unittest.main()


class AlternatePoseRegistration(unittest.TestCase):
    def test_group_cameras_registered_by_torso(self):
        from ezcad.body_reference_camera import register_group
        from ezcad.skeletal_pose import normalize
        X=subject();neutral,_=capture(X)
        canonical=initialize(neutral,LABELS,list(range(4)))['fixed_anchors']
        Y={k:v.copy() for k,v in X.items()}
        R=_rot((0,0,1),-80);c=Y['b12'].copy()
        for k in ('b14','b16','b18','b20','b22'):Y[k]=c+R@(Y[k]-c)
        R=_rot((1,0,0),35);c=Y['b25'].copy()
        for k in ('b27','b29','b31'):Y[k]=c+R@(Y[k]-c)
        # Subject turned and moved: a new, unrelated camera frame.
        R=_rot((0,1,0),50);Y={k:R@v+np.array([30.,0,-20]) for k,v in Y.items()}
        alternate,_=capture(Y,yaws=(-40,10,60,120),seed=5)
        views=neutral+alternate
        P,receipt=register_group(views,LABELS,[4,5,6,7],canonical)
        self.assertEqual(sorted(P),[4,5,6,7])
        self.assertLess(receipt['registration_residual_ratio'],.02)
        from ezcad.face_reference_camera import _triangulate
        posed={k:_triangulate([(np.asarray(P[i]),np.asarray(views[i]['observations'][k])) for i in P if k in views[i]['observations']])
               for k in ('b11','b12','b14','b16','b23','b24','b25','b27')}
        size=np.linalg.norm(np.subtract(canonical['b11'],canonical['b23']))
        for k in ('b11','b12','b23','b24'):
            self.assertLess(np.linalg.norm(posed[k]-canonical[k])/size,.02)
        # The raised arm stays raised; the canonical arm is not imposed.
        self.assertGreater(np.linalg.norm(posed['b16']-canonical['b16'])/size,.5)
        chains=normalize(canonical,{k:v.tolist() for k,v in posed.items()},float(size))['chains']
        self.assertEqual(chains['right_arm']['status'],'axis_normalized')
