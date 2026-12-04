"""Associative parallel construction planes, with signed millimetre offsets."""
import math
import cadquery as cq

ORIGINS = ('XY', 'XZ', 'YZ')

def offset(value):
    value = float(value)
    if not math.isfinite(value) or abs(value) > 1e6:
        raise ValueError('Invalid construction plane offset')
    return value

def register_plane(feature, planes):
    base = feature.get('base_plane', 'XY')
    ref = feature.get('datum_ref')
    distance = offset(feature.get('offset', 0))
    if ref:
        if ref not in planes:
            raise ValueError('Construction plane must follow an active reference plane')
        base, parent = planes[ref]
        distance = offset(parent + distance)
    if base not in ORIGINS:
        raise ValueError('Invalid construction plane origin')
    planes[feature['id']] = (base, distance)

def linked_sketch(sketch, planes):
    ref = sketch.get('datum_ref')
    if not ref:
        return sketch
    if ref not in planes:
        raise ValueError('Sketch must follow an active construction plane')
    base, distance = planes[ref]
    return {**sketch, 'plane': base, 'offset': offset(distance + offset(sketch.get('offset', 0)))}

def plane_receipts(features):
    planes = {}
    receipts = []
    for feature in features:
        if feature.get('type') != 'datum_plane' or feature.get('suppressed'):
            continue
        register_plane(feature, planes)
        base, distance = planes[feature['id']]
        plane = cq.Plane.named(base)
        receipts.append({'id': feature['id'], 'plane': base, 'offset': distance,
                         'origin': list(plane.toWorldCoords((0, 0, distance)).toTuple()),
                         'x_dir': list(plane.xDir.toTuple()), 'y_dir': list(plane.yDir.toTuple())})
    return receipts
