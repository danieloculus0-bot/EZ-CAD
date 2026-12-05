"""Anatomical envelope for regions no photograph constrains.

Front-hemisphere captures (selfies, a few turned views) never close the
silhouette cones behind the head: the visual hull runs away from the camera
until it leaves the working volume. Rather than fail, or invent detail, this
module bounds *only the unobserved back of the head* with a smooth cranial
envelope scaled from the subject's own facial landmarks:

* head frame from the subject's temples (MediaPipe 127/356), forehead (10),
  chin (152) and nose tip (1);
* cranial breadth and length as typical adult ratios of the subject's
  bitemporal width (breadth ~1.10 W, glabella-to-back length ~1.38 W);
* an ellipsoid for the cranium plus a cylinder for the neck;
* the envelope only acts behind the coronal plane through the temples.
  Everything in front of it is governed by photographs alone.

Geometry shaped by this envelope is inferred, never observed, and is
reported as such. The ratios are a starting hypothesis, not evidence about
the individual; whenever a rear or side photograph is available the
silhouettes carve inside the envelope and win.
"""
import numpy as np

REQUIRED = ('127', '356', '10', '152', '1')
BREADTH, LENGTH, VERTEX = 1.10, 1.38, .30
EAR_BREADTH = 1.25
HAT_REACH = .6
NECK_LENGTH = .6


def frame(anchors):
    if not all(k in anchors for k in REQUIRED):return None
    a = {k: np.asarray(anchors[k], float) for k in REQUIRED}
    x = a['356']-a['127']; W = float(np.linalg.norm(x))
    up = a['10']-a['152']; H = float(np.linalg.norm(up))
    if W <= 1e-9 or H <= 1e-9:return None
    x /= W; y = up-x*(up@x); y /= np.linalg.norm(y)
    z = np.cross(x, y)
    if (a['1']-(a['127']+a['356'])/2)@z < 0:z = -z; x = -x
    return {'x': x, 'y': y, 'z': z, 'width': W, 'height': H,
            'temple_mid': (a['127']+a['356'])/2, 'nose': a['1'], 'chin': a['152'], 'forehead': a['10']}


def envelope(anchors, front_sides=False):
    """Return (field, receipt): field(points) > 0 inside the permitted volume."""
    f = frame(anchors)
    if f is None:return None, {'status': 'unavailable', 'reason': 'required facial landmarks not triangulated'}
    W, H = f['width'], f['height']
    breadth, length = BREADTH*W, LENGTH*W
    # Front of the cranium near the forehead; centre half a length behind it.
    front = f['forehead']@f['z']
    centre_z = front-length/2
    top = f['forehead']@f['y']+VERTEX*H
    bottom = f['chin']@f['y']
    centre_y = (top+bottom)/2+.1*H; half_h = (top-bottom)/2+.1*H
    neck_r = .42*W
    coronal = f['temple_mid']@f['z']

    def field(points):
        p = np.asarray(points, float)
        X = p@f['x']-f['temple_mid']@f['x']; Y = p@f['y']; Z = p@f['z']
        e = 1-np.sqrt((X/(breadth/2))**2+((Y-centre_y)/half_h)**2+((Z-centre_z)/(length/2))**2)
        neck_axis_z = f['chin']@f['z']-.35*W
        n = 1-np.hypot(X, Z-neck_axis_z)/neck_r
        # Neck: from just below the cranium down to 0.6 face heights under the chin.
        n = np.where((Y < bottom+.1*H) & (Y > bottom-NECK_LENGTH*H), n, -1)
        inside = np.maximum(e, n)*min(breadth, length)/2
        if not front_sides:
            # In front of the coronal plane the envelope never constrains.
            return np.where(Z > coronal, np.inf, inside).astype(np.float32)
        # Optional front-lateral bound (sides, cheeks, ears) for captures whose
        # silhouettes do not close there either. Ears get extra breadth; the
        # region above the forehead (hair, hats) stays unconstrained; below the
        # chin the neck may not come forward of the chin.
        e2 = 1-np.sqrt((X/(EAR_BREADTH*breadth/2))**2+((Y-centre_y)/half_h)**2+((Z-centre_z)/(length/2))**2)
        side = e2*min(breadth, length)/2
        neck_front = (f['chin']@f['z']-.10*W)-Z
        front = np.where(Y < bottom, np.minimum(np.maximum(side, n*min(breadth, length)/2), neck_front), side)
        # Above the forehead hair or a hat may project well forward (a cap
        # brim), but not without limit: at most 0.6 W ahead of the forehead.
        hat = (f['forehead']@f['z']+HAT_REACH*W)-Z
        front = np.where(Y > f['forehead']@f['y'], hat, front)
        return np.where(Z > coronal, front, inside).astype(np.float32)

    def extent(margin=.05):
        """World-axis bounding box of the permitted volume (sampled)."""
        g = np.linspace(-1, 1, 25); a, b, c = np.meshgrid(g, g, g, indexing='ij')
        local = np.c_[a.ravel()*EAR_BREADTH*breadth/2, b.ravel()*half_h+centre_y-.6*H*(b.ravel() < 0), c.ravel()*(length/2+HAT_REACH*W)+centre_z+.3*W]
        P = np.outer(local[:, 0]+f['temple_mid']@f['x'], f['x'])+np.outer(local[:, 1], f['y'])+np.outer(local[:, 2], f['z'])
        P = P[field(P) > 0]
        lo, hi = P.min(0), P.max(0); pad = margin*(hi-lo)
        return np.array([lo-pad, hi+pad])

    field.extent = extent
    return field, {'status': 'applied', 'region': 'behind the coronal plane through the temples',
                   'bitemporal_width': W, 'face_height': H, 'cranial_breadth': breadth, 'cranial_length': length,
                   'ratios': {'breadth_to_width': BREADTH, 'length_to_width': LENGTH, 'vertex_above_forehead_to_height': VERTEX},
                   'evidence': 'inferred', 'basis': 'typical adult cranial ratios scaled by the subject\'s own landmarks'}
