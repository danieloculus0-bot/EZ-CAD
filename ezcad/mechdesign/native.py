"""Emit ordinary EZ-CAD feature histories (EZpt) from engineering operations.

Every operation here appends *native* features (sketch, extrude, revolve,
loft, hole, shell, thread, mirror …) to a version-1 document, so the result
opens in the normal model tree and every dimension remains editable. No
mesh, no opaque blob, no generated Python. Geometry values are millimetres;
named parameters are stored in the document's display unit.
"""
import copy
import hashlib
import json
import math

from ..kernel import rebuild


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(doc):
    return hashlib.sha256(canonical(doc).encode()).hexdigest()


class PartBuilder:
    """Accumulate native features for one part document."""

    def __init__(self, name, units='in', material=None, description=''):
        if units not in ('in', 'mm'):
            raise ValueError('Units must be in or mm')
        self.name = name
        self.units = units
        self.features = []
        self.parameters = {}
        self.material = material
        self.description = description
        self.notes = []
        self._n = 0
        self.tags = {}

    # -- ids and parameters ------------------------------------------------
    def _id(self, stem):
        self._n += 1
        return f'{stem}{self._n}'

    def add(self, feature):
        self.features.append(feature)
        return feature['id']

    def param(self, name, feature_id, field, mm_value=None, expression=None):
        """Expose a native field as a named, editable document dimension."""
        scale = 25.4 if self.units == 'in' else 1.0
        feat = next(f for f in self.features if f['id'] == feature_id)
        value = feat[field] if mm_value is None else mm_value
        row = {'feature': feature_id, 'field': field}
        row['expression'] = expression if expression else f'{round(value / scale, 6)}'
        self.parameters[name] = row
        return name

    def tag(self, key, feature_id):
        self.tags[key] = feature_id
        return feature_id

    # -- sketches ------------------------------------------------------------
    def _plane_for_axis(self, axis, start):
        """Plane, offset, and extrusion sign so +distance runs along +axis."""
        x, y, z = start
        if axis == 'Z':
            return 'XY', z, (x, y), 1
        if axis == 'X':
            return 'YZ', x, (y, z), 1
        if axis == 'Y':
            # XZ normal is -Y: offset o sits at world y = -o; negative distance runs +Y.
            return 'XZ', -y, (x, z), -1
        raise ValueError('Axis must be X, Y or Z')

    def sketch(self, kind, plane='XY', offset=0.0, name=None, **fields):
        fid = self._id('sk')
        f = {'id': fid, 'type': 'sketch', 'kind': kind, 'plane': plane, 'offset': float(offset)}
        if name:
            f['name'] = name
        for k, v in fields.items():
            f[k] = v
        return self.add(f)

    def extrude(self, sketch_id, distance, operation='join', name=None, **extra):
        fid = self._id('ex')
        f = {'id': fid, 'type': 'extrude', 'sketch': sketch_id, 'distance': float(distance), 'operation': operation}
        if name:
            f['name'] = name
        f.update(extra)
        return self.add(f)

    # -- primitive engineering bodies ---------------------------------------
    def box(self, size, center_xy=(0, 0), z0=0.0, operation='join', name=None, taper=0.0):
        """Axis-aligned rectangular prism from ``z0`` upward (or down if size[2]<0)."""
        w, d, h = size
        sk = self.sketch('rectangle', 'XY', z0, x=float(center_xy[0]), y=float(center_xy[1]), w=float(w), h=float(d),
                         name=(name + ' profile') if name else None)
        extra = {'taper': float(taper)} if taper else {}
        ex = self.extrude(sk, h, operation, name=name, **extra)
        return sk, ex

    def cylinder(self, r, length, start=(0, 0, 0), axis='Z', operation='join', name=None):
        plane, offset, (u, v), sign = self._plane_for_axis(axis, start)
        sk = self.sketch('circle', plane, offset, x=float(u), y=float(v), r=float(r),
                         name=(name + ' profile') if name else None)
        ex = self.extrude(sk, sign * float(length), operation, name=name)
        return sk, ex

    def prism(self, points, axis='Z', start_offset=0.0, length=1.0, operation='join', name=None, holes=None):
        """Extrude a closed polygon drawn in the plane normal to ``axis``.

        Points are local (u, v): for Z → (x, y); X → (y, z); Y → (x, z).
        ``start_offset`` is the world coordinate along ``axis`` where it starts.
        """
        start = {'Z': (0, 0, start_offset), 'X': (start_offset, 0, 0), 'Y': (0, start_offset, 0)}[axis]
        plane, offset, _, sign = self._plane_for_axis(axis, start)
        fields = {'points': [[round(float(a), 6), round(float(b), 6)] for a, b in points]}
        if holes:
            fields['holes'] = [[[float(a), float(b)] for a, b in loop] for loop in holes]
        sk = self.sketch('polygon', plane, offset, name=(name + ' profile') if name else None, **fields)
        ex = self.extrude(sk, sign * float(length), operation, name=name)
        return sk, ex

    def ellipse_loft(self, sections, operation='join', name=None, ruled=False):
        """Loft through horizontal ellipses: [(z, width_x, depth_y, cx, cy), ...]."""
        ids = []
        for z, w, d, cx, cy in sections:
            if abs(w - d) < 1e-9:
                d = d * 1.0001  # kernel ellipse requires distinct axes only for slots; keep ellipse path
            ids.append(self.sketch('ellipse', 'XY', z, x=float(cx), y=float(cy), w=float(w), h=float(d)))
        fid = self._id('lf')
        f = {'id': fid, 'type': 'loft', 'sections': ids, 'ruled': bool(ruled), 'operation': operation}
        if name:
            f['name'] = name
        self.add(f)
        return ids, fid

    def rect_loft(self, sections, operation='join', name=None):
        """Ruled loft through horizontal rectangles: [(z, w, d, cx, cy), ...].

        Gives a drafted prism with sharp planar corners (an OCCT tapered
        extrude rounds convex corners down to a degenerate apex).
        """
        ids = [self.sketch('rectangle', 'XY', z, x=float(cx), y=float(cy), w=float(w), h=float(d))
               for z, w, d, cx, cy in sections]
        fid = self._id('lf')
        f = {'id': fid, 'type': 'loft', 'sections': ids, 'ruled': True, 'operation': operation}
        if name:
            f['name'] = name
        self.add(f)
        return ids, fid

    def revolve_profile(self, points, angle=360.0, name=None, operation='join'):
        """Revolve an (r, z) half-profile about the part's Z axis."""
        sk = self.sketch('polygon', 'XZ', 0.0, points=[[float(r), float(z)] for r, z in points],
                         name=(name + ' profile') if name else None)
        fid = self._id('rv')
        f = {'id': fid, 'type': 'revolve', 'sketch': sk, 'angle': float(angle), 'operation': operation}
        if name:
            f['name'] = name
        self.add(f)
        return sk, fid

    def hole(self, x, y, diameter, depth=None, top_z=0.0, name=None, through=False):
        fid = self._id('ho')
        f = {'id': fid, 'type': 'hole', 'plane': 'XY', 'x': float(x), 'y': float(y), 'diameter': float(diameter),
             'offset': float(top_z), 'depth': float(depth or 1.0)}
        if through:
            f.update(start='surface', extent='through_all')
        if name:
            f['name'] = name
        return self.add(f)

    def shell_top(self, wall, name=None):
        fid = self._id('sh')
        f = {'id': fid, 'type': 'shell', 'side': 'top', 'size': float(wall)}
        if name:
            f['name'] = name
        return self.add(f)

    def shell_bottom(self, wall, name=None):
        fid = self._id('sh')
        f = {'id': fid, 'type': 'shell', 'side': 'bottom', 'size': float(wall)}
        if name:
            f['name'] = name
        return self.add(f)

    def thread(self, start, axis, major, pitch, length, depth=None, operation='join', clearance=0.0, name=None):
        fid = self._id('th')
        f = {'id': fid, 'type': 'thread', 'x': float(start[0]), 'y': float(start[1]), 'z': float(start[2]),
             'axis': axis, 'major_diameter': float(major), 'pitch': float(pitch), 'length': float(length),
             'operation': operation}
        if depth:
            f['depth'] = float(depth)
        if operation == 'cut':
            f['clearance'] = float(clearance)
        if name:
            f['name'] = name
        return self.add(f)

    def mirror(self, source_id, axis='X', offset=0.0, name=None):
        fid = self._id('mi')
        f = {'id': fid, 'type': 'mirror', 'source': source_id, 'axis': axis, 'offset': float(offset)}
        if name:
            f['name'] = name
        return self.add(f)

    def circular_pattern(self, source_id, count, angle=360.0, axis='Z', name=None):
        fid = self._id('cp')
        f = {'id': fid, 'type': 'circular_pattern', 'source': source_id, 'count': int(count), 'angle': float(angle), 'axis': axis}
        if name:
            f['name'] = name
        return self.add(f)

    def linear_pattern(self, source_id, count, spacing, axis='X', name=None):
        fid = self._id('lp')
        f = {'id': fid, 'type': 'linear_pattern', 'source': source_id, 'count': int(count),
             'spacing': float(spacing), 'axis': axis}
        if name:
            f['name'] = name
        return self.add(f)

    def fillet(self, size, edges='vertical', name=None):
        fid = self._id('fi')
        f = {'id': fid, 'type': 'fillet', 'size': float(size), 'edges': edges}
        if name:
            f['name'] = name
        return self.add(f)

    # -- document ------------------------------------------------------------
    def document(self):
        doc = {'version': 1, 'units': self.units, 'name': self.name, 'features': copy.deepcopy(self.features)}
        if self.parameters:
            doc['parameters'] = copy.deepcopy(self.parameters)
        meta = {'generator': 'ezcad.mechdesign', 'description': self.description}
        if self.material:
            meta['material'] = self.material
        if self.notes:
            meta['notes'] = list(self.notes)
        doc['metadata'] = meta
        return doc

    def build(self):
        """Rebuild through the ordinary kernel; raises on any invalid feature."""
        doc = self.document()
        shape = rebuild(doc)
        if shape is None or not shape.isValid():
            raise ValueError(f'Part {self.name} did not rebuild to a valid solid')
        return doc, shape


def arc_points(cx, cy, r, a0, a1, n=24):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def arc_slot_polygon(cx, cy, radius, a0, a1, width, n=24):
    """Closed outline of an arcuate slot with round ends (local u, v)."""
    ro, ri = radius + width / 2, radius - width / 2
    if ri <= 0:
        raise ValueError('Arc slot width exceeds radius')
    outer = arc_points(cx, cy, ro, a0, a1, n)
    end1 = [(cx + radius * math.cos(math.radians(a1)) + width / 2 * math.cos(math.radians(a1 + t)),
             cy + radius * math.sin(math.radians(a1)) + width / 2 * math.sin(math.radians(a1 + t))) for t in range(30, 180, 30)]
    inner = list(reversed(arc_points(cx, cy, ri, a0, a1, n)))
    end0 = [(cx + radius * math.cos(math.radians(a0)) + width / 2 * math.cos(math.radians(a0 + 180 + t)),
             cy + radius * math.sin(math.radians(a0)) + width / 2 * math.sin(math.radians(a0 + 180 + t))) for t in range(30, 180, 30)]
    return outer + end1 + inner + end0


def ellipse_points(cx, cy, a, b, n=48):
    return [(cx + a * math.cos(2 * math.pi * i / n), cy + b * math.sin(2 * math.pi * i / n)) for i in range(n)]
