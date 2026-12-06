"""Pinned CC0 MakeHuman HM08 generic anatomical reference.

Only mesh data is reused, not MakeHuman program logic. Internal helper cubes
provide candidate landmark correspondences and are never exported as surface.
The asset is generic, not a trained or subject-specific anatomical prediction.
"""
import numpy as np
import trimesh

ASSET='makehuman-hm08.obj'
REVISION='a8bc2d54ff0ac92e78ff71431b1023eda42bf482'
BLOB='d26635e9326e3cca30778fd7b9c00062b03cce09'
SHA256='8e761e6624b8f54536409135d1636da63b32486a90d4897f84e121d144f6fb4c'
URL='https://raw.githubusercontent.com/makehumancommunity/makehuman/'+REVISION+'/makehuman/data/3dobjs/base.obj'
SIZE=1749303
# Joint centers are approximate correspondences to detector labels, not
# validated surface landmark equivalence. Do not guess nose, heel or ear IDs.
MAPPING={}
for side,ids in (('l',(11,13,15,23,25,27)),('r',(12,14,16,24,26,28))):
    for label,name in zip(ids,('shoulder','elbow','hand','upper-leg','knee','ankle')):
        MAPPING['b'+str(label)]='joint-'+side+'-'+name


def parse(text):
    vertices=[];quads=[];groups={};group=''
    for line in text.splitlines():
        row=line.split()
        if not row or row[0].startswith('#'):continue
        if row[0]=='v':
            if len(row)!=4:raise ValueError('Unexpected HM08 vertex record')
            vertices.append([float(x) for x in row[1:]])
        elif row[0]=='g':
            if len(row)!=2:raise ValueError('Unexpected HM08 face group')
            group=row[1]
        elif row[0]=='f' and (group=='body' or group.startswith('joint-')):
            ids=[int(v.split('/')[0])-1 for v in row[1:]]
            if len(ids)!=4 or len(set(ids))!=4 or min(ids)<0 or max(ids)>=len(vertices):
                raise ValueError('Invalid HM08 quad')
            if group=='body':quads.append(ids)
            else:groups.setdefault(group,set()).update(ids)
    v=np.asarray(vertices,float);q=np.asarray(quads,np.int64)
    if v.shape!=(19158,3) or q.shape!=(13378,4) or not np.isfinite(v).all() or set(q.ravel())!=set(range(13380)):
        raise ValueError('Unexpected pinned HM08 topology')
    if any(len(groups.get(name,()))!=8 for name in MAPPING.values()):
        raise ValueError('Missing or malformed HM08 joint helper')
    faces=np.concatenate((q[:,[0,1,2]],q[:,[0,2,3]]),axis=0)
    mesh=trimesh.Trimesh(vertices=v[:13380].copy(),faces=faces,process=False)
    if not mesh.is_volume or mesh.body_count!=1:raise ValueError('HM08 body is not a single closed positive volume')
    anchors={k:v[sorted(groups[name])].mean(axis=0).tolist() for k,name in MAPPING.items()}
    return mesh,anchors


def load():
    import hashlib
    from .human_runtime import verified
    path=verified(ASSET)
    if path is None:raise ValueError('Install and verify the local anatomical reference first')
    raw=path.read_bytes()
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=BLOB:
        raise ValueError('HM08 Git blob identity mismatch')
    mesh,anchors=parse(raw.decode('ascii'))
    return mesh,anchors,{'license':'CC0-1.0','revision':REVISION,'asset_sha256':SHA256,
        'asset_git_blob':BLOB,'source_url':URL,'body_vertices':len(mesh.vertices),
        'body_triangles':len(mesh.faces),'approximate_mapping':MAPPING}
