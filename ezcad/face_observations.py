"""Optional local face landmark observation provider, separate from geometry inference."""
import base64
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re

import numpy as np
from PIL import Image


def configured_model():
    path=os.environ.get('EZCAD_FACE_LANDMARK_MODEL','')
    digest=os.environ.get('EZCAD_FACE_LANDMARK_SHA256','').lower()
    if not path or not re.fullmatch('[0-9a-f]{64}',digest):return None
    p=Path(path)
    try:
        if not p.is_absolute() or p.suffix.lower()!='.task' or not 0<p.stat().st_size<=32_000_000:return None
        if importlib.util.find_spec('mediapipe') is None:return None
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:return None
        return p,digest
    except (OSError,ImportError,ValueError):return None


def candidate_points(faces,width,height):
    """Convert detector observations to pixels; never trust inferred depth."""
    if len(faces)!=1:
        return {},'no_face' if not faces else 'multiple_faces'
    if len(faces[0])!=478:raise ValueError('Unexpected landmark model output')
    points={}
    for i,p in enumerate(faces[0]):
        x,y=float(p.x),float(p.y)
        if np.isfinite([x,y]).all() and 0<=x<1 and 0<=y<1:
            points[str(i)]=[x*width,y*height]
    return points,'review_required'


def reviewed_observations(candidates,selected):
    """Select explicit, visible, consistent correspondences for triangulation."""
    if not isinstance(candidates,list) or not isinstance(selected,list) or not 3<=len(candidates)==len(selected)<=48:
        raise ValueError('Require 3–48 matched reviewed views')
    out=[]
    for view,keys in zip(candidates,selected):
        if not isinstance(view,dict) or not isinstance(keys,list) or not keys or len(keys)>478 or any(not isinstance(k,str) for k in keys) or len(set(keys))!=len(keys):
            raise ValueError('Invalid reviewed landmark selection')
        if not set(keys)<=set(view):raise ValueError('Selection contains an unavailable observation')
        checked={}
        for key in keys:
            p=np.asarray(view[key],dtype=float)
            if not key.isdecimal() or str(int(key))!=key or not 0<=int(key)<478 or p.shape!=(2,) or not np.isfinite(p).all() or np.any(p<0) or np.any(p>4096):
                raise ValueError('Invalid reviewed landmark coordinate')
            checked[key]=p.tolist()
        out.append(checked)
    return out


def detect(req):
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated facial landmark observations')
    images=req.get('images')
    if not isinstance(images,list) or not 1<=len(images)<=48:raise ValueError('Choose 1–48 photographs')
    config=configured_model()
    if config is None:raise ValueError('Optional local landmark runtime and verified model are not configured')
    path,digest=config
    # The model asset is explicitly provisioned by the owner. No download or
    # external service call, and no intermediate image files.
    import mediapipe as mp
    vision=mp.tasks.vision
    options=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(path)),
        running_mode=vision.RunningMode.IMAGE,num_faces=2,min_face_detection_confidence=.65,
        min_face_presence_confidence=.65,output_face_blendshapes=False,output_facial_transformation_matrixes=False)
    total=0;pixel_total=0;views=[]
    with vision.FaceLandmarker.create_from_options(options) as detector:
        for encoded in images:
            if not isinstance(encoded,str) or len(encoded)>13_333_336:raise ValueError('Image exceeds byte budget')
            raw=base64.b64decode(encoded,validate=True);total+=len(raw)
            if not raw or total>48_000_000:raise ValueError('Capture exceeds byte budget')
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('PNG','JPEG') or min(im.size)<32 or max(im.size)>4096 or im.getexif().get(274,1)!=1:
                    raise ValueError('Use bounded orientation-normalized photos')
                w,h=im.size;pixel_total+=w*h
                if pixel_total>64_000_000:raise ValueError('Capture exceeds pixel budget')
                from .auto_camera import camera_hint
                hint=camera_hint(im)
                rgb=np.ascontiguousarray(im.convert('RGB'))
            result=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb))
            points,state=candidate_points(result.face_landmarks,w,h)
            # Monocular relative depth (detector units, scaled like x): a shape
            # hint for the face prior, never treated as measured depth.
            depths={str(i):float(p.z)*w for i,p in enumerate(result.face_landmarks[0]) if str(i) in points} if len(result.face_landmarks)==1 else {}
            views.append({'source_sha256':hashlib.sha256(raw).hexdigest(),'dimensions':[w,h],
                'candidates':points,'candidate_depths':depths,'status':state,'detected_faces':len(result.face_landmarks),'camera_hint':hint})
    return {'method':'local_face_landmark_candidates','model_sha256':digest,'views':views,
        'estimated':True,'requires_visibility_review':True,'physical_scale_verified':False,
        'limitations':'Predicted 2D observations only. Occluded landmarks may be inferred by the detector. Review actual visibility and consistent expression before triangulation; no identity matching or metric depth prediction.'}


def render_landmarker():
    """Callable rgb -> (468, 2) pixel landmarks for synthetic renders of a
    local seed mesh, or None when the verified model is not provisioned."""
    config=configured_model()
    if config is None:return None
    import mediapipe as mp
    vision=mp.tasks.vision
    options=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(config[0])),
        running_mode=vision.RunningMode.IMAGE,num_faces=1,min_face_detection_confidence=.5)
    def detect_render(rgb):
        rgb=np.ascontiguousarray(rgb,dtype=np.uint8);h,w=rgb.shape[:2]
        with vision.FaceLandmarker.create_from_options(options) as detector:
            faces=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb)).face_landmarks
        if len(faces)!=1:return None
        return np.array([[p.x*w,p.y*h] for p in faces[0][:468]],float)
    return detect_render


def execute(req):
    if req.get('operation')=='human_detect':return detect(req)
    if req.get('operation')=='human_reviewed_auto_camera':
        from .auto_camera import execute as auto
        observations=reviewed_observations(req.get('candidates'),req.get('selected'))
        hints=req.get('camera_hints')
        if not isinstance(hints,list) or len(hints)!=len(observations) or any(not isinstance(h,dict) for h in hints):
            raise ValueError('Supply one detector camera hint per reviewed view')
        views=[{'dimensions':h.get('dimensions'),'focal_px_prior':h.get('focal_px_prior'),'observations':obs} for h,obs in zip(hints,observations)]
        return auto({**req,'views':views})
    if req.get('operation')=='human_reviewed_bootstrap':
        from .anchor_bootstrap import execute as bootstrap
        observations=reviewed_observations(req.get('candidates'),req.get('selected'))
        intrinsics=req.get('intrinsics')
        if not isinstance(intrinsics,list) or len(intrinsics)!=len(observations):
            raise ValueError('Supply intrinsics for each reviewed view')
        views=[{'intrinsics':K,'observations':obs} for K,obs in zip(intrinsics,observations)]
        return bootstrap({**req,'views':views})
    if req.get('operation')=='human_reviewed_landmarks':
        from .human_geometry import triangulate
        observations=reviewed_observations(req.get('candidates'),req.get('selected'))
        return triangulate(req.get('cameras'),observations,req.get('max_error_px',2.))
    raise ValueError('Unsupported landmark observation operation')
