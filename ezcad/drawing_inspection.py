"""Native drawing inspection handoff, not a completed FAI report."""
import csv
import io
from decimal import Decimal


def inspection_csv(dimensions, annotations):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\r\n')
    from .drawing_fair import expanded_hole_requirements
    dimensions=list(expanded_hole_requirements(dimensions))
    angular = any(d.get('kind') == 'ANGULAR' for d in dimensions)
    writer.writerow(['ID','TYPE','REFERENCE','REQUIREMENT','LOWER IN','UPPER IN','REVIEW','ACTUAL','RESULT'] +
                    (['LOWER DEG','UPPER DEG','UNITS'] if angular else []))
    def safe(v):
        v = str(v)
        return "'" + v if v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t','\r','\n')) else v
    for d in dimensions:
        nominal = Decimal(d['nominal_text'])
        # Use displayed drawing requirements, not hidden kernel precision.
        explicit = d['notation'] in ('stacked','limits') or not d['label'].endswith(' (REF)') and d['notation'] != 'basic'
        low = high = ''
        review = 'REFERENCE ONLY'
        if d['notation'] == 'basic':
            review = 'BASIC - REVIEW RELATED GD&T'
        elif explicit:
            if d['notation'] == 'limits':
                low, high = d['lower_text'], d['upper_text']
            else:
                low = str(nominal + Decimal(d['minus_text']))
                high = str(nominal + Decimal(d['plus_text']))
            review = 'REVIEW REQUIRED'
        if d.get('manual_reference'):
            review='MANUAL DRAWING POINT - REVIEW REQUIRED'
        kind=d.get('kind','ENVELOPE')
        reference=d.get('reference') or ((d['view']+' '+d['feature_id']+' '+d['role']) if kind in ('DIAMETER','RADIUS') else ((d['component_id'] or 'ALL')+' '+d['axis']))
        if d.get('members'):
            for i,member in enumerate(d['members'],1):
                member_ref=f"{d['view']} {member['feature_id']} {member['role']} (hole {i} of {d['quantity']})"
                writer.writerow([safe(f"{d['id']}:{i}"),'DIAMETER',safe(member_ref),safe(d['label']),low,high,review,'',''] + (['','','in'] if angular else []))
            continue
        is_angle = kind == 'ANGULAR'
        writer.writerow([safe(d['id']),kind,safe(reference),safe(d['label']),
                         '' if is_angle else low,'' if is_angle else high,review,'',''] +
                        ([low,high,'deg'] if is_angle else ['','','in'] if angular else []))
    for a in annotations:
        if a['kind'] in ('note','general_tolerance','surface_finish'):
            requirement = (f"Ra {a['ra_uin']:g} µin ({a['process']})" if a['kind']=='surface_finish' else a['text'])
            writer.writerow([safe(a['id']),a['kind'].upper(),'MANUAL SHEET ANCHOR',safe(requirement),'','','MANUAL REVIEW - NO AUTOMATIC LIMITS','',''] + (['','',''] if angular else []))
            continue
        if a['kind'] != 'frame':
            continue
        requirement = a['characteristic']+' '+('DIAMETER ' if a['diameter'] else '')+format(a['tolerance'],'.'+str(a['precision'])+'f')
        if a['modifier']:
            requirement += ' '+a['modifier']
        requirement += ''.join(' | '+d['letter']+(' '+d['modifier'] if d['modifier'] else '') for d in a['datums'])
        writer.writerow([safe(a['id']),'GD&T','MANUAL SHEET ANCHOR',safe(requirement),'','','REVIEW REQUIRED - NO FEATURE ASSOCIATION','',''] +
                        (['','','in'] if angular else []))
    return stream.getvalue()
