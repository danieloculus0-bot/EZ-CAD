import numpy as np
import pytest
import trimesh

from ezcad import seed_fit
from ezcad.anatomical_fit import ANATOMY, BACKGROUND, landmark_points, _render_ids


def _sphere(r=50., colored=True):
    m = trimesh.creation.icosphere(subdivisions=4, radius=r)
    if colored:
        c = ((m.vertices-m.vertices.min(0))/np.ptp(m.vertices, axis=0)*255).astype(np.uint8)
        m.visual.vertex_colors = np.c_[c, np.full(len(c), 255)]
    return m


def _camera(yaw, dist=600., f=900., size=(480, 480)):
    a = np.radians(yaw); C = np.array([dist*np.sin(a), -dist*np.cos(a), 30.])
    fwd = -C/np.linalg.norm(C); up = np.array([0, 0, 1.]); right = np.cross(fwd, up); right /= np.linalg.norm(right)
    down = np.cross(fwd, right); R = np.stack([right, down, fwd]); t = -R@C
    K = np.array([[f, 0, size[1]/2], [0, f, size[0]/2], [0, 0, 1]])
    return K@np.c_[R, t]


def _views(mesh, yaws=(0, 60, 120, 180, 240, 300)):
    out = []
    for y in yaws:
        P = _camera(y); ids = _render_ids(mesh, P, (480, 480))
        lab = np.where(ids >= 0, ANATOMY, BACKGROUND).astype(np.int8); out.append({'projection': P, 'label': lab})
    return out


def _face_points(head):
    """Fake 468 evidence points: only the indices the crown fit reads matter."""
    X = np.zeros((468, 3)); v = np.asarray(head.vertices)
    def surf(d):
        d = np.asarray(d, float); d /= np.linalg.norm(d); return v[np.argmax(v@d)]
    for i in seed_fit.HAIRLINE:X[i] = surf([0, -1, .55])
    X[seed_fit.CHIN] = surf([0, -1, -1.]); X[1] = surf([0, -1, 0]); X[454] = surf([1, -.2, 0]); X[234] = surf([-1, -.2, 0])
    return X


def test_mirrored_view_rejected():
    with pytest.raises(ValueError, match='mirrored'):
        seed_fit.project(np.zeros((3, 3)), view=np.eye(3))
    seed_fit.project(np.random.default_rng(0).normal(size=(10, 3)))     # TRIPOSR_VIEW is valid


def test_render_is_not_mirrored():
    m = _sphere(); v = np.asarray(m.vertices)
    uv, _, _ = seed_fit.project(v)
    # Subject faces +x, z up: the subject's left (+y) appears on image right.
    assert uv[np.argmax(v[:, 1]), 0] > uv[np.argmin(v[:, 1]), 0]
    assert uv[np.argmax(v[:, 2]), 1] < uv[np.argmin(v[:, 2]), 1]


def test_correspondence_round_trip():
    m = _sphere(); v = np.asarray(m.vertices)
    front = np.flatnonzero(v[:, 0] > 30)[:40]
    uv, _, _ = seed_fit.project(v, size=1024)
    corr, receipt = seed_fit.correspondence(m, lambda rgb:uv[front], size=1024)
    P = landmark_points(v, np.asarray(m.faces), corr)
    assert receipt['off_mesh'] == 0
    assert np.max(np.linalg.norm(P-v[front], axis=1)) < 1.5


def test_correspondence_requires_face():
    with pytest.raises(ValueError, match='No face'):
        seed_fit.correspondence(_sphere(), lambda rgb:None, size=256)


def test_solidify_closes_open_seed_and_crops():
    m = _sphere(); keepf = ~(m.triangles_center[:, 2] < -35)      # open bottom
    open_ = trimesh.Trimesh(m.vertices, m.faces[keepf], process=False)
    open_.visual.vertex_colors = m.visual.vertex_colors
    assert not open_.is_watertight
    solid = seed_fit.solidify(open_, pitch=2.)
    # Solid, not a hollow double-walled shell (which is also watertight).
    assert solid.is_watertight and solid.volume > .85*m.volume
    assert seed_fit.solidify.last['fill_ratio'] > 2.5
    assert len(solid.visual.vertex_colors) == len(solid.vertices)
    cropped = seed_fit.solidify(open_, pitch=2., keep=lambda p:p[:, 2] > 0)
    assert cropped.is_watertight and cropped.bounds[0, 2] > -3 and cropped.volume < .6*solid.volume


def test_head_axes_signs():
    head = trimesh.creation.icosphere(subdivisions=4, radius=1.); head.apply_scale([70, 90, 110])
    up, right, fwd = seed_fit.head_axes(_face_points(head))
    assert up[2] > .8 and fwd[1] < -.8 and abs(right[0]) > .9


def test_crown_deform_smooth_at_hairline():
    v = np.column_stack([np.zeros(200), np.zeros(200), np.linspace(-20, 80, 200)])
    out = seed_fit.crown_deform(v, np.zeros(3), np.array([0, 0, 1.]), np.array([1, 0, 0.]), np.array([0, -1, 0.]), (1.3, 1, 1), ramp=40.)
    lift = out[:, 2]-v[:, 2]
    assert np.allclose(lift[v[:, 2] <= 0], 0)
    z = v[:-1, 2]; slope = np.diff(lift)/np.diff(v[:, 2])
    assert np.max(np.abs(slope[(z > 0) & (z < 2)])) < .01      # starts flat: no ledge
    # A lift pivoting at the brow instead (the ledge) peaks near slope .84.
    assert np.max(slope) < .55
    assert lift[-1] == pytest.approx(.3*80, rel=1e-6)


def test_crown_fit_recovers_short_crown():
    head = trimesh.creation.icosphere(subdivisions=4, radius=1.); head.apply_scale([70, 90, 110])
    X = _face_points(head); views = _views(head)
    up, right, fwd = seed_fit.head_axes(X); base = X[list(seed_fit.HAIRLINE)].mean(0)
    short = trimesh.Trimesh(seed_fit.crown_deform(head.vertices, base, up, right, fwd, (.8, .9, .9)), head.faces, process=False)
    out, r = seed_fit.crown_fit(short, X, views, steps=(.08, .04))
    assert r['iou_after'] > r['iou_before']+.02
    assert r['height'] > 1.1 and r['iou_after'] > .97
    assert {'front_depth', 'back_depth', 'breadth'} <= set(r) and out.is_watertight


def test_crown_back_depth_only_moves_the_back():
    v = np.array([[0, -50., 60.], [0, 50., 60.]])      # fwd is -y: first point is in front
    out = seed_fit.crown_deform(v, np.zeros(3), np.array([0, 0, 1.]), np.array([1, 0, 0.]), np.array([0, -1, 0.]),
                                (1., 1., 1.3, 1.), ramp=40.)
    assert np.allclose(out[0], v[0]) and out[1, 1] > v[1, 1]+10


def test_neck_keep_cuts_shoulders_keeps_jaw():
    head = trimesh.creation.icosphere(subdivisions=4, radius=1.); head.apply_scale([70, 90, 110])
    X = _face_points(head); keep = seed_fit.neck_keep(X)
    up, right, fwd = seed_fit.head_axes(X); chin = X[seed_fit.CHIN]
    axis = X[[234, 454]].mean(0)
    shoulder = axis+up*((chin-axis)@up-60)+right*150
    neck = axis+up*((chin-axis)@up-60)
    deep = axis+up*((chin-axis)@up-140)
    assert keep(np.array([chin, neck, X[454]])).all()
    assert not keep(np.array([shoulder, deep])).any()


def _tiny_request(**extra):
    import base64, io
    from PIL import Image
    imgs = []
    for k in range(3):
        a = np.full((80, 80, 3), 40*k+20, np.uint8); b = io.BytesIO(); Image.fromarray(a).save(b, 'PNG')
        imgs.append(base64.b64encode(b.getvalue()).decode())
    return {'allow_estimate': True, 'images': imgs, 'neutral_indices': [0, 1, 2],
            'stable_labels': [str(i) for i in range(12)], **extra}


def test_generator_rejects_unknown_method():
    from ezcad.human_generate import execute
    with pytest.raises(ValueError, match='reconstruction or seeded'):
        execute(_tiny_request(method='magic'))


def test_seeded_method_requires_face_prior():
    from ezcad.human_generate import execute
    with pytest.raises(ValueError, match='needs the face prior'):
        execute(_tiny_request(method='seeded', face_prior=False, masks=None,
                              observations=[{str(i): [10+i, 10+i] for i in range(12)}]*3))


def test_upright_output_frame():
    from ezcad.human_generate import _upright
    head = trimesh.creation.icosphere(subdivisions=4, radius=1.); head.apply_scale([70, 90, 110])
    X = _face_points(head)
    # Arbitrary evidence frame (a tilted camera frame).
    R0 = trimesh.transformations.rotation_matrix(1.1, [.3, .8, .5])[:3, :3]; Xc = X@R0.T
    R = _upright({'face_prior': {}, 'fixed_anchors': {str(i): p.tolist() for i, p in enumerate(Xc)}})
    Y = Xc@R.T
    assert np.isclose(np.linalg.det(R), 1)
    assert (Y[10]-Y[152])[2] > .95*np.linalg.norm(Y[10]-Y[152])          # forehead above chin
    assert (Y[1]-Y[[234, 454]].mean(0))[1] < 0                            # face toward -Y
    assert _upright({'fixed_anchors': {}}) is None                        # no face prior: unchanged


def test_flat_base_is_planar_and_closed():
    head = trimesh.creation.icosphere(subdivisions=4, radius=1.); head.apply_scale([70, 90, 110])
    X = _face_points(head); up, _, _ = seed_fit.head_axes(X)
    out, r = seed_fit.flat_base(head, X, 20.)
    h = out.vertices@up; plane = X[seed_fit.CHIN]@up-20.
    assert out.is_watertight and out.volume > 0
    assert abs(h.min()-plane) < 1e-3 and r['base_area_mm2'] > 1000


def test_face_detail_moves_only_the_face_and_stays_closed():
    head = trimesh.creation.icosphere(subdivisions=5, radius=1.); head.apply_scale([70, 90, 110])
    from ezcad.anatomical_fit import load_base, landmark_points
    base, corr, _ = load_base()
    X = landmark_points(np.asarray(base.vertices), np.asarray(base.faces), corr)   # a plausible 468-point face
    # Place a smooth "seed" head around those points.
    c = X.mean(0); head.apply_translation(c-head.vertices.mean(0))
    out, r = seed_fit.face_detail(head, X, samples=400_000)
    moved = np.linalg.norm(out.vertices-head.vertices, axis=1)
    up, right, fwd = seed_fit.head_axes(X)
    back = (head.vertices-X[[234, 454]].mean(0))@fwd < 0
    assert moved[back].max() == 0                        # back of head untouched
    assert r['face_vertices'] > 100 and moved.max() < 8.01
    assert out.is_watertight


def test_phone_photo_normalization():
    import base64, io
    from PIL import Image
    from ezcad.human_generate import _normalize, WORK_MAX_SIDE
    def jpeg(size, orientation=1, focal35=None):
        im = Image.new('RGB', size, (120, 90, 60)); ex = im.getexif(); ex[274] = orientation
        if focal35:ex.get_ifd(34665)[41989] = focal35
        b = io.BytesIO(); im.save(b, 'JPEG', exif=ex.tobytes()); return base64.b64encode(b.getvalue()).decode()
    plain = jpeg((400, 300))
    out, changed = _normalize([plain, jpeg((400, 300), 6, 26), jpeg((5000, 4000))])
    assert out[0] == plain and [c['photo'] for c in changed] == [1, 2]
    with Image.open(io.BytesIO(base64.b64decode(out[1]))) as im:
        assert im.size == (300, 400) and im.getexif().get(274, 1) == 1
        assert im.getexif().get_ifd(34665).get(41989) == 26        # focal prior kept
    with Image.open(io.BytesIO(base64.b64decode(out[2]))) as im:
        assert max(im.size) == WORK_MAX_SIDE


def test_seed_plausibility_rejects_relief():
    from ezcad.anatomical_fit import load_base, landmark_points
    base, corr, _ = load_base()
    X = landmark_points(np.asarray(base.vertices), np.asarray(base.faces), corr)
    head, hcorr = seed_fit.anatomical_seed(X)
    ok, r = seed_fit.plausibility(head, hcorr)
    assert ok, r
    up, right, fwd = seed_fit.head_axes(X)
    v = np.asarray(head.vertices); ear = X[[234, 454]].mean(0)
    depth = (v-ear)@fwd
    flat = head.copy(); flat.vertices = v-np.outer(np.where(depth < 0, .85*depth, 0), fwd)   # crush the back
    ok, r = seed_fit.plausibility(flat, hcorr)
    assert not ok and r['behind_ear_depth_face_widths'] < .6
