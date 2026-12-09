"""Preview-only diagnostic receipts for native hole callouts and locations."""
from xml.etree import ElementTree as ET
from .drawing_hole_dimensions import render_holes
from .drawing_hole_locations import render_locations


def diagnose_holes(model, pose, projected, transforms, slots, scale, targets, specs):
    if not isinstance(specs,dict) or set(specs)-{'callouts','locations'}:
        raise ValueError('Invalid hole reference diagnostics')
    issues=[]
    rims={(t['feature_id'],t['role']):t for t in targets}
    for kind,limit,renderer in (('callouts',40,render_holes),('locations',80,render_locations)):
        rows=specs.get(kind,[])
        if not isinstance(rows,list) or len(rows)>limit:
            raise ValueError('Invalid hole diagnostic list')
        for s in rows:
            if not isinstance(s,dict) or not isinstance(s.get('id'),str):
                raise ValueError('Invalid hole diagnostic specification')
            def issue(field,message):
                issues.append({'kind':kind,'id':s['id'],'field':field,'message':message})
            before=len(issues)
            role=s.get('role','bore')
            primary=rims.get((s.get('feature_id'),role))
            if primary is None:
                issue('feature_id','Missing or invisible native hole rim')
            if kind=='callouts':
                for i,fid in enumerate(s.get('members') or []):
                    t=rims.get((fid,'bore'))
                    if t is None:
                        issue('members:'+str(i),'Missing or invisible grouped bore')
                    elif primary and (t['view']!=primary['view'] or abs(t['diameter_in']-primary['diameter_in'])>1e-5/25.4):
                        issue('members:'+str(i),'Grouped bore diameter or view differs from leader')
                if s.get('manufacturing') is not None and primary:
                    geo=primary.get('manufacturing')
                    fields={'depth_in','head_diameter_in','head_depth_in','included_angle_deg'}
                    if not geo or set(s['manufacturing'])!=fields.intersection(geo):
                        issue('feature_id','Replacement must preserve verified manufacturing requirements')
            elif s.get('kind')=='spacing':
                target=rims.get((s.get('target_id'),s.get('target_role','bore')))
                if target is None:
                    issue('target_id','Missing or invisible target hole center')
                elif primary and (target['view']!=primary['view'] or target['feature_id']==primary['feature_id']):
                    issue('target_id','Spacing requires a distinct hole in the same view')
            elif primary and not any(e['axis']==s.get('axis') and e['datum']==s.get('datum') for e in primary['datum_edges']):
                issue('datum','Straight datum edge no longer spans the hole center')
            # Use the authoritative renderer to catch all other individual
            # constraints (including complete group rims and label placement).
            if len(issues)==before:
                try:
                    args=(ET.Element('diagnostic'),model,pose,[s],projected,transforms,slots)
                    renderer(*args,scale,set()) if kind=='callouts' else renderer(*args,set())
                except (ValueError,TypeError,KeyError) as exc:
                    issue('dimension',str(exc))
    return issues
