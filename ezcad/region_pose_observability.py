"""Local 3D observability checks for alternate-pose landmark fusion."""
import numpy as np
from .anatomical_features import _solve,_errors,_independent


def qualify(point,rows,region_span,tolerance):
    """Estimate geometric sensitivity, not a statistical confidence interval.

    Leave-one-view-out coordinates and the perspective Jacobian must agree
    within a region-relative budget. No image-derived depth is invented.
    """
    p=np.asarray(point,float)
    report={'accepted':False,'reason':'insufficient_independent_views'}
    if len(rows)<3 or not np.isfinite(region_span) or region_span<=1e-8:
        return report
    if p.shape!=(3,) or not np.isfinite(p).all():return report
    jac=[]
    for _,P,_ in rows:
        P=np.asarray(P,float);q=P@np.r_[p,1.]
        if q[2]<=1e-8:
            report['reason']='behind_camera';return report
        uv=q[:2]/q[2]
        jac.extend((P[:2,:3]-uv[:,None]*P[2,:3])/q[2])
    s=np.linalg.svd(np.asarray(jac),compute_uv=False)
    if s[-1]<=1e-10:
        report['reason']='unobservable_depth';return report
    # Bound linearized coordinate sensitivity to a stacked pixel perturbation.
    sensitivity=float(tolerance*np.sqrt(2*len(rows))/s[-1])
    report.update(jacobian_condition=float(s[0]/s[-1]),
                  linearized_sensitivity_relative=sensitivity/region_span)
    limit=.05*region_span
    if sensitivity>limit:
        report['reason']='local_depth_uncertainty';return report
    deviations=[]
    for i in range(len(rows)):
        train=rows[:i]+rows[i+1:]
        estimate=_solve(train)
        if estimate is None or not _independent(train,estimate):
            report['reason']='leave_one_out_baseline';return report
        if not np.isfinite(_errors(rows,estimate)).all() or _errors(rows,estimate).max()>tolerance:
            report['reason']='leave_one_out_reprojection';return report
        deviations.append(float(np.linalg.norm(estimate-p)))
    report['leave_one_out_max_relative']=max(deviations)/region_span
    if max(deviations)>limit:
        report['reason']='leave_one_out_local_drift';return report
    report.update(accepted=True,reason='locally_observable_estimate',
                  relative_limit=.05,physical_accuracy_verified=False)
    return report
