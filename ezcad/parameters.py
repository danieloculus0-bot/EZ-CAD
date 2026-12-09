"""Persistent CAD dimension equations. Geometry remains in millimetres."""
from __future__ import annotations
import ast
import copy
import math
import operator
import re

# Start with scalar length fields that have unambiguous millimetre semantics.
FIELDS = {
    "sketch": {"x", "y", "w", "h", "r", "offset"},
    "datum_plane": {"offset"},
    "rib": {"thickness","distance","offset"}, "web": {"thickness","distance","offset"}, "emboss": {"distance"},
    "split_body": {"offset"}, "press_pull": {"distance"}, "offset_face": {"distance"},
    "extrude": {"distance","back_distance"},
    "fillet": {"size","end_radius"}, "chamfer": {"size","second_size"}, "shell": {"size"},
    "hole": {"x", "y", "diameter", "depth", "head_diameter", "head_depth", "offset", "pitch", "major_diameter"},
    "sheet_metal": {"thickness", "radius", "width", "base", "flange"},
    "sheet_face": {"thickness", "width", "length"},
    "sheet_flange": {"length", "radius"},
    "component": {"tx", "ty", "tz"},
    "move_copy": {"tx", "ty", "tz"},
    "linear_pattern": {"spacing"},
    "mirror": {"offset"},
}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}\Z")
FRACTION_LITERAL = re.compile(r"(?<![\w.])(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)\s*(mm|in)\b")
LITERAL = re.compile(r"(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(mm|in)\b")


def dimension_target(feature, field):
    """Return an explicitly whitelisted numeric length location (container, key)."""
    if not isinstance(feature,dict) or not isinstance(field,str):
        raise ValueError("Invalid parameter target")
    allowed=FIELDS.get(feature.get("type"),set())
    if "turned_recipe" in feature:
        from .mechanical_turned_parametric import fields
        allowed=allowed|fields(feature)
    if field in allowed and field in feature:
        return feature,field
    if feature.get("type")=="path" and feature.get("path_space")=="world":
        parts=field.split("/")
        if len(parts)!=3 or parts[0]!="spatial" or parts[2]!="length" or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}",parts[1]):
            raise ValueError("Invalid 3D sketch dimension target")
        rows=feature.get("path_sources",[])
        matches=[row for row in rows if isinstance(row,dict) and row.get("id")==parts[1]]
        coupled=feature.get("path_closed",False) or feature.get("path_solver")=="coupled"
        if len(matches)!=1 or ("position" not in matches[0] and not coupled):
            raise ValueError("3D sketch dimension endpoint missing or fixed")
        constraint=matches[0].get("segment_constraint")
        if not isinstance(constraint,dict) or "length" not in constraint:
            raise ValueError("3D sketch driving length missing")
        return constraint,"length"
    if feature.get("type")!="sketch" or feature.get("kind")!="regions":
        raise ValueError("Invalid parameter target")
    parts=field.split("/")
    if len(parts)!=3 or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",parts[1]):
        raise ValueError("Invalid parameter target")
    category,identity,key=parts
    if category=="constraint":
        rows=feature.get("region_constraints",[])
    elif category=="pattern":
        rows=feature.get("region_patterns",[])
    else:raise ValueError("Invalid parameter target")
    if not isinstance(rows,list):raise ValueError("Invalid named sketch dimension records")
    matches=[r for r in rows if isinstance(r,dict) and r.get("parameter_id")==identity]
    if len(matches)!=1:raise ValueError("Named sketch dimension is missing or ambiguous; repair parameter binding")
    row=matches[0]
    if category=="constraint" and row.get("type") in ("length","radius","distance","distance_x","distance_y","point_line_distance","parallel_distance","centerline_diameter","construction_length","construction_angle","angle","line_angle") and key=="value" and key in row:
        return row,key
    if category=="pattern":
        options=row.get("options",{})
        if not isinstance(options,dict):raise ValueError("Invalid pattern options")
        if options.get("type")=="rectangular" and key in ("dx","dy") and key in options:
            return options,key
        if options.get("type")=="circular" and key in ("cx","cy") and isinstance(options.get("center"),list) and len(options["center"])==2:
            return options["center"],0 if key=="cx" else 1
    raise ValueError("Unsupported named sketch dimension")

def _regenerate_turned(model):
    for feature in model.get("features", []):
        if "turned_recipe" in feature and not feature.get("suppressed"):
            from .mechanical_turned_parametric import regenerate
            regenerate(feature)
    return model


def resolve(model):
    """Return a resolved copy and a receipt. Do not mutate the source document.

    All equation operands use the selected document length unit; explicit
    inch/mm literals are converted to that unit before arithmetic.
    """
    rows = model.get("parameters", {})
    if not isinstance(rows, dict) or len(rows) > 300:
        raise ValueError("Invalid parameter table")
    units = model.get("units", "in")
    if units not in ("in", "mm"):
        raise ValueError("Length unit must be in or mm")
    if not rows:
        if any("turned_recipe" in f for f in model.get("features",[])):
            return _regenerate_turned(copy.deepcopy(model)), {}
        return model, {}
    scale = 25.4 if units == "in" else 1.0
    result = copy.deepcopy(model)
    result.pop("parameters", None)
    features = {f["id"]: f for f in result.get("features", [])}
    targets, expressions, storage_scales, angular_names = {}, {}, {}, set()
    used = set()
    for name, row in rows.items():
        if not isinstance(name, str) or not NAME.fullmatch(name) or name in ("inch", "millimetre"):
            raise ValueError("Invalid parameter name: " + str(name))
        if not isinstance(row, dict):
            raise ValueError("Invalid parameter: " + name)
        f = features.get(row.get("feature"))
        field = row.get("field")
        try:
            container,key=dimension_target(f,field)
        except ValueError as exc:
            raise ValueError("Invalid parameter target: "+name+"; "+str(exc)) from exc
        if f.get('type')=='sketch' and (f.get('profile_ref') or f.get('projection_profile')) and field in ('x','y','w','h','r'):
            raise ValueError("Projected profile dimensions must be driven on the source sketch: " + name)
        if type(container[key]) not in (float, int):
            raise ValueError("Parameter target must be numeric: " + name)
        target = (f["id"], field)
        if target in used:
            raise ValueError("Duplicate parameter target: " + name)
        used.add(target)
        targets[name] = (container, key)
        angular = field.startswith("constraint/") and isinstance(container,dict) and container.get("type") in ("angle","line_angle","construction_angle")
        if angular:
            angular_names.add(name)
        factor = row.get("display_factor",1)
        if type(factor) not in (int,float) or factor not in (1,2):
            raise ValueError("Invalid dimension display factor: "+name)
        if factor==2 and not (f.get("type")=="sketch" and ((field=="r" and f.get("kind")=="circle") or (field.startswith("constraint/") and isinstance(container,dict) and container.get("type")=="radius" and "circle" in f.get("region_entities",[])[container["a"]]))):
            raise ValueError("Diameter factor requires a circle radius: "+name)
        storage_scales[name] = (1.0 if angular else scale)/factor
        raw = row.get("expression", "")
        if not isinstance(raw, str) or len(raw) > 180:
            raise ValueError("Invalid expression: " + name)
        raw = raw.strip().removeprefix("=").strip()
        if raw:
            if angular and (LITERAL.search(raw) or FRACTION_LITERAL.search(raw)):
                raise ValueError("Angular expressions use degrees, not length units: "+name)
            # Bind the unit to the whole fraction, not just its denominator.
            def fraction_literal(match):
                whole, numerator, denominator, unit = match.groups()
                function = "inch" if unit == "in" else "millimetre"
                # Convert each integer separately so the AST stays restricted.
                return "(" + function + "(" + str(int(whole or 0)) + ")+" + function + "(" + str(int(numerator)) + ")/" + str(int(denominator)) + ")"
            raw = FRACTION_LITERAL.sub(fraction_literal, raw)
            raw = LITERAL.sub(lambda m: ("inch" if m[2] == "in" else "millimetre") + "(" + m[1] + ")", raw)
            try:
                expressions[name] = ast.parse(raw, mode="eval").body
            except (SyntaxError, ValueError) as exc:
                raise ValueError("Parameter "+name+": invalid equation syntax") from exc
    values, visiting = {}, set()

    def finite(value):
        if not math.isfinite(value) or abs(value * scale) > 1e6:
            raise ValueError("Nonfinite or out-of-range dimension")
        return value

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return finite(float(node.value))
        if isinstance(node, ast.Name):
            return compute(node.id)
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            return finite(evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1))
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return finite(OPS[type(node.op)](evaluate(node.left), evaluate(node.right)))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("inch", "millimetre") and len(node.args) == 1
                and not node.keywords and isinstance(node.args[0], ast.Constant)):
            return finite(evaluate(node.args[0]) * (25.4 if node.func.id == "inch" else 1.0) / scale)
        raise ValueError("Unsupported equation; use numbers, named dimensions, + - * / and parentheses")

    def compute(name):
        if name in values:
            return values[name]
        if name in visiting:
            raise ValueError("Circular dimension reference: " + name)
        if name not in targets:
            raise ValueError("Unknown dimension: " + name)
        visiting.add(name)
        try:
            f, field = targets[name]
            value = evaluate(expressions[name]) if name in expressions else finite(float(f[field]) / storage_scales[name])
            values[name] = value
            return value
        finally:
            visiting.remove(name)

    for name, (feature, field) in targets.items():
        try:
            feature[field] = compute(name) * storage_scales[name]
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"Parameter {name}: {exc}") from exc
    return _regenerate_turned(result), {name: {"value": value, "mm": value * storage_scales[name]} for name, value in values.items()}
