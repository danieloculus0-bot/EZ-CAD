"""Build ezcad/data/anatomical_base_hm08.npz from pinned, licensed sources.

Inputs (verified by hash, never modified):
  * MakeHuman HM08 base.obj, CC0-1.0, makehumancommunity/makehuman
    revision a8bc2d54ff0ac92e78ff71431b1023eda42bf482 (git blob d26635e9...).
  * MediaPipe canonical_face_model.obj, Apache-2.0 (vendored in ezcad/data).

Output: the closed HM08 body surface in millimetres (y up, z forward), and a
correspondence from each of the 468 MediaPipe face-mesh points to a
triangle and barycentric coordinates on that surface, found by similarity
ICP of the canonical face onto the HM08 face. Reproducible:

    python tools/build_anatomical_base.py /path/to/base.obj
"""
import hashlib
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
BLOB = 'd26635e9326e3cca30778fd7b9c00062b03cce09'
REVISION = 'a8bc2d54ff0ac92e78ff71431b1023eda42bf482'


def parse_hm08(text):
    vertices = []; quads = []; group = ''
    for line in text.splitlines():
        row = line.split()
        if not row or row[0].startswith('#'):continue
        if row[0] == 'v':vertices.append([float(x) for x in row[1:4]])
        elif row[0] == 'g':group = row[1]
        elif row[0] == 'f' and group == 'body':quads.append([int(v.split('/')[0])-1 for v in row[1:]])
    v = np.asarray(vertices, float); q = np.asarray(quads, np.int64)
    if q.shape != (13378, 4):raise ValueError('Unexpected HM08 topology')
    f = np.concatenate((q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
    return v[:13380]*100., f   # decimetres -> millimetres


def _similarity(src, dst):
    a = src.mean(0); b = dst.mean(0); A = src-a; B = dst-b
    U, S, Vt = np.linalg.svd(B.T@A); D = np.eye(3)
    if np.linalg.det(U@Vt) < 0:D[2, 2] = -1
    R = U@D@Vt; s = np.trace(np.diag(S)@D)/np.sum(A*A)
    return s, R, b-s*R@a


def correspondence(v, f, canon):
    import trimesh
    mesh = trimesh.Trimesh(v, f, process=False)
    pts, fid = trimesh.sample.sample_surface(mesh, 600000, seed=0)
    head = pts[:, 1] > v[:, 1].max()-260
    pts, fid = pts[head], fid[head]
    tree = cKDTree(pts)
    nose_hm = v[np.argmax(np.where(v[:, 1] > v[:, 1].max()-260, v[:, 2], -1e9))]
    c = canon*10.; c = c-c[1]+nose_hm       # cm -> mm, nose tip on nose tip
    s, R, t = 1., np.eye(3), np.zeros(3)
    for _ in range(40):
        y = s*c@R.T+t; _, idx = tree.query(y)
        s, R, t = _similarity(c, pts[idx])
    y = s*c@R.T+t; d, idx = tree.query(y)
    faces = fid[idx]; tri = v[f[faces]]
    # Barycentric coordinates of the projection onto each triangle plane.
    v0, v1, p = tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0], pts[idx]-tri[:, 0]
    d00 = np.einsum('ij,ij->i', v0, v0); d01 = np.einsum('ij,ij->i', v0, v1); d11 = np.einsum('ij,ij->i', v1, v1)
    d20 = np.einsum('ij,ij->i', p, v0); d21 = np.einsum('ij,ij->i', p, v1); den = d00*d11-d01*d01
    b = (d11*d20-d01*d21)/den; g = (d00*d21-d01*d20)/den
    bary = np.clip(np.c_[1-b-g, b, g], 0, 1); bary /= bary.sum(1, keepdims=True)
    return faces, bary, float(np.median(d)), float(s)


def main(path):
    raw = Path(path).read_bytes()
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() != BLOB:
        raise SystemExit('HM08 base.obj does not match the pinned git blob')
    v, f = parse_hm08(raw.decode('ascii'))
    sys.path.insert(0, str(ROOT))
    from ezcad.face_prior import topology
    canon, _ = topology()
    faces, bary, residual, scale = correspondence(v, f, canon)
    out = ROOT/'ezcad'/'data'/'anatomical_base_hm08.npz'
    np.savez_compressed(out, vertices=v.astype(np.float32), faces=f.astype(np.int32),
                        mp_faces=faces.astype(np.int32), mp_bary=bary.astype(np.float32),
                        source=np.array(f'MakeHuman HM08 base.obj CC0-1.0 revision {REVISION} blob {BLOB}'),
                        correspondence=np.array(f'MediaPipe canonical face ICP onto HM08; median residual {residual:.2f} mm; scale {scale:.3f}'))
    print(out, out.stat().st_size, 'bytes; correspondence median residual', round(residual, 2), 'mm; scale', round(scale, 3))


if __name__ == '__main__':
    main(sys.argv[1])
