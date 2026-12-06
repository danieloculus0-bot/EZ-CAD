"""Local 2D whole-body observations, not a learned 3D anatomical template."""
import base64
import hashlib
import io
import numpy as np
from PIL import Image

# Same-pose correspondences. The face, fingers and heel/toe detections may
# disappear under occlusion; use visibility/presence rather than fill them in.
LABELS=tuple('b'+str(i) for i in (0,7,8,*range(11,33)))
REGIONS={'torso':(11,12,23,24),'left_arm':(11,13,15,17,19,21),
         'right_arm':(12,14,16,18,20,22),'left_leg':(23,25,27,29,31),
         'right_leg':(24,26,28,30,32),'head':(0,7,8)}
JOINTS={'left_shoulder':11,'right_shoulder':12,'left_elbow':13,'right_elbow':14,
        'left_wrist':15,'right_wrist':16,'left_hip':23,'right_hip':24,
        'left_knee':25,'right_knee':26,'left_ankle':27,'right_ankle':28}


def candidate_points(poses,width,height,min_confidence=.55):
    if len(poses)!=1:return {},'no_body' if not poses else 'multiple_bodies'
    if len(poses[0])!=33:raise ValueError('Unexpected pose landmark count')
    points={}
    for i,p in enumerate(poses[0]):
        x,y=float(p.x),float(p.y)
        v=float(p.visibility or 0);c=float(p.presence or 0)
        if np.isfinite([x,y,v,c]).all() and 0<=x<1 and 0<=y<1 and min(v,c)>=min_confidence:
            points['b'+str(i)]=[x*width,y*height]
    return points,'review_required'


def detect(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated body observations')
    photos=req.get('images')
    if not isinstance(photos,list) or not 1<=len(photos)<=48:raise ValueError('Choose 1–48 photographs')
    from .human_runtime import verified,MODELS,available
    path=verified('pose_landmarker_full.task')
    if path is None or not available('mediapipe'):raise ValueError('Install local human body models first')
    import mediapipe as mp
    vision=mp.tasks.vision
    options=vision.PoseLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(path)),
        running_mode=vision.RunningMode.IMAGE,num_poses=2,min_pose_detection_confidence=.6,
        min_pose_presence_confidence=.6,output_segmentation_masks=False)
    total=pixels=0;views=[]
    with vision.PoseLandmarker.create_from_options(options) as detector:
        for encoded in photos:
            if not isinstance(encoded,str) or len(encoded)>13_333_336:raise ValueError('Image exceeds byte budget')
            raw=base64.b64decode(encoded,validate=True);total+=len(raw)
            if not raw or total>48_000_000:raise ValueError('Capture exceeds byte budget')
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('PNG','JPEG') or min(im.size)<64 or max(im.size)>4096 or im.getexif().get(274,1)!=1:
                    raise ValueError('Use bounded orientation-normalized photos')
                w,h=im.size;pixels+=w*h
                if pixels>64_000_000:raise ValueError('Capture exceeds pixel budget')
                rgb=np.ascontiguousarray(im.convert('RGB'))
            result=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb))
            points,state=candidate_points(result.pose_landmarks,w,h)
            views.append({'source_sha256':hashlib.sha256(raw).hexdigest(),'dimensions':[w,h],
                'candidates':points,'status':state,'detected_bodies':len(result.pose_landmarks)})
    return {'method':'local_pose_landmark_candidates','model_sha256':MODELS['pose_landmarker_full.task'][2],
            'views':views,'estimated':True,'physical_scale_verified':False,
            'limitations':'Visible 2D pose candidates only. No predicted depth used. Static pose and actual surface coverage required.'}


def screen(observations,report,selected,tolerance_px=2.):
    """Reject regional pose incompatibility using fitted canonical anchors."""
    anchors={k:np.asarray(p,float) for k,p in report['fixed_anchors'].items()}
    views={v['view']:v for v in report['views'] if v['accepted']}
    rejected=[];receipts=[]
    for i in selected:
        if i not in views:continue
        P=np.asarray(views[i]['projection'],float);row=observations[i];regions={}
        errors={}
        for k in set(row)&set(anchors):
            q=P@np.r_[anchors[k],1.]
            uv=np.asarray(row[k],float)
            if q[2]>0 and uv.shape==(2,) and np.isfinite(uv).all():
                errors[k]=float(np.linalg.norm(q[:2]/q[2]-uv))
        for region,labels in REGIONS.items():
            e=[errors['b'+str(k)] for k in labels if 'b'+str(k) in errors]
            if len(e)>=2:
                bad=sum(v>3*tolerance_px for v in e)
                regions[region]={'observed':len(e),'incompatible':bad>=max(2,int(np.ceil(.6*len(e)))),
                                 'median_residual_px':float(np.median(e))}
        bad=any(v['incompatible'] for v in regions.values())
        if bad:rejected.append(i)
        receipts.append({'view':i,'regions':regions,'status':'incompatible' if bad else 'consistent' if regions else 'insufficient_evidence'})
    if len(rejected)>(len(receipts)-1)//3 or len(receipts)-len(rejected)<3:
        raise ValueError('Insufficient compatible body poses; select at least three views of the same pose')
    return {'rejected_surface_views':rejected,'views':receipts,'pose_normalization_verified':False}


def joint_candidates(report):
    anchors=report['fixed_anchors']
    return {name:anchors['b'+str(i)] for name,i in JOINTS.items() if 'b'+str(i) in anchors}
