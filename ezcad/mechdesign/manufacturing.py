"""Materials, printer profiles and manufacturing rules (all lengths mm).

Values are conservative nominal design figures for hobby/prototype parts,
not certified material data. Every figure carries its source class so the
report can say "calculated from nominal data", never "validated".
"""
import math

# E (MPa), allowable strain for one-time snap assembly and for repeated flexing,
# density g/cm^3, yield strength MPa. FDM values are for printed parts along
# the layer plane (not across layers), from typical vendor datasheet ranges.
MATERIALS = {
    'PLA':  {'process': 'fdm', 'E_mpa': 3300, 'strain_snap': 0.020, 'strain_cyclic': 0.010, 'density': 1.24, 'yield_mpa': 50, 'max_service_c': 50},
    'PETG': {'process': 'fdm', 'E_mpa': 2000, 'strain_snap': 0.030, 'strain_cyclic': 0.015, 'density': 1.27, 'yield_mpa': 45, 'max_service_c': 70},
    'ABS':  {'process': 'fdm', 'E_mpa': 2100, 'strain_snap': 0.025, 'strain_cyclic': 0.012, 'density': 1.04, 'yield_mpa': 40, 'max_service_c': 85},
    'ASA':  {'process': 'fdm', 'E_mpa': 2000, 'strain_snap': 0.025, 'strain_cyclic': 0.012, 'density': 1.07, 'yield_mpa': 40, 'max_service_c': 90},
    'TPU':  {'process': 'fdm', 'E_mpa': 26, 'strain_snap': 0.50, 'strain_cyclic': 0.30, 'density': 1.21, 'yield_mpa': 8, 'max_service_c': 60},
    'NYLON': {'process': 'fdm', 'E_mpa': 1600, 'strain_snap': 0.040, 'strain_cyclic': 0.020, 'density': 1.14, 'yield_mpa': 45, 'max_service_c': 90},
    'AL6061': {'process': 'cnc', 'E_mpa': 68900, 'strain_snap': 0.004, 'strain_cyclic': 0.002, 'density': 2.70, 'yield_mpa': 276, 'max_service_c': 150},
    'STEEL1018': {'process': 'cnc', 'E_mpa': 205000, 'strain_snap': 0.0015, 'strain_cyclic': 0.0008, 'density': 7.87, 'yield_mpa': 370, 'max_service_c': 300},
    'SS304': {'process': 'sheet', 'E_mpa': 193000, 'strain_snap': 0.0012, 'strain_cyclic': 0.0006, 'density': 8.0, 'yield_mpa': 215, 'max_service_c': 400},
}

PRINTERS = {
    'bambu_p1s': {'name': 'Bambu Lab P1S', 'build_mm': [256, 256, 256], 'nozzle_mm': 0.4, 'layer_mm': 0.2},
    'bambu_x1c': {'name': 'Bambu Lab X1 Carbon', 'build_mm': [256, 256, 256], 'nozzle_mm': 0.4, 'layer_mm': 0.2},
    'bambu_a1_mini': {'name': 'Bambu Lab A1 mini', 'build_mm': [180, 180, 180], 'nozzle_mm': 0.4, 'layer_mm': 0.2},
    'prusa_mk4': {'name': 'Prusa MK4', 'build_mm': [250, 210, 220], 'nozzle_mm': 0.4, 'layer_mm': 0.2},
    'ender3': {'name': 'Creality Ender-3', 'build_mm': [220, 220, 250], 'nozzle_mm': 0.4, 'layer_mm': 0.2},
}

PRINTER_ALIASES = {'p1s': 'bambu_p1s', 'x1c': 'bambu_x1c', 'x1 carbon': 'bambu_x1c', 'a1 mini': 'bambu_a1_mini',
                   'mk4': 'prusa_mk4', 'prusa': 'prusa_mk4', 'ender': 'ender3', 'ender 3': 'ender3', 'ender-3': 'ender3'}


def material(name):
    key = str(name).upper().replace(' ', '').replace('-', '')
    key = {'ALUMINUM': 'AL6061', 'ALUMINIUM': 'AL6061', '6061': 'AL6061', 'STEEL': 'STEEL1018',
           'STAINLESS': 'SS304', 'NYLON': 'NYLON', 'PA': 'NYLON'}.get(key, key)
    if key not in MATERIALS:
        raise ValueError('Unknown material ' + str(name))
    return key, MATERIALS[key]


def printer(profile=None, custom=None):
    if custom:
        b = custom.get('build_mm')
        if not (isinstance(b, list) and len(b) == 3 and all(float(v) > 0 for v in b)):
            raise ValueError('Custom printer requires build_mm [x,y,z]')
        return {'name': custom.get('name', 'Custom printer'), 'build_mm': [float(v) for v in b],
                'nozzle_mm': float(custom.get('nozzle_mm', 0.4)), 'layer_mm': float(custom.get('layer_mm', 0.2)), 'custom': True}
    key = PRINTER_ALIASES.get(str(profile or 'bambu_p1s').lower(), str(profile or 'bambu_p1s').lower())
    if key not in PRINTERS:
        raise ValueError('Unknown printer profile ' + str(profile))
    return dict(PRINTERS[key], id=key)


def fdm_rules(prn, mat_key):
    """Derived FDM design rules for the selected printer and material."""
    n = prn['nozzle_mm']
    line = 1.125 * n
    flexible = mat_key == 'TPU'
    return {
        'line_width_mm': line,
        'min_wall_mm': round(2 * line, 3),           # two perimeters
        'structural_wall_mm': round(3 * line, 3),    # three perimeters
        'min_feature_mm': round(1.5 * n, 3),
        'clearance_sliding_mm': 0.30 if not flexible else 0.40,   # radial, per side
        'clearance_rotating_mm': 0.25,                            # radial pin-in-bore
        'clearance_slip_cover_mm': 0.25,                          # per side, removable covers
        'press_interference_mm': 0.05,                            # radial, PLA/PETG pins
        'print_in_place_gap_mm': 0.40,
        'max_overhang_deg': 45,
        'max_bridge_mm': 20,
        'layer_mm': prn['layer_mm'],
    }


def cnc_rules(mat_key):
    return {'min_internal_radius_mm': 1.6, 'min_wall_mm': 1.0 if mat_key != 'STEEL1018' else 0.8,
            'clearance_sliding_mm': 0.05, 'clearance_rotating_mm': 0.025, 'press_interference_mm': 0.01}


def sheet_rules(thickness):
    return {'min_bend_radius_mm': thickness, 'min_flange_mm': 4 * thickness, 'min_hole_to_edge_mm': 2 * thickness}


# --- flexure and snap calculations (classical small-deflection beam theory) ---

def cantilever_snap(length, thickness, width, undercut, E_mpa, allowable):
    """Constant-section rectangular cantilever snap (Bayer design guide form).

    Strain at root for deflection y:  eps = 1.5 * t * y / L^2
    Deflection force:                 P = w * t^2 * E * eps / (6 L)
    """
    eps = 1.5 * thickness * undercut / length ** 2
    force = width * thickness ** 2 * E_mpa * eps / (6 * length)
    return {'model': 'constant-section rectangular cantilever, small deflection',
            'length_mm': length, 'thickness_mm': thickness, 'width_mm': width, 'undercut_mm': undercut,
            'root_strain': eps, 'allowable_strain': allowable, 'deflection_force_n': force,
            'strain_ratio': eps / allowable, 'passed': eps <= allowable,
            'status': 'CALCULATED', 'note': 'Beam-theory estimate from nominal material data; not physically tested.'}


def min_snap_length(thickness, undercut, allowable):
    return math.sqrt(1.5 * thickness * undercut / allowable)


def leaf_spring(length, thickness, width, deflection, E_mpa, allowable):
    """End-loaded rectangular cantilever leaf spring."""
    I = width * thickness ** 3 / 12.0
    k = 3 * E_mpa * I / length ** 3              # N/mm
    force = k * deflection
    stress = force * length * (thickness / 2) / I  # MPa
    strain = stress / E_mpa
    return {'model': 'end-loaded rectangular cantilever, small deflection',
            'length_mm': length, 'thickness_mm': thickness, 'width_mm': width, 'deflection_mm': deflection,
            'stiffness_n_per_mm': k, 'return_force_n': force, 'root_stress_mpa': stress, 'root_strain': strain,
            'allowable_strain': allowable, 'strain_ratio': strain / allowable, 'passed': strain <= allowable,
            'large_deflection_warning': deflection > 0.3 * length,
            'status': 'CALCULATED', 'note': 'Linear beam theory; PLA creep and layer adhesion not modeled; requires physical test.'}


def living_hinge(thickness, length, bend_deg, allowable):
    """Strain in a thin uniform hinge bent through an angle: eps ≈ t*theta/(2L)."""
    eps = thickness * math.radians(bend_deg) / (2 * length)
    return {'thickness_mm': thickness, 'length_mm': length, 'bend_deg': bend_deg, 'strain': eps,
            'allowable_strain': allowable, 'passed': eps <= allowable, 'status': 'CALCULATED'}
