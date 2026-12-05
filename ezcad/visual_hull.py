"""EZ-CAD calibrated orthographic and perspective silhouette reconstruction, CPU only."""
import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates
from skimage.measure import marching_cubes
import trimesh


def reconstruct(masks, cameras, bounds, resolution=128, envelope=None, support=None):
    """Intersect silhouette constraints in physical coordinates. Not a learned model.

    Cameras are 2x4 orthographic or 3x4 pinhole projection matrices mapping world mm to pixel centers.
    Perspective inputs must be undistorted, square-pixel and have positive depth throughout bounds.
    Masks must be calibrated binary arrays, with the full subject in frame.
    """
    if type(resolution) is not int or resolution not in (64,128,192,256):
        raise ValueError('Choose 64, 128, 192 or 256')
    if not 3 <= len(masks) == len(cameras) <= 12:
        raise ValueError('Require 3–12 calibrated silhouettes')
    bounds=np.asarray(bounds,dtype=float)
    if bounds.shape!=(2,3) or not np.isfinite(bounds).all() or np.max(np.abs(bounds))>1e6 or np.any(bounds[1]<=bounds[0]):
        raise ValueError('Invalid reconstruction bounds')
    prepared,normals,camera_types=prepare_views(masks,cameras,bounds)
    if np.linalg.matrix_rank(np.asarray(normals),tol=.05)<3:
        raise ValueError('Require three independent camera directions')
    axes=[np.linspace(lo,hi,resolution) for lo,hi in zip(*bounds)]
    spacing=(bounds[1]-bounds[0])/(resolution-1)
    field=np.empty(resolution**3,dtype=np.float32)
    plane=resolution**2
    for start in range(0,len(field),65536):
        ids=np.arange(start,min(start+65536,len(field)))
        pts=np.stack([axes[0][ids//plane],axes[1][ids//resolution%resolution],axes[2][ids%resolution]],axis=1)
        values=np.full(len(pts),np.inf,dtype=np.float32)
        for view in prepared:
            np.minimum(values,sample_view(view,pts,bounds),out=values)
        if envelope is not None:
            # Optional inferred bound (e.g. anatomical) where no view constrains.
            np.minimum(values,envelope(pts),out=values)
        if support is not None:
            # Optional evidence-backed solid that carving may not remove.
            np.maximum(values,support(pts),out=values)
        field[start:start+len(ids)]=values
    field=field.reshape((resolution,)*3)
    if field.max()<=0:raise ValueError('Silhouettes have no common volume')
    if any(np.max(np.take(field,i,axis=a))>=0 for a in range(3) for i in (0,-1)):
        raise ValueError('Reconstruction touches bounds; expand calibrated volume')
    vertices,faces,_,_=marching_cubes(field,level=0,spacing=tuple(spacing),gradient_direction='ascent',allow_degenerate=False)
    if len(faces)>250000:raise ValueError('Reconstruction exceeds native triangle budget')
    mesh=trimesh.Trimesh(vertices=vertices+bounds[0],faces=faces,process=False)
    if not mesh.is_volume:raise ValueError('Silhouette reconstruction is not a closed positive volume')
    return mesh,{'method':'calibrated_silhouette_intersection','actual_neural_inference':False,'views':len(masks),'resolution':resolution,'samples':resolution**3,'triangles':len(mesh.faces),'bounds_mm':mesh.bounds.tolist(),'volume_mm3':float(mesh.volume),'watertight':bool(mesh.is_watertight),'camera_calibration_assumed':True,'camera_types':camera_types,'limitations':'Visual hull; hidden concavities cannot be recovered from silhouettes. Calibration accuracy is user-supplied.'}


def prepare_views(masks, cameras, bounds):
    """Validate calibrated views and build per-view silhouette distance fields.

    Shared by reconstruct() and ezcad.view_selection so both use one camera
    convention. Returns (prepared, viewing_normals, camera_types); bounds must
    already be a validated (2,3) array.
    """
    from itertools import product
    prepared=[];normals=[];camera_types=[]
    corners=np.asarray(list(product(*zip(bounds[0],bounds[1]))))
    for mask,camera in zip(masks,cameras):
        mask=np.asarray(mask);camera=np.asarray(camera,dtype=float)
        if mask.ndim!=2 or min(mask.shape)<16 or max(mask.shape)>2048 or not np.isin(mask,[0,1]).all():
            raise ValueError('Use binary silhouette masks, 16–2048 pixels per side')
        mask=mask.astype(bool)
        if not mask.any() or mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():
            raise ValueError('Silhouette empty or clipped at frame boundary')
        if camera.shape not in ((2,4),(3,4)) or not np.isfinite(camera).all():raise ValueError('Invalid camera projection')
        perspective=camera.shape==(3,4)
        if perspective:
            norm=np.linalg.norm(camera[2,:3])
            if norm<=1e-12:raise ValueError('Invalid pinhole depth axis')
            camera=camera/norm
            normal=camera[2,:3]
            depth=corners@normal+camera[2,3]
            if np.min(depth)<=1e-6:raise ValueError('Perspective bounds must be in front of every camera')
            u=camera[0,:3]-(camera[0,:3]@normal)*normal
            v=camera[1,:3]-(camera[1,:3]@normal)*normal
        else:
            u,v=camera[:,:3]
        scale=np.linalg.norm(u)
        if not 1e-6<=scale<=1e6 or not np.isclose(np.linalg.norm(v),scale,rtol=1e-5,atol=0) or abs(u@v)>scale**2*1e-5:
            raise ValueError('Camera must be calibrated with square pixels and zero skew')
        normals.append(normal if perspective else np.cross(u,v)/scale**2)
        camera_types.append('perspective' if perspective else 'orthographic')
        sdf=(distance_transform_edt(mask)-distance_transform_edt(~mask)).astype(np.float32)/scale
        prepared.append((camera,sdf,perspective))
    return prepared,normals,camera_types


def sample_view(view, pts, bounds):
    """Approximate signed world distance (mm, positive inside) to one view's silhouette cone."""
    camera,sdf,perspective=view
    px=pts@camera[:,:3].T+camera[:,3]
    if perspective:
        depth=px[:,2]
        px=px[:,:2]/depth[:,None]
    sample=map_coordinates(sdf,[px[:,1],px[:,0]],order=1,mode='constant',cval=-float(max(bounds[1]-bounds[0])),prefilter=False)
    if perspective:sample*=depth
    return sample


def execute(req):
    """In-memory API for binary PNG masks and explicit calibrated projections."""
    import base64,hashlib,io
    from PIL import Image
    from .hybrid import MAX_MESH_BYTES
    from .generation import reconstruction_quality
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    images=req.get('masks')
    selection=req.get('view_selection')
    if selection is not None:
        from .view_selection import MAX_CANDIDATES,OPTIONS
        if not isinstance(selection,dict) or set(selection)-OPTIONS:raise ValueError('Invalid view selection options')
        limit=MAX_CANDIDATES
    else:limit=12
    if not isinstance(images,list) or not 3<=len(images)<=limit:raise ValueError(f'Supply 3–{limit} binary PNG masks')
    masks=[];hashes=[];total=0
    for encoded in images:
        if not isinstance(encoded,str) or len(encoded)>5_600_000:raise ValueError('Mask exceeds byte limit')
        raw=base64.b64decode(encoded,validate=True);total+=len(raw)
        if total>24_000_000:raise ValueError('Masks exceed total byte budget')
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!='PNG' or im.mode not in ('1','L') or min(im.size)<16 or max(im.size)>2048:
                raise ValueError('Use binary grayscale PNG masks')
            pixels=np.asarray(im.convert('L'))
            if not np.isin(pixels,[0,255]).all():raise ValueError('Masks must contain only black and white')
            masks.append(pixels==255)
        hashes.append(hashlib.sha256(raw).hexdigest())
    cameras=req.get('cameras')
    if not isinstance(cameras,list) or len(cameras)!=len(masks):raise ValueError('Supply a calibrated camera for each mask')
    kind=req.get('operation','calibrated_hull')
    selection_report=None
    if selection is not None:
        # Opt-in: reject incoherent views, then keep the views that carve the most volume.
        from .view_selection import select_views
        if req.get('bounds_mm') is None:raise ValueError('View selection requires calibrated bounds_mm')
        chosen,selection_report=select_views(masks,cameras,req['bounds_mm'],**selection)
        selection_report['selected_source_hashes']=[hashes[i] for i in chosen]
        masks=[masks[i] for i in chosen];cameras=[cameras[i] for i in chosen]
    if kind=='calibrated_prior':
        from .silhouette_prior import refine_prior
        from .hybrid import load_body
        prior=req.get('prior')
        if not isinstance(prior,dict) or any(k not in prior for k in ('source','format','size_mm','tx','ty','tz','rx','ry','rz')):
            raise ValueError('Explicit prior mesh scale and placement are required')
        if any(type(prior[k]) not in (int,float) or not np.isfinite(prior[k]) for k in ('size_mm','tx','ty','tz','rx','ry','rz')):
            raise ValueError('Invalid calibrated prior placement')
        original,digest=load_body(prior)
        mesh,receipt=refine_prior(original,masks,cameras,req.get('max_shift_mm'),req.get('iterations',6))
        receipt.update(prior_source_sha256=digest,actual_neural_inference=False,prior_origin='supplied geometry; provenance not independently verified')
    elif kind=='calibrated_hull':
        mesh,receipt=reconstruct(masks,cameras,req.get('bounds_mm'),req.get('resolution',128))
    else:raise ValueError('Unsupported calibrated operation')
    size=float(max(mesh.extents))
    # Existing native importer rotates glTF Y-up into CAD Z-up and normalizes.
    export=mesh.copy();export.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=export.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Reconstruction exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Native round-trip failed')
    return {'kind':kind,'glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'source_hashes':hashes,'estimated':True,'calibrated_longest_extent_mm':size,
            'calibrated_bounds_mm':mesh.bounds.tolist(),'quality':quality,'reconstruction':receipt,
            **({'view_selection':selection_report} if selection_report is not None else {})}
