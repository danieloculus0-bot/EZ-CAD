"""Synthetic ground-truth scenes and surface metrics for calibrated reconstruction.

Everything here is analytic and generated in code: unions of oriented boxes and
spheres, exact per-pixel-centre ray-cast silhouettes from known pinhole cameras,
and point-sampled surface error metrics. It measures the silhouette pipeline
against known geometry; it says nothing about real captures, real calibration
error or segmentation quality.
"""
import numpy as np


class Box:
    def __init__(self, center, half_extents, rotation=None):
        self.c=np.asarray(center,dtype=float);self.h=np.asarray(half_extents,dtype=float)
        self.R=np.eye(3) if rotation is None else np.asarray(rotation,dtype=float)  # local -> world

    def inside(self, p):
        q=(np.asarray(p,dtype=float)-self.c)@self.R
        return np.all(np.abs(q)<self.h,axis=-1)

    def hit(self, origins, directions):
        o=(origins-self.c)@self.R;d=directions@self.R
        with np.errstate(divide='ignore',invalid='ignore'):
            inv=1/d
            t0=(-self.h-o)*inv;t1=(self.h-o)*inv
        lo=np.nanmax(np.minimum(t0,t1),axis=-1);hi=np.nanmin(np.maximum(t0,t1),axis=-1)
        return (hi>=lo)&(hi>0)

    def area(self):
        x,y,z=2*self.h;return 2*(x*y+y*z+x*z)

    def sample(self, n, rng):
        x,y,z=2*self.h;areas=np.array([y*z,y*z,x*z,x*z,x*y,x*y]);face=rng.choice(6,n,p=areas/areas.sum())
        q=rng.uniform(-1,1,(n,3))*self.h
        axis=face//2;sign=np.where(face%2==0,-1.,1.)
        q[np.arange(n),axis]=sign*self.h[axis]
        return q@self.R.T+self.c


class Sphere:
    def __init__(self, center, radius):
        self.c=np.asarray(center,dtype=float);self.r=float(radius)

    def inside(self, p):
        return np.linalg.norm(np.asarray(p,dtype=float)-self.c,axis=-1)<self.r

    def hit(self, origins, directions):
        o=origins-self.c;b=np.einsum('ij,ij->i',o,directions)
        c=np.einsum('ij,ij->i',o,o)-self.r**2;disc=b*b-c
        return (disc>=0)&(-b+np.sqrt(np.maximum(disc,0))>0)

    def area(self):
        return 4*np.pi*self.r**2

    def sample(self, n, rng):
        v=rng.normal(size=(n,3));return self.c+self.r*v/np.linalg.norm(v,axis=1)[:,None]


class Scene:
    """Union of primitives with exact silhouettes and surface samples."""

    def __init__(self, primitives):
        self.primitives=list(primitives)

    def inside(self, p):
        return np.any([s.inside(p) for s in self.primitives],axis=0)

    def silhouette(self, camera, shape):
        """Binary mask: pixel centre (col,row) ray hits the union. Camera is a 3x4 pinhole matrix."""
        P=np.asarray(camera,dtype=float);M=P[:,:3];Minv=np.linalg.inv(M)
        center=-Minv@P[:,3];rows,cols=np.indices(shape)
        pix=np.stack([cols.ravel(),rows.ravel(),np.ones(cols.size)],axis=1).astype(float)
        d=pix@Minv.T;d/=np.linalg.norm(d,axis=1)[:,None]
        o=np.broadcast_to(center,d.shape)
        hit=np.zeros(len(d),bool)
        for s in self.primitives:hit|=s.hit(o,d)
        return hit.reshape(shape)

    def surface_points(self, n=40000, seed=0):
        """Area-weighted samples on the union boundary (points inside other primitives dropped)."""
        rng=np.random.default_rng(seed);areas=np.array([s.area() for s in self.primitives])
        counts=np.maximum(1,np.round(n*areas/areas.sum()).astype(int));out=[]
        for k,(s,m) in enumerate(zip(self.primitives,counts)):
            p=s.sample(int(m),rng);keep=np.ones(len(p),bool)
            for j,o in enumerate(self.primitives):
                if j!=k:keep&=~o.inside(p)
            out.append(p[keep])
        return np.concatenate(out)

    def volume(self, bounds, n=2_000_000, seed=0):
        bounds=np.asarray(bounds,dtype=float);rng=np.random.default_rng(seed)
        p=rng.uniform(bounds[0],bounds[1],(n,3))
        return float(np.mean(self.inside(p))*np.prod(bounds[1]-bounds[0]))


def look_at(eye, target=(0,0,0), focal_px=250., size=(256,256)):
    """3x4 pinhole projection (world mm -> pixel centres), square pixels, centred principal point."""
    eye=np.asarray(eye,dtype=float);forward=np.asarray(target,dtype=float)-eye;forward/=np.linalg.norm(forward)
    up=np.array([0.,0.,1.]) if abs(forward[2])<.95 else np.array([0.,1.,0.])
    right=np.cross(forward,up);right/=np.linalg.norm(right);down=np.cross(forward,right)
    R=np.stack([right,down,forward]);w,h=size
    K=np.array([[focal_px,0,(w-1)/2],[0,focal_px,(h-1)/2],[0,0,1.]])
    return K@np.column_stack((R,-R@eye))


def camera_rings(distance=80., elevations_deg=(-20,20,50), azimuths=8, focal_px=250., size=(256,256)):
    """Cameras ordered ring by ring, as a turntable or walk-around capture would produce them."""
    out=[]
    for el in np.deg2rad(elevations_deg):
        for az in np.linspace(0,2*np.pi,azimuths,endpoint=False):
            eye=distance*np.array([np.cos(el)*np.cos(az),np.cos(el)*np.sin(az),np.sin(el)])
            out.append(look_at(eye,focal_px=focal_px,size=size))
    return out


def perturb_camera(camera, rotation_deg=0., axis=(0,1,0), shift_px=(0.,0.)):
    """Simulate a pose error: rotate the camera about its own centre and/or shift the image."""
    from scipy.spatial.transform import Rotation
    P=np.asarray(camera,dtype=float);M=P[:,:3];center=-np.linalg.solve(M,P[:,3])
    Q=Rotation.from_rotvec(np.deg2rad(rotation_deg)*np.asarray(axis,float)/np.linalg.norm(axis)).as_matrix()
    M2=M@Q;P2=np.column_stack((M2,-M2@center))
    T=np.array([[1,0,shift_px[0]],[0,1,shift_px[1]],[0,0,1.]])
    return T@P2


def surface_metrics(mesh, truth_points, tau=.5, n=40000, seed=0):
    """Point-sampled accuracy/completeness (mm) and F-score at tau against ground-truth samples."""
    from scipy.spatial import cKDTree
    import trimesh
    pts,_=trimesh.sample.sample_surface(mesh,n,seed=seed)
    acc=cKDTree(truth_points).query(pts)[0];comp=cKDTree(pts).query(truth_points)[0]
    precision=float(np.mean(acc<tau));recall=float(np.mean(comp<tau))
    return {'accuracy_mm':float(acc.mean()),'completeness_mm':float(comp.mean()),
            'chamfer_mm':float((acc.mean()+comp.mean())/2),'accuracy_p95_mm':float(np.percentile(acc,95)),
            'precision':precision,'recall':recall,'tau_mm':tau,
            'fscore':0. if precision+recall==0 else 2*precision*recall/(precision+recall)}


def carved_object_fraction(masks, cameras, scene, bounds, n=200000, seed=1):
    """Fraction of the true object's volume outside the visual hull of these views.

    Evaluated on the same silhouette field the hull is meshed from (no meshing
    error). Coherent calibrated silhouettes give ~0 up to mask quantisation;
    pose or mask errors carve away real material.
    """
    from .visual_hull import prepare_views, sample_view
    bounds=np.asarray(bounds,dtype=float);rng=np.random.default_rng(seed)
    p=rng.uniform(bounds[0],bounds[1],(n,3));p=p[scene.inside(p)]
    prepared,_,_=prepare_views(masks,cameras,bounds)
    field=np.min([sample_view(v,p,bounds) for v in prepared],axis=0)
    return float(np.mean(field<0))


def asymmetric_part():
    """Non-convex, asymmetric test object (mm): plate, offset boss, tilted rib, ball."""
    from scipy.spatial.transform import Rotation
    tilt=Rotation.from_euler('z',30,degrees=True).as_matrix()
    return Scene([Box([0,0,-3],[12,7,2]),Box([-6,2,3],[3,3,5]),Box([5,-1,1],[6,1.5,3],tilt),Sphere([7,4,3],3.5)])


def direction_spread_selection(cameras, bounds, count):
    """Baseline: farthest-point sampling of viewing lines (d and -d equivalent), camera geometry only."""
    centre=np.asarray(bounds,dtype=float).mean(axis=0);dirs=[]
    for P in cameras:
        P=np.asarray(P,dtype=float);d=centre+np.linalg.solve(P[:,:3],P[:,3]);dirs.append(d/np.linalg.norm(d))
    dirs=np.asarray(dirs);chosen=[0]
    while len(chosen)<count:
        gap=np.arccos(np.clip(np.abs(dirs@dirs[chosen].T),0,1)).min(axis=1);gap[chosen]=-1
        chosen.append(int(np.argmax(gap)))
    return sorted(chosen)


def main(resolution=128):
    """Print the synthetic selection benchmark used to evaluate ezcad.view_selection."""
    from .view_selection import select_views
    from .visual_hull import reconstruct
    scenes=[('asymmetric_part',asymmetric_part(),[[-16,-12,-9],[16,12,12]]),
            ('sphere_and_bar',Scene([Sphere([0,0,0],8),Box([0,0,0],[13,4,3])]),[[-16,-11,-11],[16,11,11]])]
    def row(label,scene,bounds,masks,cameras,idx,truth,volume):
        try:mesh,_=reconstruct([masks[i] for i in idx],[cameras[i] for i in idx],bounds,resolution)
        except ValueError as e:
            print(f'  {label:34s} failed: {e}');return
        m=surface_metrics(mesh,truth);carved=carved_object_fraction([masks[i] for i in idx],[cameras[i] for i in idx],scene,bounds)
        print(f'  {label:34s} excess_vol={(mesh.volume-volume)/volume:6.3f} carved_obj={carved:6.4f} '
              f'chamfer={m["chamfer_mm"]:.3f}mm F@0.5={m["fscore"]:.3f}  views={idx}')
    for name,scene,bounds in scenes:
        cameras=camera_rings();masks=[scene.silhouette(P,(256,256)) for P in cameras]
        truth=scene.surface_points();volume=scene.volume(bounds)
        print(f'{name}: 24 candidate cameras (3 rings x 8), 256x256 exact silhouettes, hull grid {resolution}')
        for k in (4,6,8,12):
            row(f'k={k} capture order',scene,bounds,masks,cameras,list(range(k)),truth,volume)
            row(f'k={k} index stride',scene,bounds,masks,cameras,sorted(set(np.linspace(0,23,k).round().astype(int).tolist())),truth,volume)
            row(f'k={k} direction spread',scene,bounds,masks,cameras,direction_spread_selection(cameras,bounds,k),truth,volume)
            row(f'k={k} greedy carving',scene,bounds,masks,cameras,select_views(masks,cameras,bounds,k)[0],truth,volume)
    name,scene,bounds=scenes[0];masks=None
    cameras=camera_rings();masks=[scene.silhouette(P,(256,256)) for P in cameras];truth=scene.surface_points();volume=scene.volume(bounds)
    bad=list(cameras);bad[4]=perturb_camera(bad[4],2,(1,1,0));bad[13]=perturb_camera(bad[13],1,(0,1,1))
    print(f'{name}: views 4 and 13 mis-posed by 2 and 1 degrees, k=8')
    row('greedy carving, no rejection',scene,bounds,masks,bad,select_views(masks,bad,bounds,8,reject_inconsistent=False)[0],truth,volume)
    chosen,report=select_views(masks,bad,bounds,8)
    row('coherence rejection + greedy',scene,bounds,masks,bad,chosen,truth,volume)
    print('  rejected views:',[r['view'] for r in report['rejected_incoherent']])


if __name__=='__main__':
    main()
