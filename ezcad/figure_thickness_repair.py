"""Bounded local print thickening. No global smoothing, topology changes or identity substitution."""
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from .figure_print_integrity import thickness,intersections,inspect
from .body_contour_refine import geometry_ok


def _graph(mesh):
    e=np.asarray(mesh.edges_unique,np.int64);v=np.asarray(mesh.vertices,float)
    lengths=np.linalg.norm(v[e[:,0]]-v[e[:,1]],axis=1)
    if np.any(lengths<=0):raise ValueError('Degenerate repair edges')
    return csr_matrix((np.r_[lengths,lengths],(np.r_[e[:,0],e[:,1]],np.r_[e[:,1],e[:,0]])),shape=(len(v),len(v)))


def propose(mesh,samples,protected,original,minimum):
    v=np.asarray(mesh.vertices,float);n=np.asarray(mesh.vertex_normals,float);f=np.asarray(mesh.faces)
    graph=_graph(mesh);radius=min(2.5,max(1.2,3*minimum))
    # Prioritize the largest deficiencies, but spread selected ray pairs over
    # the surface. Never treat the opposite wall as an adjacent patch.
    chosen=[];centers=[]
    for a,b,value,p,q in sorted(samples,key=lambda x:(x[2],x[0],x[1])):
        if any(np.linalg.norm(p-c)<.45*radius for c in centers):continue
        chosen.append((a,b,value,p,q));centers.extend((p,q))
        if len(chosen)>=64:break
    offset=np.zeros(len(v))
    for a,b,value,p,q in chosen:
        amount=min(.16,.55*max(0.,minimum-value)+.025)
        for face,center in ((a,p),(b,q)):
            direction=mesh.face_normals[face]
            distance=dijkstra(graph,directed=False,indices=f[face],min_only=True,limit=radius)
            euclidean=np.linalg.norm(v-center,axis=1)
            t=np.clip(1-np.maximum(distance,euclidean)/radius,0,1)
            # Smooth compact support; avoid displacing opposing or sideways normals.
            w=t*t*(3-2*t)*np.clip((n@direction-.5)/.5,0,1)
            offset=np.maximum(offset,w*amount)
    # Preserve exact finished height and the stance. Also freeze the immediate
    # neighborhood of independently triangulated facial surface landmarks.
    o=np.asarray(original.vertices);z=o[:,2]
    t=np.clip(np.minimum(z-z.min(),z.max()-z)/.8,0,1)
    offset*=t*t*(3-2*t)
    for point in protected:
        t=np.clip((np.linalg.norm(o-point,axis=1)-.6)/1.0,0,1)
        offset*=t*t*(3-2*t)
    trial=mesh.copy();vertices=v+n*offset[:,None]
    delta=vertices-o;length=np.linalg.norm(delta,axis=1)
    vertices=o+delta*np.minimum(1.,.35/np.maximum(length,1e-12))[:,None]
    vertices[(z==z.min())|(z==z.max())]=o[(z==z.min())|(z==z.max())]
    vertices[:,2]=np.clip(vertices[:,2],z.min(),z.max())
    trial.vertices=vertices
    return trial,len(chosen)


def repair(mesh,protected_mm,validate,minimum_mm=.8):
    """Only return a repaired mesh after all original and fresh probes pass.

    validate(trial) must qualify photographic consistency in original coordinates.
    """
    if not mesh.is_volume or mesh.body_count!=1:raise ValueError('Require one closed figure body')
    protected=np.asarray(protected_mm,float).reshape(-1,3)
    if not np.isfinite(protected).all():raise ValueError('Invalid protected landmarks')
    original=mesh.copy();current=mesh.copy();samples=[]
    base=thickness(original,minimum_mm,repair_samples=samples)
    report={'accepted':False,'reason':'no_qualified_local_repair','before':base,'passes':[],
            'source_modified':False,'maximum_allowed_displacement_mm':.35}
    if base['status']!='thin_features_detected':return mesh,report
    # All initial thin probes remain mandatory throughout, regardless of
    # changes in the area-stratified sample selection on the trial.
    targets=sorted({s[0] for s in samples})
    deficit=sum(minimum_mm-s[2] for s in samples)
    for _ in range(3):
        trial,groups=propose(current,samples,protected,original,minimum_mm)
        displacement=np.linalg.norm(trial.vertices-original.vertices,axis=1)
        row={'local_groups':groups,'changed_vertices':int(np.sum(displacement>1e-9)),
            'max_displacement_mm':float(displacement.max()),'accepted':False}
        report['passes'].append(row)
        if not row['changed_vertices'] or not geometry_ok(original,trial) or not geometry_ok(current,trial):
            row['reason']='geometry_or_no_update';break
        if not np.array_equal(trial.faces,original.faces) or not 1.-1e-9<=trial.volume/original.volume<=1.01:
            row['reason']='topology_or_volume_budget';break
        if not np.isclose(trial.extents[2],original.extents[2],rtol=0,atol=1e-8):
            row['reason']='height_changed';break
        crossing=intersections(trial)
        if crossing['status']!='no_intersection_detected':
            row['reason']=crossing['status'];break
        fixed=[];probe=thickness(trial,minimum_mm,repair_samples=fixed,sample_faces=targets)
        new_deficit=sum(minimum_mm-s[2] for s in fixed)
        if probe['opposing_wall_samples']!=len(targets) or (new_deficit>=deficit-1e-8 and new_deficit>0):
            row['reason']='original_weak_features_not_improved';break
        ok,photo=validate(trial)
        row['photographic_gate']=photo
        if not ok:
            row['reason']='photographic_regression';break
        fresh=[];wall=thickness(trial,minimum_mm,repair_samples=fresh)
        row.update(accepted=True,reason='qualified_local_step',remaining_original_deficit_mm=float(new_deficit),thickness=wall)
        current=trial;deficit=new_deficit
        if wall['status']=='no_thin_features_detected' and not fixed:
            final=inspect(current,minimum_mm)
            if final['accepted']:
                report.update(accepted=True,reason='local_thickness_improved',after=final,
                    original_weak_samples_rechecked=len(targets),max_displacement_mm=float(displacement.max()),
                    changed_vertices=row['changed_vertices'],geometry_modified=True)
                return current,report
        # Re-evaluate old and new weak regions; no repair is returned unless
        # every original weak probe and the fresh sample both pass.
        samples=list({(s[0],s[1]):s for s in [*fresh,*fixed]}.values())
        if not samples:break
    return mesh,report
