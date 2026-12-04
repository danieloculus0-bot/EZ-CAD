"""Validate closed planar sketch topology before constructing B-rep wires."""
import math
from shapely.geometry import Polygon
from shapely.validation import explain_validity

# Match the minimum segment length used by the sketch constraint solver.
MIN_SEGMENT_MM = 1e-6


def validate_polygon(points, holes=()):
    """Reject degenerate, crossing or touching loops without changing point indices."""
    def ring(loop, label):
        if len(loop) < 3:
            raise ValueError(f"{label} requires at least three vertices")
        for i, a in enumerate(loop):
            if math.dist(a, loop[(i+1) % len(loop)]) < MIN_SEGMENT_MM:
                raise ValueError(f"{label} has a collapsed segment at vertex {i+1}")
        poly = Polygon(loop)
        if not poly.is_valid or poly.area <= 0:
            raise ValueError(f"{label} is invalid: {explain_validity(poly)}")
        return poly

    outer = ring(points, "Outer sketch loop")
    accepted = []
    for i, loop in enumerate(holes, 1):
        label = f"Inner sketch loop {i}"
        poly = ring(loop, label)
        if not outer.contains(poly) or not outer.boundary.disjoint(poly.boundary):
            raise ValueError(f"{label} must be strictly inside the outer loop")
        if any(not poly.disjoint(other) for other in accepted):
            raise ValueError(f"{label} overlaps or touches another inner loop")
        accepted.append(poly)
    return None
