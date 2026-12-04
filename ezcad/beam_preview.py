"""Limited local linear Euler-Bernoulli beam FEA for rectangular CAD solids.

One two-node beam element, fixed root and transverse tip load. Uses mm, N,
MPa. Not a general 3D solid analysis; external EZ-FEA remains separate.
"""
import math
import numpy as np

def positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(name + " must be positive and finite")
    return float(value)

def solve(properties, setup):
    if not isinstance(setup, dict) or set(setup) != {"axis", "load_axis", "force_n", "youngs_mpa", "yield_mpa"}:
        raise ValueError("Choose length axis, transverse load axis, force and material.")
    axes = {"X": 0, "Y": 1, "Z": 2}
    axis, load = setup["axis"], setup["load_axis"]
    if axis not in axes or load not in axes or axis == load:
        raise ValueError("Length and transverse load axes must differ.")
    dimensions = [positive(v, "CAD dimension") for v in properties["bounds"]]
    if len(dimensions) != 3 or properties.get("solids") != 1:
        raise ValueError("Expected one rectangular solid.")
    box_volume = math.prod(dimensions)
    volume = positive(properties["volume"], "CAD volume")
    expected_area = 2 * (dimensions[0]*dimensions[1] + dimensions[0]*dimensions[2] + dimensions[1]*dimensions[2])
    if not math.isclose(volume, box_volume, rel_tol=1e-7) or not math.isclose(properties["area"], expected_area, rel_tol=1e-7):
        raise ValueError("Quick beam FEA requires a full axis-aligned rectangular solid; use EZ-FEA for holes, fillets or other geometry.")
    length, height = dimensions[axes[axis]], dimensions[axes[load]]
    width = dimensions[3 - axes[axis] - axes[load]]
    if length / max(width, height) < 5:
        raise ValueError("Quick beam FEA requires span at least five times the largest cross-section dimension.")
    force = positive(setup["force_n"], "Tip force")
    modulus = positive(setup["youngs_mpa"], "Young's modulus")
    yield_strength = positive(setup["yield_mpa"], "Yield strength")
    inertia = width * height**3 / 12
    # Standard two-node Euler-Bernoulli stiffness matrix with fixed root
    # displacement and rotation eliminated. Free DOFs: tip v and rotation.
    stiffness = modulus * inertia / length**3 * np.array([[12., -6*length], [-6*length, 4*length**2]])
    displacement, rotation = np.linalg.solve(stiffness, np.array([force, 0.]))
    stress = force * length * height / (2 * inertia)
    ratio = yield_strength / stress
    if not all(math.isfinite(float(v)) for v in (displacement, rotation, stress, ratio)):
        raise ValueError("Nonfinite beam result.")
    flags = []
    if displacement / length > .05:
        flags.append("Deflection exceeds 5% of span; small-displacement assumption is weak.")
    if ratio < 1:
        flags.append("Nominal elastic root stress exceeds entered yield strength.")
    return {"scope": "One-element rectangular cantilever beam FEA; positive transverse tip force; fixed root; linear elastic.",
            "axis": axis, "load_axis": load, "length_mm": length, "width_mm": width, "height_mm": height,
            "force_n": force, "youngs_mpa": modulus, "yield_mpa": yield_strength,
            "inertia_mm4": inertia, "tip_displacement_mm": float(displacement), "tip_rotation_rad": float(rotation),
            "root_bending_stress_mpa": stress, "nominal_yield_ratio": ratio,
            "root_reaction_n": -force, "root_moment_n_mm": -force * length, "flags": flags}
