"""Bounded, source-retaining faceted B-rep conversion, not analytic fitting."""
import math
import numpy as np

MAX_CONVERSION_FACES = 2000

def conversion_error(mesh):
    """Cheap eligibility check; OCCT sewing and deviation checks still run on Apply."""
    if len(mesh.faces)>MAX_CONVERSION_FACES or not mesh.is_volume:
        return "Conversion requires a closed positive-volume mesh of at most 2000 triangles"
    if not np.isfinite(mesh.vertices).all() or not np.isfinite(mesh.area_faces).all():
        return "Nonfinite mesh geometry"
    faces=np.asarray(mesh.faces)
    if len(np.unique(np.sort(faces,axis=1),axis=0))!=len(faces):
        return "Duplicate mesh face"
    edges=np.sort(faces[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    if np.any(np.unique(edges,axis=0,return_counts=True)[1]!=2):
        return "Conversion requires two incident faces per edge"
    if np.any(mesh.area_faces <= 1e-12):
        return "Degenerate mesh face"
    if len(mesh.split(only_watertight=False,repair=False)) != 1:
        return "Convert one connected shell at a time"
    return None

def faceted_solid(mesh):
    import cadquery as cq
    reason=conversion_error(mesh)
    if reason:
        raise ValueError(reason)
    faces=[cq.Face.makeFromWires(cq.Wire.makePolygon([cq.Vector(*v) for v in tri],close=True))
           for tri in mesh.triangles]
    shell=cq.Shell.makeShell(faces)
    if not shell.isValid() or not shell.Closed():
        raise ValueError("Mesh sewing did not produce a valid closed shell")
    solid=cq.Solid.makeSolid(shell)
    if not solid.isValid() or not math.isclose(solid.Volume(),mesh.volume,rel_tol=1e-6,abs_tol=1e-7):
        raise ValueError("Faceted solid failed volume validation")
    return solid

def build(feature):
    from .hybrid import load_body
    from .hybrid_edits import topology_key
    source=feature.get("mesh_source")
    if not isinstance(source,dict) or source.get("type")!="mesh_body" or source.get("id")!=feature.get("id"):
        raise ValueError("Invalid retained conversion source")
    if source.get("mesh_operation","separate")!="separate":
        raise ValueError("Convert a separate mesh, not a Boolean result")
    mesh,_=load_body(source)
    if feature.get("source_topology")!=topology_key(mesh):
        raise ValueError("Conversion source geometry changed")
    solid=faceted_solid(mesh)
    representation="faceted_brep"
    original_faces=len(solid.Faces())
    mode=feature.get("conversion_mode","faceted")
    if mode not in ("faceted","planar","cylinder"):
        raise ValueError("Unknown conversion mode")
    if mode=="cylinder":
        import cadquery as cq
        from .hybrid_cylinder import fit_cylinder
        fit=fit_cylinder(mesh,float(feature.get("fit_tolerance_mm",0.1)))
        candidate=cq.Solid.makeCylinder(fit["radius_mm"],fit["height_mm"],
                                       cq.Vector(*fit["base_point_mm"]),cq.Vector(*fit["axis"]))
        if not candidate.isValid() or len(candidate.Solids())!=1:
            raise ValueError("Invalid analytic cylinder")
        error=solid.cut(candidate).Volume()+candidate.cut(solid).Volume()
        if not math.isfinite(error) or error>candidate.Volume()*min(.1,2*float(feature.get("fit_tolerance_mm",0.1))/fit["radius_mm"])+1e-7:
            raise ValueError("Cylinder material deviation exceeds tolerance")
        solid=candidate
        representation="analytic_cylinder"
    elif mode=="planar":
        # OCCT unifies adjacent same-domain faces without fitting or moving them.
        # Reject any change in volume or non-planar result.
        merged=solid.clean()
        if not merged.isValid() or len(merged.Solids())!=1 or not math.isclose(
                merged.Volume(),solid.Volume(),rel_tol=1e-9,abs_tol=1e-7):
            raise ValueError("Planar consolidation failed solid validation")
        if any(f.geomType()!="PLANE" for f in merged.Faces()):
            raise ValueError("Planar consolidation produced unexpected surface type")
        # Symmetric difference catches material changes even at equal volume.
        error=solid.cut(merged).Volume()+merged.cut(solid).Volume()
        if not math.isfinite(error) or error>max(1e-7,solid.Volume()*1e-9):
            raise ValueError("Planar consolidation changed source material")
        solid=merged
        representation="planar_brep"
    else:
        error=0.0
    bb=solid.BoundingBox()
    bounds=np.array([[bb.xmin,bb.ymin,bb.zmin],[bb.xmax,bb.ymax,bb.zmax]])
    deviation=float(np.max(np.abs(bounds-mesh.bounds)))
    if deviation>(float(feature.get("fit_tolerance_mm",0.1)) if mode=="cylinder" else 1e-5):
        raise ValueError("Converted solid bounds differ from source")
    return solid, {"representation":representation,"source_triangles":len(mesh.faces),
                   "original_faces":original_faces,"native_faces":len(solid.Faces()),
                   "symmetric_difference_mm3":error,
                   "source_volume_mm3":float(mesh.volume),"solid_volume_mm3":solid.Volume(),
                   "max_bounds_deviation_mm":deviation,
                   **(fit if mode=="cylinder" else {}),
                   "source_surface":("analytic circular cylinder" if mode=="cylinder" else "coplanar same-domain faces unified; no curved fit" if mode=="planar" else "one planar face per source triangle; no analytic fit")}


def conversion_receipts(model):
    """Report retained conversion features, not the final Boolean geometry."""
    return [{"id": f["id"], **build(f)[1]} for f in model.get("features", [])
            if f.get("type") == "faceted_brep" and not f.get("suppressed")]
