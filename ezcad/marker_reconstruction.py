"""One-shot metric reconstruction from paired photos, masks and a calibration target."""
import hashlib
import json


def execute(req):
    from .calibration import execute as calibrate
    from .visual_hull import execute as reconstruct
    op=req.get('operation')
    if op not in ('marker_hull','marker_prior'):raise ValueError('Unsupported marker reconstruction operation')
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    if not isinstance(req.get('masks'),list):raise ValueError('Supply matched subject silhouette masks')
    calibrated=calibrate(req)
    body={'operation':'calibrated_prior' if op=='marker_prior' else 'calibrated_hull',
          'allow_estimate':True,'masks':calibrated['masks'],'cameras':calibrated['cameras']}
    for key in ('bounds_mm','resolution','prior','max_shift_mm','iterations','view_selection'):
        if key in req:body[key]=req[key]
    result=reconstruct(body)
    views=calibrated['views']
    # No source bytes or undistorted mask data retained in the receipt.
    source_hashes=[v['source_sha256'] for v in views]
    mask_hashes=[v['mask_source_sha256'] for v in views]
    evidence={'photo_hashes':source_hashes,'mask_hashes':mask_hashes,
              'marker_map':req['marker_map'],'intrinsic':req['intrinsic'],'distortion':req['distortion']}
    result.update(kind=op,source_sha256=hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest(),
                  calibration={'method':calibrated['method'],'views':views,'physical_scale_verified':False,
                               'max_rms_px':max(v['inlier_rms_px'] for v in views)},
                  native_import=True,estimated=True)
    return result
