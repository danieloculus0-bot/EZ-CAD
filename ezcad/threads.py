"""Native modeled helical threads (exact B-rep sweep, millimetres).

Feature ``{"type": "thread", ...}`` fields:

``x, y, z``          start of the thread axis
``axis``             ``X``, ``Y`` or ``Z`` (thread advances along +axis)
``major_diameter``   external thread crest diameter
``pitch``            axial advance per turn (single start)
``length``           threaded length
``depth``            radial thread depth (default 0.42 * pitch, trapezoidal)
``operation``        ``join`` builds a threaded rod (core + helical ridge);
                     ``cut`` removes an enlarged threaded rod to form an
                     internal (nut) thread
``clearance``        radial clearance added to every surface for ``cut``
``left_hand``        optional boolean

The flank profile is a symmetric trapezoid (≈30° included, Acme-like), which
is the practical profile for printed and lightly loaded lead screws. It is a
real modeled helix, not a cosmetic thread. It is not a certified ISO/UNC
thread form; tolerance class and strength are not rated.
"""
import math
import cadquery as cq

AXES = {'X': (1, 0, 0), 'Y': (0, 1, 0), 'Z': (0, 0, 1)}


def _num(f, key, default=None, positive=True):
    v = f.get(key, default)
    if v is None:
        raise ValueError('Thread requires ' + key)
    v = float(v)
    if not math.isfinite(v) or abs(v) > 1e5 or (positive and v <= 0):
        raise ValueError('Invalid thread ' + key)
    return v


BLOCK_TURNS = 4
_EDGES = {}


def _helix_edge(pitch, radius, left):
    """One BLOCK_TURNS-turn helix edge, built once and reused by translation."""
    key = (round(pitch, 9), round(radius, 9), bool(left))
    if key not in _EDGES:
        _EDGES[key] = cq.Wire.makeHelix(pitch, pitch * BLOCK_TURNS, radius, lefthand=bool(left)).Edges()[0]
    return _EDGES[key]


def thread_rod(major, pitch, length, depth, clearance=0.0, left=False, z0=0.0):
    """Threaded rod on +Z from ``z0`` to ``z0 + length`` (absolute axial coordinates).

    OCCT's helix approximation drifts in phase with the requested height, so
    a long screw and a short nut cutter built from separate helices do not
    mesh. The ridge is therefore built from one swept turn copied at exact
    multiples of the pitch from axial coordinate 0: every rod and nut on the
    same axis shares one phase and the ridge is screw-symmetric (rotation by
    θ equals axial translation by pitch·θ/360). Verified by mesh tests.
    """
    if depth >= major / 2 * 0.6:
        raise ValueError('Thread depth too large for diameter')
    if pitch > length:
        raise ValueError('Thread length must exceed one pitch')
    root = major / 2 - depth + clearance
    crest = major / 2 + clearance
    overlap = min(0.25 * depth, 0.2)
    base = root - overlap
    # Trapezoid in the local radial (X) / axial (Z) plane, 30° included angle.
    # Crest width is balanced against the mating nut tooth tip (with a typical
    # 0.3 mm total running clearance) so neither is a knife edge.
    flank = depth * math.tan(math.radians(15))
    half_crest = max((pitch - 2 * flank) / 4 - 0.075, 0.08 * pitch)
    half_root = half_crest + flank
    half_crest += clearance * 0.5
    half_root += clearance * 0.5
    if half_root >= 0.5 * pitch:
        half_root = 0.49 * pitch
    pts = ((round(base, 9), round(-half_root, 9)), (round(crest, 9), round(-half_crest, 9)),
           (round(crest, 9), round(half_crest, 9)), (round(base, 9), round(half_root, 9)))
    # One swept turn copied on the absolute grid k·pitch: every rod and nut
    # cutter on this axis shares one phase and the ridge is screw-symmetric,
    # whatever its length or position. Turns abut exactly (the end face of
    # one is the start face of the next) and are glued, which leaves no
    # overlapping volume and no self-interfering faces.
    key = (pts, round(pitch, 9), bool(left))
    if key not in _EDGES:
        profile = cq.Workplane('XZ').polyline(list(pts)).close().wire().val()
        helix = cq.Wire.makeHelix(pitch, pitch, base, lefthand=bool(left))
        _EDGES[key] = cq.Solid.sweep(profile, [], helix, isFrenet=True)
    turn = _EDGES[key]
    k0 = math.floor(z0 / pitch) - 1
    k1 = math.ceil((z0 + length) / pitch) + 1
    turns = [turn.translate((0, 0, k * pitch)) for k in range(k0, k1)]
    ridge = turns[0].fuse(*turns[1:], glue=True) if len(turns) > 1 else turns[0]
    core = cq.Solid.makeCylinder(root, length, cq.Vector(0, 0, z0))
    rod = core.fuse(ridge)
    box = cq.Solid.makeBox(4 * crest, 4 * crest, length, cq.Vector(-2 * crest, -2 * crest, z0))
    rod = rod.intersect(box)
    solids = rod.Solids()
    if len(solids) != 1 or not rod.isValid():
        raise ValueError('Thread sweep did not produce one valid solid')
    # OCCT can report a broken sweep as valid; bound the volume physically.
    v = solids[0].Volume()
    lo, hi = math.pi * root ** 2 * length, math.pi * crest ** 2 * length
    if not lo < v < hi:
        raise ValueError(f'Thread solid failed its volume sanity check ({v:.1f} not within core {lo:.1f} – crest {hi:.1f} mm³)')
    return solids[0]


def thread_solid(f):
    axis = f.get('axis', 'Z')
    if axis not in AXES:
        raise ValueError('Thread axis must be X, Y or Z')
    major = _num(f, 'major_diameter')
    pitch = _num(f, 'pitch')
    length = _num(f, 'length')
    depth = _num(f, 'depth', 0.42 * pitch)
    op = f.get('operation', 'join')
    if op not in ('join', 'cut'):
        raise ValueError('Thread operation must be join or cut')
    clearance = _num(f, 'clearance', 0.0, positive=False) if op == 'cut' else 0.0
    if clearance < 0:
        raise ValueError('Thread clearance cannot be negative')
    extra = pitch if op == 'cut' else 0.0     # cutters overrun both ends so faces exit cleanly
    start = [_num(f, k, 0, positive=False) for k in ('x', 'y', 'z')]
    i = 'XYZ'.index(axis)
    rod = thread_rod(major, pitch, length + 2 * extra, depth, clearance, bool(f.get('left_hand')), start[i] - extra)
    # Local +Z becomes the thread axis; the axial coordinate is preserved (absolute phase grid).
    if axis == 'X':
        rod = rod.rotate((0, 0, 0), (0, 1, 0), 90)       # z -> +x
        rod = rod.translate((0, start[1], start[2]))
    elif axis == 'Y':
        rod = rod.rotate((0, 0, 0), (1, 0, 0), -90)      # z -> +y
        rod = rod.translate((start[0], 0, start[2]))
    else:
        rod = rod.translate((start[0], start[1], 0))
    return rod, op
