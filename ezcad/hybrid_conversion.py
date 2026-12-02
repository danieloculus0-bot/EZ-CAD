"""Bounded, source-retaining faceted B-rep conversion, not analytic fitting."""
import math
import numpy as np

MAX_CONVERSION_FACES = 2000

def faceted_solid(mesh):
    import cadquery as cq
    if not mesh.is_volume or len(mesh.faces)>MAX_CONVERSION_FACES:
        raise ValueError("Conversion requires a closed positive-volume mesh of at most 2000 triangles")
    if len(mesh.split(only_watertight=False)) != 1:
        raise ValueError("Convert one connected shell at a time")
    if np.any(mesh.area_faces <= 1e-12):
        raise ValueError("Degenerate mesh face")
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
    bb=solid.BoundingBox()
    bounds=np.array([[bb.xmin,bb.ymin,bb.zmin],[bb.xmax,bb.ymax,bb.zmax]])
    deviation=float(np.max(np.abs(bounds-mesh.bounds)))
    if deviation>1e-5:
        raise ValueError("Converted solid bounds differ from source")
    return solid, {"representation":"faceted_brep","source_triangles":len(mesh.faces),
                   "source_volume_mm3":float(mesh.volume),"solid_volume_mm3":solid.Volume(),
                   "max_bounds_deviation_mm":deviation,
                   "source_surface":"one planar face per source triangle; no analytic fit"}
