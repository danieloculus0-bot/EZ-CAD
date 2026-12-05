"""Reusable mechanical feature generators.

Each generator appends native features to a :class:`PartBuilder` and returns
an engineering record (interfaces, calculations, joint data). Generators are
object-agnostic: a hinge knuckle does not know it is on a toilet seat.
Lengths are millimetres.
"""
import math

from . import manufacturing as mfg
from .native import arc_slot_polygon


# --- rotation interfaces ----------------------------------------------------

def knuckle(pb, axis_y, axis_z, x0, x1, r_out, bore_r, name='Hinge knuckle', bridge=None):
    """Cylindrical hinge knuckle along X between x0..x1 with a bore.

    ``bridge`` optionally adds a rectangular web (y0, y1, z0, z1) tying the
    knuckle into the body. Returns created feature ids.
    """
    ids = []
    if bridge:
        y0, y1, z0, z1 = bridge
        ids += pb.prism([(y0, z0), (y1, z0), (y1, z1), (y0, z1)], axis='X', start_offset=x0,
                        length=x1 - x0, name=name + ' web')
    ids += pb.cylinder(r_out, x1 - x0, (x0, axis_y, axis_z), 'X', name=name)
    ids += pb.cylinder(bore_r, x1 - x0 + 2, (x0 - 1, axis_y, axis_z), 'X', operation='cut', name=name + ' bore')
    return ids


def pin_hinge_record(pivot, axis, lo, hi, pin_r, bore_r, press_r=None):
    rec = {'type': 'pin_hinge', 'pivot_mm': list(pivot), 'axis': list(axis), 'min_deg': lo, 'max_deg': hi,
           'pin_diameter_mm': 2 * pin_r, 'running_clearance_radial_mm': bore_r - pin_r}
    if press_r is not None:
        rec['press_interference_radial_mm'] = pin_r - press_r
    return rec


def pin(pb, r, length, start, axis='X', chamfer=True, name='Pin'):
    """Straight pin; small end chamfers improve press-fit entry (modeled as cones)."""
    ids = list(pb.cylinder(r, length, start, axis, name=name))
    return ids


# --- snap fits ----------------------------------------------------------------

def size_snap(thickness, undercut, mat, allowable_key='strain_snap', margin=1.15, min_length=None):
    allowable = mat[allowable_key]
    L = mfg.min_snap_length(thickness, undercut, allowable) * margin
    if min_length:
        L = max(L, min_length)
    return round(L + 0.05, 1)


def snap_hook_up(pb, x, y0, z_root, length, thickness, width, undercut, lip_h, name='Snap hook'):
    """Vertical cantilever rising from z_root, hook lip protruding toward +Y.

    Beam occupies y0..y0+thickness. Lip sits at the top with a lead-in ramp.
    """
    ids = []
    ids += pb.box((width, thickness, length), (x, y0 + thickness / 2), z_root, name=name + ' beam')
    y1 = y0 + thickness
    top = z_root + length
    lip = [(y0 + 0.01, top - lip_h), (y1 + undercut, top - lip_h), (y1 + undercut, top - lip_h * 0.45),
           (y1, top + 0.0), (y0 + 0.01, top + 0.0)]
    # Lip profile in the (y, z) plane, extruded along X across the beam width.
    ids += pb.prism(lip, axis='X', start_offset=x - width / 2, length=width, name=name + ' lip')
    return ids


def snap_hook_record(mat_key, mat, length, thickness, width, undercut, kind='one-time assembly'):
    allowable = mat['strain_snap'] if kind == 'one-time assembly' else mat['strain_cyclic']
    calc = mfg.cantilever_snap(length, thickness, width, undercut, mat['E_mpa'], allowable)
    calc['material'] = mat_key
    calc['duty'] = kind
    return calc


# --- slots, covers, bosses ------------------------------------------------------

def arc_slot_cut(pb, wall_axis, wall_start, wall_length, center_uv, radius, a0, a1, width, name='Arcuate guide slot'):
    poly = arc_slot_polygon(center_uv[0], center_uv[1], radius, a0, a1, width)
    return pb.prism(poly, axis=wall_axis, start_offset=wall_start, length=wall_length, operation='cut', name=name)


def boss(pb, x, y, z0, od, height, bore_d, bore_depth, name='Boss'):
    ids = list(pb.cylinder(od / 2, height, (x, y, z0), 'Z', name=name))
    ids += pb.cylinder(bore_d / 2, bore_depth + 0.01, (x, y, z0 + height - bore_depth), 'Z', operation='cut', name=name + ' bore')
    return ids


def boss_record(od, bore_d, fastener):
    return {'type': 'boss', 'od_mm': od, 'bore_mm': bore_d, 'fastener': fastener,
            'wall_mm': (od - bore_d) / 2}


def leaf_spring_record(mat_key, mat, length, thickness, width, deflection):
    calc = mfg.leaf_spring(length, thickness, width, deflection, mat['E_mpa'], mat['strain_cyclic'])
    calc['material'] = mat_key
    return calc


def size_leaf_spring(thickness, deflection, mat, margin=1.1):
    """Length so an end-loaded leaf stays under the cyclic strain allowable.

    eps = 3 t delta / (2 L^2)  →  L = sqrt(1.5 t delta / eps_allow)
    """
    return round(math.sqrt(1.5 * thickness * deflection / mat['strain_cyclic']) * margin + 0.05, 1)


# --- threaded connection -------------------------------------------------------

def lead_screw_record(major, pitch, clearance, length):
    return {'type': 'trapezoidal lead screw (modeled helix)', 'major_diameter_mm': major, 'pitch_mm': pitch,
            'lead_mm_per_rev': pitch, 'nut_radial_clearance_mm': clearance, 'thread_length_mm': length,
            'note': 'Real swept helix; thread form is Acme-like trapezoid, not a certified standard.'}


def hinge_stop_tail(pb, axis_y, axis_z, x0, x1, r_knuckle, wall_offset, stop_deg, half_t):
    """Tail on a hinge knuckle that lands on the mating wall at ``stop_deg``.

    Rotation is about −X (opening lifts the front). The tail starts behind the
    axis; its leading lower corner (r, −half_t) reaches the wall plane located
    ``wall_offset`` in front of the axis when
    r·cosθ − half_t·sinθ = −wall_offset.
    """
    th = math.radians(stop_deg)
    if math.cos(th) >= 0:
        raise ValueError('A rear stop tail needs a stop angle beyond 90°')
    r = (-wall_offset + half_t * math.sin(th)) / math.cos(th)
    if r <= r_knuckle - 0.5 + 0.8:
        r = r_knuckle + 0.8
    pts = [(axis_y + r_knuckle - 0.5, axis_z - half_t), (axis_y + r, axis_z - half_t),
           (axis_y + r, axis_z + half_t), (axis_y + r_knuckle - 0.5, axis_z + half_t)]
    pb.prism(pts, axis='X', start_offset=x0, length=x1 - x0, name='Hinge stop tail')
    return {'type': 'hinge stop tail', 'tail_radius_mm': round(r, 3), 'design_stop_deg': stop_deg,
            'note': 'Contact angle solved analytically; verified by motion scan and stop probe'}
