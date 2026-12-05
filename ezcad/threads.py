"""Native modeled helical threads (exact B-rep sweep, millimetres).

Feature ``{"type": "thread", ...}`` fields:

``x, y, z``          start of the thread axis
``axis``             ``X``, ``Y`` or ``Z`` (thread advances along +axis)
``major_diameter``   external thread crest diameter
``pitch``            axial advance per turn (single start)
``length``           threaded length
``depth``            radial thread depth (default 0.5 * pitch, trapezoidal)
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


def thread_rod(major, pitch, length, depth, clearance=0.0, left=False):
    """Threaded rod on +Z from the origin. ``clearance`` grows every surface."""
    if depth >= major / 2 * 0.6:
        raise ValueError('Thread depth too large for diameter')
    if pitch > length:
        raise ValueError('Thread length must exceed one pitch')
    root = major / 2 - depth + clearance
    crest = major / 2 + clearance
    overlap = min(0.25 * depth, 0.2)
    base = root - overlap
    # Trapezoid in the local radial (X) / axial (Z) plane.
    half_root = 0.36 * pitch + clearance * 0.5
    half_crest = 0.18 * pitch + clearance * 0.5
    if half_root >= 0.5 * pitch:
        half_root = 0.49 * pitch
    pts = [(base, -half_root), (crest, -half_crest), (crest, half_crest), (base, half_root)]
    profile = cq.Workplane('XZ').polyline(pts).close().wire().val()
    helix = cq.Wire.makeHelix(pitch, length, base, lefthand=bool(left))
    ridge = cq.Solid.sweep(profile, [], helix, isFrenet=True)
    core = cq.Solid.makeCylinder(root, length)
    rod = core.fuse(ridge).clean()
    # Trim ridge overshoot at both ends to the exact threaded length.
    box = cq.Solid.makeBox(4 * crest, 4 * crest, length, cq.Vector(-2 * crest, -2 * crest, 0))
    rod = rod.intersect(box)
    solids = rod.Solids()
    if len(solids) != 1 or not rod.isValid():
        raise ValueError('Thread sweep did not produce one valid solid')
    return solids[0]


def thread_solid(f):
    axis = f.get('axis', 'Z')
    if axis not in AXES:
        raise ValueError('Thread axis must be X, Y or Z')
    major = _num(f, 'major_diameter')
    pitch = _num(f, 'pitch')
    length = _num(f, 'length')
    depth = _num(f, 'depth', 0.5 * pitch)
    op = f.get('operation', 'join')
    if op not in ('join', 'cut'):
        raise ValueError('Thread operation must be join or cut')
    clearance = _num(f, 'clearance', 0.0, positive=False) if op == 'cut' else 0.0
    if clearance < 0:
        raise ValueError('Thread clearance cannot be negative')
    extra = 0.0
    if op == 'cut':
        # Extend the cutter slightly past both ends so faces exit cleanly.
        extra = pitch
    rod = thread_rod(major, pitch, length + 2 * extra, depth, clearance, bool(f.get('left_hand')))
    rod = rod.translate((0, 0, -extra))
    if axis == 'X':
        rod = rod.rotate((0, 0, 0), (0, 1, 0), 90)
    elif axis == 'Y':
        rod = rod.rotate((0, 0, 0), (1, 0, 0), -90)
    start = tuple(_num(f, k, 0, positive=False) for k in ('x', 'y', 'z'))
    return rod.translate(start), op
