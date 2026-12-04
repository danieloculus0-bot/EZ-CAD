"""Bounded COLMAP images.bin inspection; no reconstruction or persistence."""
import math
import struct
from itertools import combinations


def registration_details(path, rows):
    """Return registered source identities and sparse camera direction evidence.

    COLMAP stores world-to-camera quaternions. Its optical axis in world
    coordinates is the third row of the rotation matrix. Direction spread is
    not physical surface coverage, object-centric pose or metric calibration.
    """
    by_name={r['name']:r['sha256'] for r in rows}
    if len(by_name)!=len(rows):raise ValueError('Duplicate assessed view names')
    poses={}
    if path is not None:
        p=path/'images.bin'
        if not p.is_file() or p.stat().st_size>128_000_000:
            raise ValueError('Missing or oversized sparse registration model')
        with p.open('rb') as f:
            def read(n):
                data=f.read(n)
                if len(data)!=n:raise ValueError('Truncated sparse registration model')
                return data
            count=struct.unpack('<Q',read(8))[0]
            if count>len(rows):raise ValueError('Invalid registered view count')
            ids=set()
            for _ in range(count):
                ident,w,x,y,z,tx,ty,tz,camera=struct.unpack('<i7di',read(64))
                if ident in ids or not all(math.isfinite(v) for v in (w,x,y,z,tx,ty,tz)):
                    raise ValueError('Invalid sparse camera pose')
                ids.add(ident)
                norm=math.sqrt(w*w+x*x+y*y+z*z)
                if not .99<=norm<=1.01:raise ValueError('Invalid sparse camera quaternion')
                w,x,y,z=(v/norm for v in (w,x,y,z))
                name=bytearray()
                for _ in range(256):
                    b=read(1)
                    if b==b'\0':break
                    name.extend(b)
                else:raise ValueError('Invalid sparse image name')
                try:name=name.decode('utf-8')
                except UnicodeDecodeError as e:raise ValueError('Invalid sparse image name') from e
                if name not in by_name or name in poses:raise ValueError('Sparse image does not match assessed source')
                n=struct.unpack('<Q',read(8))[0]
                if n>1_000_000:raise ValueError('Too many sparse observations')
                observations=sum(pid>=0 for _,_,pid in struct.iter_unpack('<ddq',read(24*n)))
                poses[name]={'registered':True,'triangulated_observations':observations,
                             'axis':(2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y))}
            if f.read(1):raise ValueError('Unexpected trailing sparse registration data')
    angles=[math.degrees(math.acos(max(-1.,min(1.,sum(a*b for a,b in zip(p['axis'],q['axis']))))))
            for p,q in combinations(poses.values(),2)]
    registered_views=[{'sha256':r['sha256'],'registered':r['name'] in poses,
                       'triangulated_observations':poses.get(r['name'],{}).get('triangulated_observations',0)} for r in rows]
    return {'views':registered_views,'registered_views':len(poses),
            'max_optical_axis_separation_deg':max(angles,default=None),
            'triangulated_observations':sum(p['triangulated_observations'] for p in poses.values()),
            'coverage':'unverified','method':'COLMAP sparse registered camera optical axes and observation counts'}
