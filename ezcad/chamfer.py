"""Exact unequal-distance and distance-angle chamfers on a selected planar edge."""
import math
import cadquery as cq
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer

def asymmetric_chamfer(shape, edge, feature, resolve=None):
    faces = [face for face in shape.Faces() if any(e.isSame(edge) for e in face.Edges())]
    if len(faces) != 2 or any(face.geomType() != 'PLANE' for face in faces):
        raise ValueError('Asymmetric chamfer requires an edge between two planar faces')
    faces.sort(key=lambda face: tuple(round(v, 9) for v in face.Center().toTuple()))
    if feature.get('face_ref'):
        reference = resolve(faces, feature['face_ref'])
        if faces[1].isSame(reference):
            faces.reverse()
    orientation = feature.get('chamfer_orientation', 'normal')
    if orientation not in ('normal', 'flipped'):
        raise ValueError('Invalid chamfer orientation')
    face = faces[orientation == 'flipped']
    def positive(value):
        value = float(value)
        if not math.isfinite(value) or not 0 < value <= 1e6:
            raise ValueError('Chamfer dimension must be positive and finite')
        return value
    distance = positive(feature['size'])
    builder = BRepFilletAPI_MakeChamfer(shape.wrapped)
    mode = feature.get('chamfer_mode')
    if mode == 'two_distances':
        builder.Add(distance, positive(feature['size2']), edge.wrapped, face.wrapped)
    elif mode == 'distance_angle':
        angle = positive(feature['chamfer_angle'])
        if angle >= 90:
            raise ValueError('Chamfer angle must be less than 90 degrees')
        builder.AddDA(distance, math.radians(angle), edge.wrapped, face.wrapped)
    else:
        raise ValueError('Invalid chamfer mode')
    builder.Build()
    if not builder.IsDone():
        raise ValueError('Chamfer could not be constructed with these dimensions')
    result = cq.Shape.cast(builder.Shape()).clean()
    if not result.isValid() or not result.Solids() or result.Volume() <= 0 or result.Volume() >= shape.Volume():
        raise ValueError('Chamfer did not produce a valid cut solid')
    return result
