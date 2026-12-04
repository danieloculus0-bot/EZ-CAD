"""Integrity-gated action figure finishing, independent of the original mesh."""
import base64
import hashlib
import io
import zipfile
from xml.etree import ElementTree as ET
import cv2
import numpy as np
import trimesh

CORE='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'


def frame(anchors):
    labels=('b11','b12','b23','b24','b27','b28')
    if not all(k in anchors for k in labels):raise ValueError('Need visible shoulders, hips and ankles')
    p=np.array([anchors[k] for k in labels],float)
    if p.shape!=(6,3) or not np.isfinite(p).all():raise ValueError('Invalid figure landmarks')
    shoulder=p[:2].mean(0);hip=p[2:4].mean(0);ankle=p[4:].mean(0)
    up=shoulder-ankle;length=float(np.linalg.norm(up))
    if length<=1e-8:raise ValueError('Degenerate figure height')
    up/=length
    if min((shoulder-hip)@up,(hip-ankle)@up)<.1*length:raise ValueError('Choose an approximately standing pose')
    right=p[1]-p[0]+p[3]-p[2];right-=up*(right@up)
    if np.linalg.norm(right)<.05*length:raise ValueError('Degenerate left-right axis')
    right/=np.linalg.norm(right)
    return np.stack((right,np.cross(up,right),up))


def size_figure(mesh,R,height_inches):
    if type(height_inches) not in (int,float) or not np.isfinite(height_inches) or not 2<=height_inches<=12:
        raise ValueError('Choose a 2–12 inch finished figure height')
    out=mesh.copy();out.vertices=np.asarray(out.vertices)@R.T
    if out.extents[2]<=1e-8:raise ValueError('Degenerate upright height')
    out.vertices*=25.4*height_inches/out.extents[2]
    origin=out.bounds.mean(0);origin[2]=out.bounds[0,2];out.vertices-=origin
    if not out.is_volume or out.body_count!=1 or np.any(out.area_faces<=1e-12):raise ValueError('Require one closed body without degenerate faces')
    out.visual=trimesh.visual.ColorVisuals(mesh=out)
    return out


def three_mf(mesh):
    ET.register_namespace('',CORE)
    def tag(name):return '{'+CORE+'}'+name
    root=ET.Element(tag('model'),{'unit':'millimeter'})
    resources=ET.SubElement(root,tag('resources'));obj=ET.SubElement(resources,tag('object'),{'id':'1','type':'model'})
    m=ET.SubElement(obj,tag('mesh'));vertices=ET.SubElement(m,tag('vertices'));triangles=ET.SubElement(m,tag('triangles'))
    for x,y,z in mesh.vertices:ET.SubElement(vertices,tag('vertex'),dict(x=str(float(x)),y=str(float(y)),z=str(float(z))))
    for a,b,c in mesh.faces:ET.SubElement(triangles,tag('triangle'),dict(v1=str(int(a)),v2=str(int(b)),v3=str(int(c))))
    build=ET.SubElement(root,tag('build'));ET.SubElement(build,tag('item'),{'objectid':'1'})
    types=ET.Element('Types',{'xmlns':'http://schemas.openxmlformats.org/package/2006/content-types'})
    ET.SubElement(types,'Default',{'Extension':'rels','ContentType':'application/vnd.openxmlformats-package.relationships+xml'})
    ET.SubElement(types,'Default',{'Extension':'model','ContentType':'application/vnd.ms-package.3dmanufacturing-3dmodel+xml'})
    rel=ET.Element('Relationships',{'xmlns':'http://schemas.openxmlformats.org/package/2006/relationships'})
    ET.SubElement(rel,'Relationship',{'Id':'rel0','Type':'http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel','Target':'/3D/3dmodel.model'})
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,node in (('[Content_Types].xml',types),('_rels/.rels',rel),('3D/3dmodel.model',root)):
            z.writestr(name,ET.tostring(node,encoding='utf-8',xml_declaration=True))
    return buf.getvalue()


def evidence(result,projections,selected):
    anchors=result['reconstruction']['alignment_landmarks'];R=frame(anchors)
    if len(selected)<4:raise ValueError('Need at least four accepted surrounding surface views')
    center=np.mean([anchors[k] for k in ('b11','b12','b23','b24')],axis=0)
    angles=[]
    for i in selected:
        P=np.asarray(projections[i],float);v=R@(-np.linalg.solve(P[:,:3],P[:,3])-center)
        if np.linalg.norm(v[:2])>1e-8:angles.append(np.arctan2(v[1],v[0]))
    a=np.sort(angles);gap=float(np.degrees(np.diff(np.r_[a,a[0]+2*np.pi]).max())) if len(a)>=4 else 360.
    if gap>135:raise ValueError('Capture has an unsupported surrounding view sector; add rear or side photographs')
    if not all(k in anchors for k in ('b0','b7','b8')):raise ValueError('Need visible nose and both ear anchors')
    span=float(np.linalg.norm(np.asarray(anchors['b7'])-anchors['b8']))
    if not np.isfinite(span) or span<=1e-8:raise ValueError('Degenerate head landmark span')
    fine=result['reconstruction'].get('fine_anatomical_features',{})
    points={}
    for k,v in fine.get('landmarks',{}).items():
        e=fine.get('evidence',{}).get(k,{})
        ids=set(e.get('views',[]))
        if e.get('status')=='triangulated_estimate' and len(ids)>=3 and ids<=set(selected) and e.get('holdout_view') in ids:
            if k.startswith(('nose_','left_eye_','right_eye_','mouth_','left_jaw_','right_jaw_')):
                points[k]=v
    if 'nose_tip' not in points or not any(k.startswith('left_eye_') for k in points) or not any(k.startswith('right_eye_') for k in points) or len(points)<6:
        raise ValueError('Need independent facial detail: nose, both eyes and at least six facial landmarks; add clear same-pose face photographs')
    return anchors,R,span,points,gap


def assess(mesh,rows,projections,selected,anchors,span,points):
    from .surface_coverage import evaluate
    from .human_fidelity import SurfaceIndex
    from .body_region_coverage import raster
    if not mesh.is_volume or mesh.body_count!=1 or len(mesh.faces)>250000 or not np.isfinite(mesh.vertices).all() or np.any(mesh.area_faces<=1e-12):
        raise ValueError('Candidate is not one valid closed nondegenerate body')
    coverage=evaluate(mesh,rows,projections,selected,anchors,budget=2048)
    unseen=coverage['overall']['unseen_fraction'];head=coverage['regions'].get('head',{})
    if unseen is None or unseen>.30 or head.get('unseen_fraction') is None or head['unseen_fraction']>.30:
        raise ValueError('Insufficient observed body or head surface coverage')
    distance,_,_,_=SurfaceIndex(mesh).query(np.asarray(list(points.values()),float))
    # Distance is only consistency with triangulated features, not likeness certification.
    if max(distance)>.08*span or np.mean(distance)>.04*span:
        raise ValueError('Candidate surface disagrees with observed facial landmarks')
    ious=[]
    for i in selected:
        m=np.asarray(rows[i]['mask'],bool);P=np.asarray(projections[i],float);h,w=m.shape
        s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h;m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        q=raster(mesh,P,m.shape);union=int((q|m).sum())
        ious.append(float((q&m).sum()/union) if union else 0.)
    if min(ious)<.88 or np.mean(ious)<.93:raise ValueError('Candidate disagrees with source silhouettes')
    return {'unseen_area_fraction':unseen,'head_unseen_fraction':head['unseen_fraction'],
        'face_landmark_count':len(points),'face_mean_error_relative_to_ear_span':float(np.mean(distance)/span),
        'face_max_error_relative_to_ear_span':float(max(distance)/span),'mean_silhouette_iou':float(np.mean(ious)),
        'minimum_silhouette_iou':min(ious),'per_view_iou':dict(zip(selected,ious)),
        'likeness_independently_verified':False}


def repair_print_candidate(mesh,out,rows,projections,selected,anchors,R,span,points,height_inches):
    """Map physical-space repair back into the original camera frame."""
    from .figure_thickness_repair import repair
    from .figure_head_refine import _views
    from .body_region_coverage import raster
    from .human_fidelity import SurfaceIndex
    v=np.asarray(mesh.vertices)@R.T
    scale=25.4*height_inches/np.ptp(v[:,2])
    bounds=np.stack((v.min(0),v.max(0)))*scale
    origin=bounds.mean(0);origin[2]=bounds[0,2]
    face=np.asarray(list(points.values()),float)
    physical=face@R.T*scale-origin
    base_error,_,_,_=SurfaceIndex(mesh).query(face)
    masks,matrices=_views(rows,projections,selected,limit=1536)
    baseline=[raster(mesh,P,m.shape) for P,m in zip(matrices,masks)]
    def canonical(trial):
        restored=trial.copy();restored.vertices=((np.asarray(trial.vertices)+origin)/scale)@R
        return restored
    def validate(trial):
        restored=canonical(trial)
        error,_,_,_=SurfaceIndex(restored).query(face)
        if np.any(error>base_error+.002*span) or error.mean()>base_error.mean()+.001*span:
            return False,{'reason':'face_landmark_regression'}
        records=[]
        for i,m,P,old in zip(selected,masks,matrices,baseline):
            new=raster(restored,P,m.shape)
            added=int((new&~old&~m).sum());lost=int((old&~new&m).sum())
            records.append({'view':i,'new_unsupported_pixels':added,'lost_observed_pixels':lost})
            # Strict local gate: global IoU alone can hide an entire distorted finger.
            if added>2 or lost>2:return False,{'reason':'local_silhouette_regression','views':records}
        return True,{'reason':'all_views_and_facial_landmarks_preserved','views':records,
                    'max_face_error_increase_relative':float(np.max(error-base_error)/span)}
    trial,receipt=repair(out,physical,validate,minimum_mm=.8)
    if not receipt['accepted']:return out,None,receipt
    score=assess(canonical(trial),rows,projections,selected,anchors,span,points)
    return trial,score,receipt


def candidate(result,rows,projections,selected,height_inches):
    from .hybrid import MAX_MESH_BYTES
    from .generation import reconstruction_quality
    failures=[]
    try:anchors,R,span,points,gap=evidence(result,projections,selected)
    except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:return {'available':False,'reason':str(exc)}
    qualified=[];head_seeds=[];head_receipt={'accepted':False,'reason':'no_usable_head_seed'}
    from .human_fidelity import SurfaceIndex
    for name in ('glb','combined_repair_candidate','fine_feature_candidate','joint_surface_candidate'):
        item=result if name=='glb' else result.get(name)
        if not item or not item.get('glb'):continue
        try:
            raw=base64.b64decode(item['glb'],validate=True)
            if hashlib.sha256(raw).hexdigest()!=item['artifact_sha256']:raise ValueError('Source digest mismatch')
            mesh=trimesh.load(io.BytesIO(raw),file_type='glb',force='mesh',process=True)
            mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0]))
            if mesh.is_volume and mesh.body_count==1 and len(mesh.faces)<=250000:
                distances,_,_,_=SurfaceIndex(mesh).query(np.asarray(list(points.values()),float))
                if np.isfinite(distances).all() and max(distances)<=.15*span:
                    head_seeds.append((float(np.mean(distances)),name,mesh))
            receipt=assess(mesh,rows,projections,selected,anchors,span,points)
            qualified.append((name,mesh,receipt))
        except (ValueError,TypeError,KeyError,RuntimeError,np.linalg.LinAlgError,cv2.error) as exc:failures.append({'candidate':name,'reason':str(exc)})
    # Bound the extra workload to one seed, preferring an already qualified
    # source. If none passes, try repairing the closest valid facial surface.
    if qualified:
        name,mesh,_=min(qualified,key=lambda x:(x[2]['face_mean_error_relative_to_ear_span'],-x[2]['mean_silhouette_iou']))
        seed=(name,mesh)
    elif head_seeds:
        _,name,mesh=min(head_seeds,key=lambda x:x[0]);seed=(name,mesh)
    else:seed=None
    if seed is not None:
        name,mesh=seed
        from .figure_head_refine import refine
        try:
            trial,head_receipt=refine(mesh,rows,projections,selected,anchors,R,span,points)
            head_receipt['source_candidate']=name
            if head_receipt['accepted']:
                score=assess(trial,rows,projections,selected,anchors,span,points)
                qualified.append(('head_refined_'+name,trial,score))
        except (ValueError,TypeError,KeyError,RuntimeError,ImportError,np.linalg.LinAlgError,cv2.error) as exc:
            head_receipt.update(accepted=False,reason=str(exc),source_candidate=name)
    if not qualified:return {'available':False,'reason':'No candidate meets figure integrity gates','candidate_failures':failures,'head_refinement':head_receipt}
    # Prefer measured face consistency, then silhouette fit; no generic reference
    # replacement. Keep the original when candidates tie.
    from .figure_print_integrity import inspect
    print_failures=[];repairable=[];chosen=None;repair_receipt={'accepted':False,'reason':'not_needed'}
    # First prefer unchanged, photo-qualified candidates. Only attempt local
    # thickening when none already meets the physical integrity requirement.
    for name,mesh,receipt in sorted(qualified,key=lambda x:(x[2]['face_mean_error_relative_to_ear_span'],-x[2]['mean_silhouette_iou'])):
        try:
            out=size_figure(mesh,R,height_inches)
            integrity=inspect(out,minimum_mm=.8)
            if integrity['accepted']:
                chosen=(name,out,receipt,integrity);break
            print_failures.append({'candidate':name,'reason':integrity['reason'],'print_integrity':integrity})
            if integrity['reason']=='thin_features_detected':
                repairable.append((name,mesh,out,receipt))
        except (ValueError,TypeError,KeyError,RuntimeError,np.linalg.LinAlgError) as exc:
            print_failures.append({'candidate':name,'reason':str(exc)})
    if chosen is None:
        for name,mesh,out,receipt in repairable[:2]:
            try:
                trial,score,repair_receipt=repair_print_candidate(mesh,out,rows,projections,selected,anchors,R,span,points,height_inches)
                if repair_receipt['accepted'] and score is not None:
                    integrity=repair_receipt['after']
                    chosen=(name,trial,score,integrity);break
                print_failures.append({'candidate':name,'reason':repair_receipt['reason'],'thickness_repair':repair_receipt})
            except (ValueError,TypeError,KeyError,RuntimeError,ImportError,np.linalg.LinAlgError,cv2.error) as exc:
                print_failures.append({'candidate':name,'reason':str(exc)})
    if chosen is None:
        return {'available':False,'reason':'No photographically qualified candidate passed print integrity',
                'candidate_failures':failures+print_failures,'head_refinement':head_receipt}
    name,out,receipt,integrity=chosen
    try:
        stl=out.export(file_type='stl');mf=three_mf(out)
        glb=out.copy();glb.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]));data=glb.export(file_type='glb')
        if len(data)>MAX_MESH_BYTES or len(stl)>16_000_000 or len(mf)>16_000_000:raise ValueError('Figure exceeds output byte budget')
        quality=reconstruction_quality(data)
        if not quality['watertight'] or quality['volume_mm3'] is None or quality['components']!=1:raise ValueError('Figure failed native reload')
        receipt.update(source_candidate=name,candidate_failures=failures+print_failures,head_refinement=head_receipt,print_integrity=integrity,thickness_repair=repair_receipt,height_inches=float(height_inches),
            height_mm=float(out.extents[2]),longest_extent_mm=float(max(out.extents)),largest_camera_gap_deg=gap,
            source_mesh_modified=False,minimum_feature_thickness_verified=False,print_supports_verified=False,
            scale_user_selected=True,estimated=True)
        return {'available':True,'glb':base64.b64encode(data).decode(),'stl':base64.b64encode(stl).decode(),
            'three_mf':base64.b64encode(mf).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'quality':quality,'reconstruction':receipt,'estimated':True}
    except (ValueError,TypeError,KeyError,RuntimeError,np.linalg.LinAlgError) as exc:return {'available':False,'reason':str(exc),'candidate_failures':failures}
