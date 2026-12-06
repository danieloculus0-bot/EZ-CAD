"""ANSI A/B drawing preview with common physical scale and linked BOM leaders.

Native B-rep hidden-line projection is used by default; wireframe is optional.
No files are written; callers explicitly export the returned SVG and save ledger.
"""
import math
from xml.etree import ElementTree as ET
from .drawing_dimension_graphics import render_dimensions
from .drawing_hole_dimensions import render_holes
from .drawing_hole_locations import render_locations
from .drawing_hole_diagnostics import diagnose_holes
from .drawing_snap import snap_targets
from .drawing_point_dimensions import point_targets, render_points, render_sketch, native_circle_points, native_prism_edges, native_slot_points, diagnose_point_references
from .drawing_gdt import render_annotations
from .drawing_bom import build_bom, bom_csv
from .drawing_projection import project_edges
from .drawing_detail import validate_detail, draw_detail
from .drawing_break import validate_break, draw_break
from .drawing_section import section_geometry, hatch_faces
from .drawing_section_graphics import CUTS, HATCH_PITCH_IN, validate_section, cutting_plane
from .drawing_title_block import SIZES, default_block, render as render_title_block

NS = 'http://www.w3.org/2000/svg'
VIEWS = {'TOP': ((1,0,0),(0,1,0)), 'FRONT': ((1,0,0),(0,0,1)),
         'RIGHT': ((0,1,0),(0,0,1)),
         'ISO': ((2**-.5,2**-.5,0),(-6**-.5,6**-.5,2/6**.5))}
DISPLAY_MODES = ('visible', 'hidden', 'wireframe')
SCALES = (10, 5, 2, 1, .5, .25, .2, .1, .05, .02, .01, .005)


def project(point, basis):
    return tuple(sum(a*b for a,b in zip(point, axis)) for axis in basis)


def normalize_view_offsets(offsets):
    if offsets is None:
        return {}
    if not isinstance(offsets, dict) or set(offsets)-set(VIEWS):
        raise ValueError('Invalid drawing view offsets')
    result = {}
    for view, offset in offsets.items():
        if not isinstance(offset,list) or len(offset)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>20 for v in offset):
            raise ValueError('Expected finite view offset in sheet inches')
        xy = [round(v,8) for v in offset]
        if any(xy):
            result[view] = xy
    return result


def normalize_view_alignment(layout):
    """Explicit third-angle links; None retains legacy independently moved views."""
    if layout is None:
        return None
    if (not isinstance(layout,dict) or set(layout)!={'base','breaks'}
            or layout['base'] not in ('TOP','FRONT','RIGHT')
            or not isinstance(layout['breaks'],list)
            or any(v not in ('TOP','RIGHT') for v in layout['breaks'])
            or len(set(layout['breaks']))!=len(layout['breaks'])):
        raise ValueError('Invalid orthographic view alignment')
    return {'base':layout['base'],'breaks':sorted(layout['breaks'])}


def validate_view_alignment(layout,frames):
    if layout is None:
        return
    for view,axis in (('TOP',0),('RIGHT',1)):
        if view not in layout['breaks']:
            if abs(frames[view]['origin'][axis]-frames['FRONT']['origin'][axis])>1e-5:
                raise ValueError('Third-angle view alignment must be maintained: '+view)
            if (view=='TOP' and frames[view]['center'][1]>=frames['FRONT']['center'][1]
                    or view=='RIGHT' and frames[view]['center'][0]<=frames['FRONT']['center'][0]):
                raise ValueError('Invalid third-angle projected view placement: '+view)


def normalize_auxiliary_views(items):
    if items is None:
        return []
    if not isinstance(items,list) or len(items)>2:
        raise ValueError('Up to two auxiliary views in the fourth drawing region')
    result=[]; occupied=set(); labels=set()
    for item in items:
        if not isinstance(item,dict) or set(item)!={'kind','label','slot','spec','scale'}:
            raise ValueError('Invalid auxiliary view')
        kind, label, slot, k = (item[v] for v in ('kind','label','slot','scale'))
        if kind not in ('section','detail') or label not in ('A','B','C','D') or label in labels or type(slot) is not int or slot not in (0,1) or slot in occupied:
            raise ValueError('Unique auxiliary labels and slots required')
        if type(k) not in (int,float) or not math.isfinite(k) or not 0<k<=100:
            raise ValueError('Invalid auxiliary scale')
        spec=(validate_section if kind=='section' else validate_detail)(item['spec'])
        if spec is None or (kind=='detail' and spec['scale']!=k):
            raise ValueError('Invalid auxiliary specification or scale mismatch')
        labels.add(label);occupied.add(slot)
        result.append(dict(kind=kind,label=label,slot=slot,spec=spec,scale=k))
    return sorted(result,key=lambda a:a['slot'])


def render_sheet(model, posed_shapes, prior_items=None, scale=None, title='Assembly', revision='', sheet='A', title_block=None, dimensions=None, annotations=None, display_mode='visible', section=None, detail=None, break_view=None, hole_dimensions=None, hole_locations=None, point_dimensions=None, view_offsets=None, balloon_positions=None, auxiliary_views=None, drawing_sketch=None, diagnose_points=None, diagnose_hole_specs=None, view_alignment=None):
    if scale is not None and (type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0):
        raise ValueError('Drawing scale must be a finite positive number or automatic')
    section = validate_section(section)
    detail = validate_detail(detail)
    break_view = validate_break(break_view)
    auxiliary_views = normalize_auxiliary_views(auxiliary_views)
    if auxiliary_views and any(v is not None for v in (section,detail,break_view)):
        raise ValueError('Remove legacy auxiliary view before using multiple auxiliary views')
    view_offsets = normalize_view_offsets(view_offsets)
    view_alignment = normalize_view_alignment(view_alignment)
    if view_offsets and any(v is not None for v in (section, detail, break_view)):
        raise ValueError('Reset view positions before creating section, detail or break views')
    if sum(v is not None for v in (section, detail, break_view)) > 1:
        raise ValueError('Section, detail and break share the fourth view slot; choose one')
    if display_mode not in DISPLAY_MODES:
        raise ValueError('Unsupported drawing display mode')
    if sheet not in SIZES:
        raise ValueError('Unsupported ANSI sheet size')
    sw, sh = SIZES[sheet]
    is_assembly = any(f.get('type')=='component' and not f.get('suppressed') for f in model.get('features', []))
    bom = build_bom(model, posed_shapes, prior_items) if is_assembly else {'rows': [], 'anchors': [], 'item_ledger': {}}
    if not is_assembly and (set(posed_shapes) != {'part'} or prior_items):
        raise ValueError('Part drawings require a single rebuilt part and no BOM ledger')
    if len(bom['rows']) > 19 or len(bom['anchors']) > 20:
        raise ValueError('ANSI B preview supports 19 BOM rows and 20 occurrences; split the drawing')
    if display_mode == 'wireframe':
        curves = []
        for shape in posed_shapes.values():
            for edge in shape.Edges():
                if len(curves) >= 4000:
                    raise ValueError('Drawing edge budget exceeded')
                count = 1 if edge.geomType() == 'LINE' else 64
                points = [edge.positionAt(i/count).toTuple() for i in range(count+1)]
                if not all(math.isfinite(v) for p in points for v in p):
                    raise ValueError('Nonfinite drawing geometry')
                curves.append(points)
        if not curves:
            raise ValueError('No drawing edges')
    # Physical sheet inches; footer space is reserved even when suppressed.
    split = sw * .70 if is_assembly else sw-.25
    leftw, rightw = (split-.9)*.65, (split-.9)*.35
    rowh = (sh-3.3)/2
    slots = {'TOP': (.45,.65,leftw,rowh), 'FRONT': (.45,.65+rowh+.55,leftw,rowh),
             'RIGHT': (.70+leftw,.65+rowh+.55,rightw,rowh), 'ISO': (.70+leftw,.65,rightw,rowh)}
    projected = {}
    limit = math.inf
    views = dict(VIEWS)
    if section:
        views.pop('ISO')
        views['SECTION A-A'] = VIEWS[section['view']]
        slots['SECTION A-A'] = slots.pop('ISO')
        offset_mm = section['offset_in'] * 25.4 * CUTS[section['view']][2]
        section_paths, section_faces = section_geometry(posed_shapes.values(), views['SECTION A-A'], offset_mm)
    if detail or break_view or auxiliary_views:
        views.pop('ISO')
    for name,basis in views.items():
        if name == 'SECTION A-A':
            visible, hidden = section_paths['visible'], section_paths['hidden']
        elif display_mode == 'wireframe':
            visible = [[project(p,basis) for p in line] for line in curves]
            hidden = []
        else:
            paths = project_edges(posed_shapes.values(), basis)
            visible, hidden = paths['visible'], paths['hidden']
        # Use the same bounds in both HLR modes, preserving scale and placement.
        pts = [p for line in visible + hidden for p in line]
        lo = tuple(min(p[i] for p in pts) for i in (0,1))
        hi = tuple(max(p[i] for p in pts) for i in (0,1))
        x,y,w,h = slots[name]
        limit = min(limit, (w-.4)*25.4/max(hi[0]-lo[0],1e-9),
                    (h-.7)*25.4/max(hi[1]-lo[1],1e-9))
        projected[name] = (visible,hidden,lo,hi)
    if scale is None:
        scale = next((s for s in SCALES if s <= limit), None)
    if scale is None or not math.isfinite(scale) or scale <= 0 or scale > limit:
        raise ValueError('Requested scale does not fit ANSI '+sheet)
    ET.register_namespace('', NS)
    root = ET.Element('{'+NS+'}svg', width=f'{sw:g}in', height=f'{sh:g}in', viewBox=f'0 0 {sw:g} {sh:g}')
    def el(tag, **attrs):
        return ET.SubElement(root,'{'+NS+'}'+tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def text(x,y,value,size=.13,**attrs):
        el('text',x=x,y=y,font_size=size,font_family='monospace',**attrs).text=str(value)
    def line(x1,y1,x2,y2,**attrs):
        el('line',x1=x1,y1=y1,x2=x2,y2=y2,stroke='black',stroke_width=.012,**attrs)
    el('rect',x=0,y=0,width=sw,height=sh,fill='white')
    el('rect',x=.25,y=.25,width=sw-.5,height=sh-.5,fill='none',stroke='black',stroke_width=.02)
    transforms = {}
    view_frames = {}
    for name,(visible,hidden,lo,hi) in projected.items():
        x,y,w,h = slots[name]
        dx,dy = view_offsets.get(name,(0,0))
        if abs(dx)+(hi[0]-lo[0])*scale/50.8 > w/2-.2+1e-8 or abs(dy)+(hi[1]-lo[1])*scale/50.8 > h/2-.35+1e-8:
            raise ValueError('View geometry must remain within its assigned drawing region: '+name)
        cx,cy = x+w/2+dx,y+h/2+dy
        mx,my = (lo[0]+hi[0])/2,(lo[1]+hi[1])/2
        def xy(p,cx=cx,cy=cy,mx=mx,my=my):
            return (cx+(p[0]-mx)*scale/25.4,cy-(p[1]-my)*scale/25.4)
        transforms[name] = xy
        if name in ('TOP','FRONT','RIGHT'):
            view_frames[name] = {'origin':list(xy((0,0))), 'center':[cx,cy], 'scale':scale, 'region':[x,y,w,h],
                                 'min_in':[v/25.4 for v in lo], 'max_in':[v/25.4 for v in hi]}
        text(x,y-.12,name,data_view_handle=name)
        is_section = name == 'SECTION A-A'
        if is_section:
            for stroke in hatch_faces(section_faces, views[name], offset_mm, HATCH_PITCH_IN*25.4/scale):
                a,b = map(xy,stroke)
                el('line',x1=a[0],y1=a[1],x2=b[0],y2=b[1],stroke='black',stroke_width=.005,data_section_hatch='A-A')
        groups = [('wireframe' if display_mode == 'wireframe' and not is_section else 'visible', visible)]
        if display_mode == 'hidden' and not is_section:
            groups.insert(0, ('hidden', hidden))
        for kind, curves2d in groups:
            for curve in curves2d:
                style = {'stroke_dasharray': '.09 .045'} if kind == 'hidden' else {}
                el('polyline',points=' '.join(f'{a:.6f},{b:.6f}' for a,b in map(xy,curve)),
                   fill='none',stroke='black',stroke_width=.008 if kind == 'hidden' else .012,
                   data_view=name,data_edge=kind,**style)
        if name not in ('ISO', 'SECTION A-A'):
            text(x,y+h+.12,f'{(hi[0]-lo[0])/25.4:.3f} x {(hi[1]-lo[1])/25.4:.3f} in (REF)')
    validate_view_alignment(view_alignment,view_frames)
    if section:
        cutting_plane(el, text, section, projected, transforms)
    if detail:
        draw_detail(el, text, detail, projected, transforms, slots, scale, display_mode)
    if break_view:
        draw_break(el, text, break_view, projected, slots, display_mode)
    if auxiliary_views:
        ax,ay,aw,ah = slots['ISO']
        # Keep two nonoverlapping independently assigned cells; no scale guessing.
        gap=.24
        cellh=(ah-gap)/2
        for item in auxiliary_views:
            label,kind,spec,k = (item[v] for v in ('label','kind','spec','scale'))
            region=(ax,ay+item['slot']*(cellh+gap),aw,cellh)
            if kind=='detail':
                draw_detail(el,text,spec,projected,transforms,{**slots,'ISO':region},scale,display_mode,label)
                continue
            basis=VIEWS[spec['view']]
            offset=spec['offset_in']*25.4*CUTS[spec['view']][2]
            paths,faces=section_geometry(posed_shapes.values(),basis,offset)
            points=[p for path in paths['visible']+paths['hidden'] for p in path]
            if not points:
                raise ValueError('Empty auxiliary section')
            lo=[min(p[i] for p in points) for i in (0,1)]
            hi=[max(p[i] for p in points) for i in (0,1)]
            x,y,w,h=region
            if (hi[0]-lo[0])*k/25.4>w-.20 or (hi[1]-lo[1])*k/25.4>h-.30:
                raise ValueError('Auxiliary section scale does not fit its slot')
            def xy(p):
                return (x+w/2+(p[0]-(lo[0]+hi[0])/2)*k/25.4,
                        y+h/2-(p[1]-(lo[1]+hi[1])/2)*k/25.4)
            name='SECTION '+label+'-'+label
            text(x,y-.12,f'{name} ({k:g}:1)',.13,data_auxiliary_label=label)
            for stroke in hatch_faces(faces,basis,offset,HATCH_PITCH_IN*25.4/k):
                a,b=map(xy,stroke)
                el('line',x1=a[0],y1=a[1],x2=b[0],y2=b[1],stroke='black',stroke_width=.005,data_section_hatch=label+'-'+label)
            for curve in paths['visible']:
                el('polyline',points=' '.join(f'{a:.6f},{b:.6f}' for a,b in map(xy,curve)),
                   fill='none',stroke='black',stroke_width=.012,data_view=name,data_edge='visible')
            cutting_plane(el,text,spec,projected,transforms,label)
    native_rims={}
    hole_snaps=snap_targets(model,posed_shapes,projected,transforms,scale,display_mode,native_rims)
    native_points=native_circle_points(projected,native_rims)
    for view,items in native_slot_points(model,posed_shapes,projected,display_mode).items():
        native_points.setdefault(view,{}).update(items)
    prism_points=native_prism_edges(model,posed_shapes,projected,display_mode)
    drawing_sketch=[] if drawing_sketch is None else drawing_sketch
    sketch=render_sketch(root,drawing_sketch,projected,transforms,slots,display_mode)
    resolved_dims = render_dimensions(root, posed_shapes, dimensions if dimensions is not None else [], transforms, slots)
    resolved_dims += render_holes(root,model,posed_shapes,hole_dimensions if hole_dimensions is not None else [],
                                  projected,transforms,slots,scale,{d['id'] for d in resolved_dims})
    resolved_dims += render_locations(root,model,posed_shapes,hole_locations if hole_locations is not None else [],
                                      projected,transforms,slots,{d['id'] for d in resolved_dims})
    hole_issues=diagnose_holes(model,posed_shapes,projected,transforms,slots,scale,hole_snaps,diagnose_hole_specs) if diagnose_hole_specs is not None else []
    point_issues=diagnose_point_references(diagnose_points,projected,display_mode,sketch,native_points,prism_points) if diagnose_points is not None else []
    resolved_dims += render_points(root,point_dimensions if point_dimensions is not None else [],
                                   projected,transforms,slots,display_mode,{d['id'] for d in resolved_dims},sketch,native_points,prism_points)
    # Separate leader rail below front view. Anchors are real model vertices;
    # occlusion and leader crossing are not solved by this preview.
    anchors = sorted(bom['anchors'],key=lambda a:(a['point_mm'][0],a['component_id']))
    # Explicit positions are keyed by occurrence, not by grouped item number.
    # Validate before rendering; stale references cannot silently reattach.
    balloon_positions = {} if balloon_positions is None else balloon_positions
    active_ids = {a['component_id'] for a in anchors}
    if not isinstance(balloon_positions,dict) or set(balloon_positions)-active_ids:
        raise ValueError('Invalid or stale BOM balloon position')
    custom = {}
    for fid, point in balloon_positions.items():
        if not isinstance(point,list) or len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in point):
            raise ValueError('Expected finite BOM balloon center in sheet inches')
        bx,by = point
        if not (.40<=bx<=split-.16 and .40<=by<=sh-1.66):
            raise ValueError('BOM balloon outside drawing area')
        custom[fid] = [round(bx,8),round(by,8)]
    centers={a['component_id']:custom.get(a['component_id'],[.45+(i+.5)*(split-.65)/len(anchors),sh-1.8])
             for i,a in enumerate(anchors)}
    for fid in custom:
        if any(other!=fid and math.dist(centers[fid],point)<.30 for other,point in centers.items()):
            raise ValueError('BOM balloon overlaps another balloon')
    for a in anchors:
        fid=a['component_id']
        px,py = transforms['FRONT'](project(a['point_mm'],VIEWS['FRONT']))
        bx,by = centers[fid]
        distance=math.hypot(px-bx,py-by)
        if distance<=.14:
            raise ValueError('BOM balloon covers its leader anchor')
        # Connect to the circle boundary along the actual leader direction.
        ex,ey=bx+.14*(px-bx)/distance,by+.14*(py-by)/distance
        line(px,py,ex,ey,data_component=fid,data_bom_leader=fid)
        el('circle',cx=bx,cy=by,r=.14,fill='white',stroke='black',stroke_width=.012,data_bom_balloon=fid,data_component=fid)
        text(bx,by+.045,a['item'],.12,text_anchor='middle',data_bom_label=fid,data_component=fid)
    if is_assembly:
        text(split+.12,.55,'PARTS LIST',.15)
        text(split+.12,.80,'ITEM  PART / DESCRIPTION  QTY',.10)
        row_step = min(.30, (sh-2.8)/19)
        for i,row in enumerate(bom['rows']):
            label = (str(row['part_number'])+' '+str(row['description'])).strip()
            limit_chars = 21 if sheet == 'A' else 32
            if len(label)>limit_chars: label=label[:limit_chars-3]+'...'
            text(split+.12,1.04+i*row_step,f"{row['item']:>4}  {label:<{limit_chars}} {row['quantity']:>3}",.10)
        line(split,.4,split,sh-1.5)
        text(split+.12,sh-1.85,{'visible':'VISIBLE EDGES','hidden':'HIDDEN EDGES DASHED','wireframe':'WIREFRAME REFERENCE'}[display_mode],.10)
        text(split+.12,sh-1.65,'Balloon anchors: occlusion not checked',.08)
    else:
        text(.45,sh-1.65,{'visible':'VISIBLE EDGES','hidden':'HIDDEN EDGES DASHED','wireframe':'WIREFRAME REFERENCE - Occlusion not resolved'}[display_mode],.10)
    block = render_title_block(root, title_block if title_block is not None else
                               default_block(title,revision,scale,sheet),sw-.5,sh-.25,scale=scale,sheet=sheet)
    gdt = render_annotations(root, annotations if annotations is not None else [], sw, sh)
    return {'svg':ET.tostring(root,encoding='unicode'), 'csv':bom_csv(bom['rows']),
            'item_ledger':bom['item_ledger'], 'scale':scale, 'sheet':sheet, 'title_block':block,
            'snap_targets':hole_snaps,
            **({'hole_reference_issues':hole_issues} if diagnose_hole_specs is not None else {}),
            'point_targets':point_targets(projected,transforms,display_mode,sketch,native_points,prism_points),
            **({'point_reference_issues':point_issues} if diagnose_points is not None else {}),
            'dimensions':resolved_dims, 'annotations':gdt, 'display_mode':display_mode, 'section':section, 'detail':detail, 'break_view':break_view,
            'view_offsets':view_offsets, 'view_alignment':view_alignment, 'balloon_positions':custom, 'view_frames':view_frames, 'auxiliary_views':auxiliary_views, 'drawing_sketch':drawing_sketch,
            'projection':'sampled_wireframe_reference' if display_mode == 'wireframe' else 'brep_hidden_line'}


def assembly_sheet(model, prior_items=None, **options):
    from .kernel import rebuild
    from .motion import Assembly
    from .parameters import resolve
    resolved,_ = resolve(model)
    if any(f.get('type')=='component' and not f.get('suppressed') for f in resolved.get('features',[])):
        pose = Assembly(resolved,rebuild).pose()
    else:
        part = rebuild(resolved)
        if part is None:
            raise ValueError('Drawing requires a solid model')
        pose = {'part':part}
    return render_sheet(model,pose,prior_items,**options)
