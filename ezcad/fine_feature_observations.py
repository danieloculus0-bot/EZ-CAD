"""Local fine-feature detector adapters. Predictions are 2D candidates only."""
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import numpy as np
from PIL import Image
from .anatomical_features import CHAINS,DIGITS

FACE={
    'left_eye_inner':362,'left_eye_upper':386,'left_eye_outer':263,'left_eye_lower':374,
    'right_eye_inner':133,'right_eye_upper':159,'right_eye_outer':33,'right_eye_lower':145,
    'nose_bridge':168,'nose_tip':1,'nose_left_ala':327,'nose_right_ala':98,
    'mouth_left_corner':291,'mouth_upper_mid':0,'mouth_right_corner':61,'mouth_lower_mid':17,
    'left_jaw_angle':397,'left_jaw_mid':379,'left_jaw_chin':152,
    'right_jaw_angle':172,'right_jaw_mid':150,'right_jaw_chin':152}


def face_points(points):
    return {k:points[str(i)] for k,i in FACE.items() if str(i) in points}


def hand_model():
    from .human_runtime import available
    path=os.environ.get('EZCAD_HAND_LANDMARK_MODEL','')
    digest=os.environ.get('EZCAD_HAND_LANDMARK_SHA256','').lower()
    if not path or not re.fullmatch('[0-9a-f]{64}',digest) or not available('mediapipe'):return None
    p=Path(path)
    try:
        if not p.is_absolute() or p.suffix.lower()!='.task' or not 0<p.stat().st_size<=32_000_000:return None
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:return None
        return p,digest
    except OSError:return None


def hand_points(hands,width,height,body,explicit_side=None):
    # Anatomical side comes from a body wrist or explicitly reviewed close-up,
    # never from the detector's potentially mirrored handedness classifier.
    if explicit_side not in (None,'left','right'):raise ValueError('Invalid reviewed hand side')
    if explicit_side is not None and len(hands)!=1:return {}
    choices={}
    for hand in hands:
        if len(hand)!=21:continue
        uv=np.asarray([[float(p.x)*width,float(p.y)*height] for p in hand])
        if not np.isfinite(uv).all() or not (0<=uv[0,0]<width and 0<=uv[0,1]<height):continue
        if explicit_side is not None:side=explicit_side
        else:
            distances=sorted((float(np.linalg.norm(uv[0]-np.asarray(body[k]))),side)
                             for k,side in (('b15','left'),('b16','right')) if k in body)
            if not distances or distances[0][0]>.05*np.hypot(width,height):continue
            if len(distances)>1 and distances[1][0]-distances[0][0]<.02*np.hypot(width,height):continue
            side=distances[0][1]
        choices.setdefault(side,[]).append(uv)
    out={}
    for side,items in choices.items():
        if len(items)!=1:continue
        uv=items[0]
        for j,digit in enumerate(DIGITS):
            for k,p in zip(CHAINS[side+'_'+digit],uv[1+4*j:5+4*j]):
                if 0<=p[0]<width and 0<=p[1]<height:out[k]=p.tolist()
    return out


def face_crop(body,width,height):
    """Body-guided crop in original photo pixels; never resample landmark coordinates."""
    def point(k):
        p=np.asarray(body.get(k,[]),float)
        return p if p.shape==(2,) and np.isfinite(p).all() and 0<=p[0]<width and 0<=p[1]<height else None
    nose=point('b0');left=point('b7');right=point('b8')
    ls=point('b11');rs=point('b12')
    if nose is None:return None
    scales=[]
    if left is not None and right is not None:scales.append(float(np.linalg.norm(left-right)))
    if ls is not None and rs is not None:
        scales.extend((.52*float(np.linalg.norm(ls-rs)),.85*float(np.linalg.norm(nose-(ls+rs)/2))))
    if not scales or max(scales)<12:return None
    span=max(scales);center=np.mean([p for p in (nose,left,right) if p is not None],axis=0)
    radius=max(32.,1.15*span)
    lo=np.maximum(0,np.floor(center-radius).astype(int));hi=np.minimum([width,height],np.ceil(center+radius).astype(int))
    if np.min(hi-lo)<32 or np.prod(hi-lo)>.8*width*height:return None
    return tuple(map(int,(*lo,*hi))),nose,span


def _detect_faces(photos,body,ids,config):
    from .face_observations import candidate_points
    import mediapipe as mp
    vision=mp.tasks.vision
    options=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(config[0])),
        running_mode=vision.RunningMode.IMAGE,num_faces=2,min_face_detection_confidence=.65,
        min_face_presence_confidence=.65,output_face_blendshapes=False,output_facial_transformation_matrixes=False)
    result={};diagnostics={};total=pixels=0
    with vision.FaceLandmarker.create_from_options(options) as detector:
        for i in ids:
            raw=base64.b64decode(photos[i],validate=True);total+=len(raw)
            if not raw or len(raw)>10_000_000 or total>48_000_000:raise ValueError('Capture exceeds byte budget')
            with Image.open(io.BytesIO(raw)) as im:
                w,h=im.size;pixels+=w*h
                if im.format not in ('PNG','JPEG') or min(w,h)<32 or max(w,h)>4096 or im.getexif().get(274,1)!=1 or pixels>64_000_000:
                    raise ValueError('Use bounded orientation-normalized photographs')
                rgb=np.ascontiguousarray(im.convert('RGB'))
            crop=face_crop(body[i],w,h);points={};mode='full_photo'
            windows=[crop[0],(0,0,w,h)] if crop is not None else [(0,0,w,h)]
            for x0,y0,x1,y1 in windows:
                data=np.ascontiguousarray(rgb[y0:y1,x0:x1])
                response=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=data))
                local,state=candidate_points(response.face_landmarks,x1-x0,y1-y0)
                if state=='multiple_faces':
                    # Do not pick an arbitrary face in an ambiguous capture.
                    continue
                if not local:continue
                local={k:[p[0]+x0,p[1]+y0] for k,p in local.items()}
                if crop is not None:
                    _,nose,span=crop
                    if '1' not in local or np.linalg.norm(np.asarray(local['1'])-nose)>.4*span:continue
                points=local;mode='body_guided_original_pixel_crop' if (x0,y0,x1,y1)!=(0,0,w,h) else 'full_photo'
                break
            result[i]=face_points(points)
            diagnostics[i]={'face_observation_source':mode if points else 'no_qualified_face',
                'face_candidate_count':len(result[i]),'crop_attempted':crop is not None,
                'source_image_dimensions':[w,h]}
    return result,diagnostics


def detect(photos,body,selected,sides=None):
    from .face_observations import configured_model
    sides=sides or {};out=[{} for _ in photos];receipts={}
    face=configured_model();hand=hand_model()
    ids=sorted(set(selected))
    face_receipts={}
    if face is not None and ids:
        faces,face_receipts=_detect_faces(photos,body,ids,face)
        for i,row in faces.items():out[i].update(row)
    if hand is not None:
        import mediapipe as mp
        vision=mp.tasks.vision
        options=vision.HandLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(hand[0])),
            running_mode=vision.RunningMode.IMAGE,num_hands=2,min_hand_detection_confidence=.65,
            min_hand_presence_confidence=.65)
        with vision.HandLandmarker.create_from_options(options) as detector:
            for i in ids:
                with Image.open(io.BytesIO(base64.b64decode(photos[i],validate=True))) as im:
                    w,h=im.size;rgb=np.ascontiguousarray(im.convert('RGB'))
                r=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb))
                out[i].update(hand_points(r.hand_landmarks,w,h,body[i],sides.get(i)))
    for i in ids:receipts[i]={'candidate_count':len(out[i]),'status':'automatic_2d_candidate',**face_receipts.get(i,{})}
    return out,{'face_model_sha256':face[1] if face else None,'hand_model_sha256':hand[1] if hand else None,
        'views':receipts,'predicted_depth_used':False,'toe_and_ear_detector_available':False,
        'visibility_verified':False}
