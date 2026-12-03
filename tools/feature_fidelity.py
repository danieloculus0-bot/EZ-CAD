"""Reference-assisted geometry inspection with exact triangle/ray intersections.

All inputs must already be in the same coordinate frame and units. No repair,
fit, scaling, or source mutation is performed by the measurement functions.
"""
import numpy as np


def ray_sections(mesh, axis, probes):
    """Return material intervals along parallel rays, or None for ambiguous rays."""
    if type(axis) is not int or axis not in (0, 1, 2):
        raise ValueError('Choose a coordinate axis 0–2')
    probes = np.asarray(probes, dtype=float)
    if probes.ndim != 2 or probes.shape[1] != 2 or not 1 <= len(probes) <= 512 or not np.isfinite(probes).all():
        raise ValueError('Expected 1–512 finite two-dimensional probe positions')
    if not mesh.is_volume or len(mesh.faces) > 250000 or not np.isfinite(mesh.vertices).all():
        raise ValueError('Section inspection requires a closed positive-volume mesh within the native face budget')
    transverse = [i for i in range(3) if i != axis]
    tri = np.asarray(mesh.triangles, dtype=float)
    xy = tri[:, :, transverse]
    scale = float(max(mesh.extents))
    eps = max(scale * 1e-9, 1e-12)
    low, high = xy.min(axis=1), xy.max(axis=1)
    origin = xy[:, 0]
    u, v = xy[:, 1] - origin, xy[:, 2] - origin
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    results = []
    for p in probes:
        ids = np.flatnonzero(np.all(p >= low-eps,axis=1) & np.all(p <= high+eps,axis=1))
        if not len(ids):
            results.append([]); continue
        # A ray lying on a projected zero-area face may run along a wall.
        # Conservatively mark such cases indeterminate instead of guessing.
        flat = ids[np.abs(det[ids]) <= eps**2]
        ambiguous = False
        for k in flat:
            for a,b in ((0,1),(1,2),(2,0)):
                edge=xy[k,b]-xy[k,a]; length2=float(edge@edge)
                t=0. if length2==0 else np.clip((p-xy[k,a])@edge/length2,0.,1.)
                if np.linalg.norm(p-(xy[k,a]+t*edge))<=eps:
                    ambiguous=True; break
            if ambiguous:break
        if ambiguous:
            results.append(None); continue
        ids=ids[np.abs(det[ids])>eps**2]
        q=p-origin[ids]
        a=(q[:,0]*v[ids,1]-q[:,1]*v[ids,0])/det[ids]
        b=(u[ids,0]*q[:,1]-u[ids,1]*q[:,0])/det[ids]
        hit=(a>=-1e-10)&(b>=-1e-10)&(a+b<=1+1e-10)
        ids,a,b=ids[hit],a[hit],b[hit]
        z=tri[ids,0,axis]+a*(tri[ids,1,axis]-tri[ids,0,axis])+b*(tri[ids,2,axis]-tri[ids,0,axis])
        crossings=[]
        for x in sorted(z):
            if not crossings or x-crossings[-1]>eps:crossings.append(float(x))
        if len(crossings)%2:
            results.append(None);continue
        results.append([[a,b] for a,b in zip(crossings[::2],crossings[1::2])])
    return results


def compare_sections(candidate,reference,axis,probes):
    expected=ray_sections(reference,axis,probes)
    actual=ray_sections(candidate,axis,probes)
    rows=[]
    for p,r,c in zip(probes,expected,actual):
        if r is None or c is None:
            rows.append({'probe':list(p),'status':'indeterminate'});continue
        ref=sum(b-a for a,b in r);got=sum(b-a for a,b in c)
        common=sum(max(0.,min(b,d)-max(a,c0)) for a,b in r for c0,d in c)
        missing=max(0.,ref-common);excess=max(0.,got-common)
        rows.append({'probe':list(p),'status':'measured','reference_intervals':r,'candidate_intervals':c,
                     'missing_material_mm':missing,'excess_material_mm':excess,
                     'reference_thickness_mm':ref,'candidate_thickness_mm':got,
                     'filled_void':bool(not r and c),'missing_feature':bool(r and not c),
                     'interval_count_error':len(c)-len(r)})
    valid=[r for r in rows if r['status']=='measured']
    return {'axis':axis,'valid_probes':len(valid),'indeterminate_probes':len(rows)-len(valid),
            'filled_voids':sum(r['filled_void'] for r in valid),'missing_features':sum(r['missing_feature'] for r in valid),
            'mean_material_disagreement_mm':float(np.mean([r['missing_material_mm']+r['excess_material_mm'] for r in valid])) if valid else None,
            'rows':rows,'physical_scale_verified':False}


def grid_report(candidate,reference,grid=13):
    if type(grid) is not int or not 3<=grid<=21:raise ValueError('Grid must be 3–21')
    reports=[]
    for axis in range(3):
        dims=[i for i in range(3) if i!=axis]
        # Odd grid includes the reference center; sample cell centers, not edges.
        points=[reference.bounds[0,d]+(np.arange(grid)+.5)*reference.extents[d]/grid for d in dims]
        probes=np.stack(np.meshgrid(*points,indexing='ij'),axis=-1).reshape(-1,2)
        reports.append(compare_sections(candidate,reference,axis,probes))
    return {'method':'parallel_triangle_ray_material_intervals','grid_per_axis':grid,'axes':reports,
            'limitations':'Requires reference-assisted alignment and closed meshes. Finite probes do not prove all features are correct.'}


def main():
    import argparse,base64,json
    from pathlib import Path
    from ezcad.hybrid import load_body,MAX_MESH_BYTES
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--receipt',type=Path,help='Optional matching inference receipt containing a proper-axis diagnostic')
    p.add_argument('--grid',type=int,default=13)
    a=p.parse_args()
    def read(path):
        fmt=path.suffix.lower()[1:]
        if fmt not in ('glb','stl') or not 0<path.stat().st_size<=MAX_MESH_BYTES:
            raise ValueError('Expected bounded STL or self-contained GLB')
        return load_body({'format':fmt,'source':base64.b64encode(path.read_bytes()).decode(),'size_mm':100})
    candidate,ch=read(a.candidate);reference,rh=read(a.reference)
    alignment='fixed CAD axes, independent longest extents normalized to 100 mm'
    if a.receipt:
        if a.receipt.stat().st_size>2_000_000:raise ValueError('Oversized receipt')
        record=json.loads(a.receipt.read_text())
        if record['fidelity']['reference_sha256']!=rh or record['fidelity']['candidate_sha256']!=ch:
            raise ValueError('Receipt does not match supplied mesh hashes')
        pose=record['orientation_diagnostic']
        rotation=np.asarray(pose['rotation_matrix'],dtype=float)
        translation=np.asarray(pose['translation_mm'],dtype=float)
        if rotation.shape!=(3,3) or translation.shape!=(3,) or not np.isfinite(translation).all() or not np.isfinite(rotation).all() or not np.allclose(rotation@rotation.T,np.eye(3)) or not np.isclose(np.linalg.det(rotation),1):
            raise ValueError('Receipt does not contain a proper rigid transform')
        transform=np.eye(4);transform[:3,:3]=rotation;transform[:3,3]=translation
        candidate=candidate.copy();candidate.apply_transform(transform)
        alignment='reference-assisted rigid diagnostic; not physical pose verification'
    report=grid_report(candidate,reference,a.grid)
    report.update(candidate_sha256=ch,reference_sha256=rh,alignment=alignment,normalization_mm=100)
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__=='__main__':main()
