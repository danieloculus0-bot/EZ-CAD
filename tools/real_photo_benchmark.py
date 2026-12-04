"""Offline, frozen real-photo benchmark. Never feed evaluation views or scan to reconstruction."""
import base64
import hashlib
import io
import json
from pathlib import Path
import time
import numpy as np
from PIL import Image


CANDIDATES=('glb','combined_repair_candidate','fine_feature_candidate','joint_surface_candidate',
            'reference_candidate','gap_completion_candidate','feature_completion_candidate','gap_removal_candidate')


def _asset(root,spec,limit):
    if not isinstance(spec,dict) or not isinstance(spec.get('path'),str):raise ValueError('Invalid local asset descriptor')
    path=(root/spec['path']).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size>limit:raise ValueError('Missing, external or oversized local asset')
    raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    if digest!=spec.get('sha256'):raise ValueError('Asset checksum mismatch')
    return raw,digest


def prepare(root,manifest):
    root=Path(root).resolve()
    if manifest.get('schema')!=1 or manifest.get('authorized') is not True or manifest.get('independent_scan_reviewed') is not True:
        raise ValueError('Require authorized data and independent reference scan review')
    scope=manifest.get('scope');stable=manifest.get('stable_labels')
    if scope not in ('head','body') or not isinstance(stable,list) or not 12<=len(stable)<=64 or any(not isinstance(k,str) or not k for k in stable) or len(set(stable))!=len(stable):raise ValueError('Invalid scope or stable labels')
    train=manifest.get('train');holdout=manifest.get('holdout')
    if not isinstance(train,list) or not 3<=len(train)<=48 or not isinstance(holdout,list) or not 3<=len(holdout)<=24:raise ValueError('Require 3–48 input and 3–24 held-out photos')
    seen=set();images=[];masks=[];evaluation=[];hashes={'train':[],'holdout':[]}
    for split,entries in (('train',train),('holdout',holdout)):
        for entry in entries:
            raw,digest=_asset(root,entry['photo'],10_000_000);mask,md=_asset(root,entry['mask'],4_000_000)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('PNG','JPEG') or im.getexif().get(274,1)!=1 or min(im.size)<64 or max(im.size)>4096:raise ValueError('Invalid orientation-normalized photograph')
                size=im.size;pixel_hash=hashlib.sha256(str(size).encode()+im.convert('RGB').tobytes()).hexdigest()
            if digest in seen or pixel_hash in seen:raise ValueError('Duplicate photo across benchmark splits')
            seen.update((digest,pixel_hash))
            with Image.open(io.BytesIO(mask)) as im:
                if im.format!='PNG' or im.size!=size or im.mode not in ('L','1'):raise ValueError('Require matching binary PNG mask')
                m=np.asarray(im.convert('L'))
            if not np.isin(m,[0,255]).all() or not m.any() or m.all():raise ValueError('Invalid foreground mask')
            hashes[split].append({'photo_sha256':digest,'mask_sha256':md})
            if split=='train':images.append(base64.b64encode(raw).decode());masks.append(base64.b64encode(mask).decode())
            else:
                P=np.asarray(entry['projection_mm'],float)
                if P.shape!=(3,4) or not np.isfinite(P).all() or np.linalg.matrix_rank(P[:,:3])!=3:raise ValueError('Invalid independent reference camera')
                evaluation.append((m>0,P))
    centers=[-np.linalg.solve(P[:,:3],P[:,3]) for _,P in evaluation]
    if len(np.unique(np.round(centers,6),axis=0))!=len(centers):raise ValueError('Repeated held-out camera centers')
    req={'operation':'human_generate','allow_estimate':True,'scope':scope,'stable_labels':stable,
         'images':images,'masks':masks,'neutral_indices':list(range(len(images))),
         'resolution':manifest.get('resolution',128),'auto_detail':True,'dense_detail':True}
    if manifest.get('reference_prior',False) is True:
        if scope!='body':raise ValueError('Body reference prior requires body scope')
        req['anatomical_prior']={'provider':'makehuman_hm08','reference_authorized':True}
    return req,evaluation,hashes


def heldout_scores(mesh,views):
    from ezcad.body_region_coverage import raster
    rows=[]
    for m,P in views:
        q=raster(mesh,P,m.shape);inter=int((m&q).sum());union=int((m|q).sum());total=int(m.sum())
        rows.append({'iou':inter/union,'missing_fraction':int((m&~q).sum())/total,'excess_fraction':int((q&~m).sum())/total})
    return {'views':rows,'mean_iou':float(np.mean([r['iou'] for r in rows])),
            'worst_iou':min(r['iou'] for r in rows)}


def run(root,manifest):
    import trimesh
    from ezcad.human_generate import execute
    from ezcad.human_fidelity import similarity_transform,apply_transform,landmark_errors,surface_deviation
    root=Path(root).resolve();req,views,hashes=prepare(root,manifest)
    scan=manifest['scan'];raw,scan_hash=_asset(root,scan,64_000_000)
    fmt=scan.get('format');scale=scan.get('unit_to_mm')
    if fmt not in ('ply','stl','obj') or type(scale) not in (int,float) or not np.isfinite(scale) or scale<=0:raise ValueError('Explicit scan format and physical unit conversion required')
    reference=trimesh.load(io.BytesIO(raw),file_type=fmt,force='mesh',process=True);reference.vertices*=scale
    if not reference.is_volume or len(reference.faces)>250000:raise ValueError('Require independent closed scan within fidelity budget')
    truth=manifest['reference_landmarks_mm'];alignment=manifest['alignment_labels']
    if not isinstance(truth,dict) or not isinstance(alignment,list) or len(alignment)<4 or len(set(truth)-set(alignment))<3:raise ValueError('Require four alignment and three held-out reference landmarks')
    start=time.perf_counter();result=execute(req);elapsed=time.perf_counter()-start
    anchors=result['reconstruction']['alignment_landmarks']
    if len((set(truth)&set(anchors))-set(alignment))<3:raise ValueError('Insufficient reconstructed held-out landmarks')
    transform=similarity_transform(anchors,truth,alignment,allow_scale=True)
    M=np.eye(4);M[:3,:3]=transform['scale']*np.asarray(transform['rotation']);M[:3,3]=transform['translation']
    unrotate=trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0])
    scores={};failures={}
    for key in CANDIDATES:
        item=result if key=='glb' else result.get(key,{})
        if not item.get('glb'):continue
        try:
            data=base64.b64decode(item['glb'],validate=True)
            if hashlib.sha256(data).hexdigest()!=item['artifact_sha256']:raise ValueError('Generated artifact digest mismatch')
            mesh=trimesh.load(io.BytesIO(data),file_type='glb',force='mesh',process=True)
            mesh.apply_transform(unrotate);mesh.apply_transform(M)
            if not mesh.is_volume:raise ValueError('Candidate is not closed volume')
            scores[key]={'artifact_sha256':item['artifact_sha256'],'triangles':len(mesh.faces),
                'surface':surface_deviation(mesh,reference,manifest.get('samples',10000),regions=manifest.get('regions_mm'),seed=0),
                'heldout_silhouette':heldout_scores(mesh,views)}
        except (ValueError,TypeError,KeyError,RuntimeError) as exc:failures[key]=str(exc)
    if 'glb' not in scores:raise ValueError('Observed reconstruction failed benchmark: '+str(failures))
    baseline=scores['glb'];deltas={}
    for k,s in scores.items():
        if k=='glb':continue
        deltas[k]={'chamfer_change_mm':s['surface']['chamfer_mean_mm']-baseline['surface']['chamfer_mean_mm'],
                   'heldout_mean_iou_change':s['heldout_silhouette']['mean_iou']-baseline['heldout_silhouette']['mean_iou']}
    return {'schema':1,'status':'evaluated','data_origin':'reviewed_real_capture_declaration',
            'input_hashes':hashes,'reference_scan_sha256':scan_hash,'generation_seconds':elapsed,
            'alignment':transform,'scale_estimated_from_landmarks':True,
            'landmarks':landmark_errors({k:apply_transform(transform,p) for k,p in anchors.items()},truth,alignment),
            'scores':scores,'candidate_deltas':deltas,'failed_candidates':failures,
            'limitations':'All candidates share one landmark alignment. Reference independence and data authorization are declared by operator, not verified by software. No images or meshes written by benchmark.'}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('manifest',type=Path)
    a=parser.parse_args();manifest=json.loads(a.manifest.read_text(encoding='utf-8'))
    print(json.dumps(run(a.manifest.resolve().parent,manifest),indent=2,allow_nan=False))
