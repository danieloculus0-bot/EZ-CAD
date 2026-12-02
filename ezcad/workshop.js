// Extended workspaces. No network or external assets.
const workshopTypes=['hole','linear_pattern','circular_pattern','mirror','sheet_metal','component'];
const labels={hole:'Hole',linear_pattern:'Linear pattern',circular_pattern:'Circular pattern',mirror:'Mirror',sheet_metal:'Sheet metal',component:'Component'};
const axisOptions=[['X','X'],['Y','Y'],['Z','Z']];
const oldStartFeature=startFeature,oldRenderForm=renderForm,oldFormValues=formValues,oldDrawSketch=drawSketch,oldDraw=draw;
const bar=document.createElement('div');bar.className='ribbon';bar.style.minHeight='76px';bar.innerHTML='<div class="group"><button class="tool" data-work="hole"><span class="glyph">◎</span>Hole</button><button class="tool" data-work="linear_pattern"><span class="glyph">▦</span>Linear pattern</button><button class="tool" data-work="circular_pattern"><span class="glyph">◉</span>Circular pattern</button><button class="tool" data-work="mirror"><span class="glyph">◧</span>Mirror</button><small>Feature tools</small></div><div class="group"><button class="tool" data-work="sheet_metal"><span class="glyph">∟</span>Sheet metal</button><button class="tool" id="add_component"><span class="glyph">⬡</span>Insert part</button><small>Fabrication / assembly</small></div><div class="group"><button class="tool" id="sheet_export"><span class="glyph">▤</span>A3 drawing</button><button class="tool" id="flat_export"><span class="glyph">▱</span>Flat DXF</button><small>Documentation</small></div><input id="component_file" type="file" accept=".EZpt,.ezcad,.json" hidden>';
document.querySelector('.main').before(bar);bar.querySelectorAll('[data-work]').forEach(b=>b.onclick=()=>startFeature(b.dataset.work));$('sheet_export').onclick=()=>output('SHEET_SVG');$('flat_export').onclick=()=>output('FLAT_DXF');$('add_component').onclick=()=>{if(model.features.some(f=>!['component','component_pattern'].includes(f.type)&&!f.suppressed)){status('Start a new document for assembly components',true);return}$('component_file').click()};$('component_file').onchange=async()=>{try{const file=$('component_file').files[0];if(!file)return;const doc=nativeDocument(JSON.parse(await file.text()));if(nativeKind(doc)!=='part')throw Error('Place a native part, not an assembly');draft={id:uid(),name:file.name,type:'component',document:doc,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0};mode='model';renderForm();draw()}catch(e){status(e.message,true)}finally{$('component_file').value=''}};
startFeature=function(type){if(!workshopTypes.includes(type))return oldStartFeature(type);const source=model.features.filter(f=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(f.type)&&!f.suppressed);if(['linear_pattern','circular_pattern','mirror'].includes(type)&&!source.length){status('Create a feature to pattern or mirror first',true);return}if(type==='hole'&&!mesh.properties){status('Create a solid before drilling',true);return}draft={id:uid(),type,name:labels[type]+' '+(model.features.filter(f=>f.type===type).length+1),source:source.find(f=>f.id===selected)?.id||source.at(-1)?.id,axis:type==='circular_pattern'?'Z':'X',count:3,spacing:15,angle:360,offset:0,x:0,y:0,plane:'XY',diameter:6,depth:10,hole_kind:'plain',head_diameter:10,head_depth:3,included_angle:90,pitch:1,major_diameter:8,thickness:2,radius:3,width:40,base:50,flange:20,k_factor:.4};if(type==='hole')draft.offset=mesh.hybrid?.cad_bounds?.[1][2]??mesh.vertices.reduce((z,p)=>Math.max(z,p[2]),-Infinity);mode='model';renderForm();draw()};
formValues=function(){oldFormValues();if(!draft)return;for(const k of ['diameter','depth','head_diameter','head_depth','included_angle','pitch','major_diameter','count','spacing','thickness','radius','width','base','flange','k_factor','tx','ty','tz','rx','ry','rz'])if($('f_'+k))draft[k]=readNumber('f_'+k);for(const k of ['source','axis','hole_kind'])if($('f_'+k))draft[k]=$('f_'+k).value;if($('f_constraints'))try{draft.constraints=JSON.parse($('f_constraints').value)}catch{draft.constraints=null}};
function numberFields(f,fields){return fields.map(([key,label])=>field(label,'f_'+key,f[key])).join('')}
function appendField(html){const a=$('form').querySelector('.actions');a.insertAdjacentHTML('beforebegin',html)}
renderForm=function(){if(!draft||!workshopTypes.includes(draft.type)){oldRenderForm();if(!draft)return;const f=draft;if(f.type==='sketch'&&f.kind==='polygon'){appendField(field('Constraints JSON · vertex index i','f_constraints',JSON.stringify(f.constraints||[]),'text')+'<p>Types: fixed (x,y), horizontal, vertical, length (value), parallel, perpendicular, equal (j). Edge i joins vertex i to i+1.</p>');$('f_constraints').oninput=formValues;const applyHandler=$('apply').onclick;$('apply').onclick=()=>{formValues();if(!Array.isArray(draft.constraints)){status('Constraints must be a valid JSON array',true);return}applyHandler()}}if(['fillet','chamfer','shell'].includes(f.type)){appendField('<p id="selection_hint">'+(f.type==='shell'?'Click a visible face to select opening.':'Click visible edges to select or deselect.')+'</p><button id="clear_refs">Clear picked geometry</button>');$('clear_refs').onclick=()=>{delete f.edge_refs;delete f.face_ref;renderForm();draw()};updateSelectionHint()}if(f.type==='path'){appendField('<button id="draw_path">Draw XZ path</button><p>First point at origin, second on local Z. Remaining clicks set XZ coordinates. Finish with Apply.</p>');$('draw_path').onclick=()=>{f.path=[[0,0,0]];mode='sketch';fit();renderForm();draw()}}return}const f=draft;let h='<h3>'+escape(f.name)+'</h3><p>Exact model parameters</p>';if(f.type==='hole'){h+=select('Hole type','f_hole_kind',[['plain','Drilled'],['counterbore','Counterbore'],['countersink','Countersink'],['tapped','Tapped (nominal drill)']],f.hole_kind)+select('Entry plane','f_plane',[['XY','XY'],['XZ','XZ'],['YZ','YZ']],f.plane)+numberFields(f,[['x','Center X'],['y','Center Y'],['offset','Entry plane offset'],['diameter','Drill diameter'],['depth','Depth'],['head_diameter','Head diameter'],['head_depth','Counterbore depth'],['included_angle','Countersink included angle'],['major_diameter','Thread major diameter'],['pitch','Thread pitch']])+'<p>Drill points along negative plane normal. Tapped mode stores thread dimensions; no physical helix.</p>'}else if(['linear_pattern','circular_pattern','mirror'].includes(f.type)){h+=select('Source feature','f_source',model.features.filter(x=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(x.type)&&!x.suppressed&&x.id!==f.id).map(x=>[x.id,x.name]),f.source)+select('Global axis / mirror normal','f_axis',axisOptions,f.axis)+numberFields(f,f.type==='mirror'?[['offset','Mirror plane offset']]:[['count','Total instances'],[f.type==='linear_pattern'?'spacing':'angle',f.type==='linear_pattern'?'Spacing':'Total angle (degrees)']])+'<p>Repeats the source feature and its original join or cut operation.</p>'}else if(f.type==='sheet_metal'){h+=numberFields(f,[['thickness','Thickness'],['radius','Inside bend radius'],['width','Width'],['base','Base tangent length'],['flange','Flange tangent length'],['k_factor','K factor']])+'<p>Single 90° bend. Flat DXF uses bend allowance, not outer dimensions.</p>'}else{h+=numberFields(f,[['tx','Translate X'],['ty','Translate Y'],['tz','Translate Z'],['rx','Rotate X (°)'],['ry','Rotate Y (°)'],['rz','Rotate Z (°)']])+'<p>Fixed component placement. Imported part history is embedded in the document.</p>'}$('form').innerHTML=h+'<div class="actions"><button class="primary" id="apply">Apply feature</button><button id="cancel">Cancel</button></div>';$('form').querySelectorAll('input,select').forEach(el=>el.oninput=formValues);$('apply').onclick=()=>{formValues();apply(copy(draft))};$('cancel').onclick=cancel};
function updateSelectionHint(){if($('selection_hint')&&draft){if(draft.edge_refs?.length)$('selection_hint').textContent=draft.edge_refs.length+' edge(s) selected';else if(draft.face_ref)$('selection_hint').textContent='One face selected'}}
function bary(a,b,c,x,y){const den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(den)<1e-9)return -Infinity;const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/den,v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/den,w=1-u-v;return Math.min(u,v,w)>=-1e-6?u*a[2]+v*b[2]+w*c[2]:-Infinity}
function frontFace(x,y){let z=-Infinity,hit=null;for(const f of mesh.face_meshes||[]){const vs=f.vertices.map(v=>project(v));for(const t of f.triangles){const d=bary(...t.map(i=>vs[i]),x,y);if(d>z){z=d;hit=f}}}return {z,hit}}
function same(a,b){return JSON.stringify(a)===JSON.stringify(b)}
c.addEventListener('click',e=>{if(e.button!==0||mode!=='model'||!draft||!['fillet','chamfer','shell'].includes(draft.type))return;if(model.features.some(f=>f.id===draft.id)){status('Existing selection can be cleared; new picks require a new feature',true);return}const [x,y]=loc(e);if(draft.type==='shell'){const f=frontFace(x,y).hit;if(f)draft.face_ref=f.ref}else{let best=12,idx=-1;for(const [i,path] of mesh.edges.entries()){const pts=path.map(v=>project(v));for(let j=1;j<pts.length;j++){const a=pts[j-1],b=pts[j],dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy||1))),px=a[0]+t*dx,py=a[1]+t*dy,d=Math.hypot(x-px,y-py);if(d<best&&a[2]+t*(b[2]-a[2])>=frontFace(px,py).z-Math.max(.2,1/view.zoom)){best=d;idx=i}}}if(idx>=0){const r=mesh.edge_refs[idx];draft.edge_refs=draft.edge_refs||[];const i=draft.edge_refs.findIndex(a=>same(a,r));if(i>=0)draft.edge_refs.splice(i,1);else draft.edge_refs.push(r)}}updateSelectionHint();draw()});
draw=function(){oldDraw();if(!draft||mode!=='model')return;if(draft.edge_refs)for(const [i,r] of (mesh.edge_refs||[]).entries())if(draft.edge_refs.some(s=>same(s,r))){const p=mesh.edges[i].map(v=>project(v));for(let j=1;j<p.length;j++)line(p[j-1],p[j],'#bcf36b',3)}if(draft.face_ref){const f=(mesh.face_meshes||[]).find(a=>same(a.ref,draft.face_ref));if(f){ctx.fillStyle='#bcf36b55';for(const t of f.triangles){ctx.beginPath();t.forEach((i,j)=>{const p=project(f.vertices[i]);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.fill()}}}};
drawSketch=function(){if(draft?.type!=='path')return oldDrawSketch();const f=draft;draft=null;oldDrawSketch();draft=f;const ps=(f.path||[]).map(v=>sketchProject([v[0],v[2]]));for(let i=1;i<ps.length;i++)line(ps[i-1],ps[i],'#bcf36b',2);for(const p of ps){ctx.fillStyle='#bcf36b';ctx.beginPath();ctx.arc(p[0],p[1],3,0,2*Math.PI);ctx.fill()}};
c.addEventListener('pointerdown',e=>{if(e.button!==0||keyMode||mode!=='sketch'||draft?.type!=='path')return;e.stopImmediatePropagation();c.focus();const p=sketchUnproject(...loc(e));draft.path.push([draft.path.length===1?0:p[0],0,p[1]]);renderForm();draw()},true);
output=async function(fmt,v='iso'){try{status('Exporting '+fmt+'…');const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model,format:fmt,sketch:selectedSketch()?.id,view:v})});if(!r.ok)throw Error((await r.json()).error);download(await r.blob(),fmt==='FLAT_DXF'?'flat-pattern.dxf':fmt==='SHEET_SVG'?'drawing-a3.svg':'part.'+fmt.toLowerCase());status(fmt+' exported')}catch(e){status(e.message,true)}};
renderForm();draw();

// Explicit sketch session and soft inference. Inferred geometry never adds permanent constraints.
const sketchGroup=document.createElement('div');sketchGroup.className='group';sketchGroup.innerHTML='<button class="tool" id="new_sketch" title="Start 2D Sketch (S)"><span class="glyph">▧</span>Start 2D Sketch</button><button class="tool" id="construction_line">Construction Line</button><button class="tool" id="project_geometry">Project Geometry</button><button class="tool" id="finish_sketch" disabled><span class="glyph">✓</span>Finish Sketch</button><button class="tool" id="cancel_sketch" disabled><span class="glyph">×</span>Cancel</button><small>Sketch session</small>';document.querySelector('.ribbon').prepend(sketchGroup);
const sketchCSS=document.createElement('style');sketchCSS.textContent='#new_sketch{min-width:105px;color:var(--accent);background:#263429;border:1px solid #4c6740;font-weight:650}#finish_sketch:not(:disabled){background:var(--accent);color:#182113;border-color:var(--accent);font-weight:650}#finish_sketch:not(:disabled) .glyph{color:#182113}.plane-choice{display:flex;flex-direction:column;gap:7px;margin:12px 0}.plane-choice button{text-align:left;padding:12px 10px}.plane-choice button b{color:var(--accent);display:inline-block;min-width:30px}.sketch-tool-grid{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:12px 0}';document.head.append(sketchCSS);
const sessionRender=renderForm,sessionStart=startSketch,sessionFeature=startFeature,sessionDraw=drawSketch,sessionEdit=edit,sessionUnproject=sketchUnproject;
let inferSketch=true,editDrag=null,snapHint='',isEditingProfile=false;
const sketchActive=()=>draft?.type==='sketch'||draft?.type==='sketch_setup';
function newSketchCommand(){if(draft){status('Finish or cancel the active command first',true);return}isEditingProfile=false;draft={id:uid(),name:'Sketch '+(model.features.filter(f=>f.type==='sketch').length+1),type:'sketch_setup',plane:'XY',offset:0};mode='model';points=[];renderForm();draw();status('Select an origin plane to start a sketch')}
function chooseSketchPlane(plane){const o=readNumber('new_plane_offset');if(!Number.isFinite(o)||Math.abs(o)>1e6){status('Invalid plane offset',true);return}draft={...draft,type:'sketch',kind:null,plane,offset:o,x:0,y:0,w:60,h:40,r:15,rotation:0,points:[]};mode='sketch';points=[];cursor=null;fit();renderForm();draw();status('Select a sketch tool')}
startSketch=function(kind){if(draft?.type==='sketch_setup'){status('Select a plane first',true);return}if(draft?.type==='sketch'&&draft.kind===kind)return;if(draft?.type==='sketch'&&draft.kind&&!confirm('Replace the current sketch profile?'))return;if(draft&&draft.type!=='sketch'){status('Finish or cancel the active command first',true);return}const existing=draft?.type==='sketch'?{id:draft.id,name:draft.name,plane:draft.plane,offset:draft.offset,reference:draft.reference}:null;isEditingProfile=false;sessionStart(kind);if(existing){Object.assign(draft,existing);renderForm();draw()}};
startFeature=function(type){if(sketchActive()){status('Finish Sketch before creating a feature',true);return}return sessionFeature(type)};
edit=function(f){isEditingProfile=f.type==='sketch';sessionEdit(f);renderForm();draw()};
renderForm=function(){const active=sketchActive();$('new_sketch').classList.toggle('active',active);$('finish_sketch').disabled=!(draft?.type==='sketch'&&draft.kind);$('cancel_sketch').disabled=!active;
if(draft?.type==='sketch_setup'){$('vlabel').textContent='SELECT SKETCH PLANE';$('hint').textContent='Choose an origin plane in Properties';$('form').innerHTML='<h3>Start 2D Sketch</h3><p>Choose an origin plane. Offset creates a parallel construction plane.</p>'+field('Plane offset (mm)','new_plane_offset',draft.offset)+'<div class="plane-choice"><button data-plane="XY"><b>XY</b> Top</button><button data-plane="XZ"><b>XZ</b> Front</button><button data-plane="YZ"><b>YZ</b> Right</button></div><button id="cancel">Cancel</button>';$('form').querySelectorAll('[data-plane]').forEach(b=>b.onclick=()=>chooseSketchPlane(b.dataset.plane));$('cancel').onclick=cancel;return}
if(draft?.type==='sketch'&&!draft.kind){$('vlabel').textContent='SKETCH SPACE · '+draft.plane;$('hint').textContent='Choose a profile tool from the ribbon or Properties';$('form').innerHTML='<h3>'+escape(draft.name)+'</h3><p>'+escape(draft.plane)+' plane · offset '+lengthText(draft.offset)+' '+displayUnit()+'. Choose the geometry to create.</p><div class="sketch-tool-grid">'+[['rectangle','Rectangle'],['circle','Circle'],['polygon','Polyline'],['ellipse','Ellipse'],['slot','Slot']].map(([k,l])=>'<button data-profile="'+k+'">'+l+'</button>').join('')+'</div><button id="cancel">Cancel Sketch</button>';$('form').querySelectorAll('[data-profile]').forEach(b=>b.onclick=()=>startSketch(b.dataset.profile));$('cancel').onclick=cancel;return}
sessionRender();if($('start'))$('start').onclick=newSketchCommand;if(draft?.type==='sketch'&&draft.kind){$('form').insertAdjacentHTML('afterbegin','<p style="color:var(--accent);margin-top:0">2D SKETCH ACTIVE</p>');$('apply').textContent='Finish Sketch';const a=$('form').querySelector('.actions');const hint=isEditingProfile?'Drag a vertex or resize handle. Explicit polygon constraints remain enforced on regeneration.':'Near-horizontal and vertical polyline segments snap without locking. Closed profiles can extrude without fully constraining them.';a.insertAdjacentHTML('beforebegin','<label style="display:flex;gap:7px;align-items:center;color:var(--muted);margin:10px 0"><input type="checkbox" id="soft_infer" '+(inferSketch?'checked':'')+'> Auto infer H/V and closure</label><p>'+hint+'</p>');$('soft_infer').onchange=e=>{inferSketch=e.target.checked;snapHint='';draw()}}};
function inferPoint(p,anchor,tolerance){if(!anchor)return {p,kind:''};const dx=Math.abs(p[0]-anchor[0]),dy=Math.abs(p[1]-anchor[1]);if(dy<=tolerance&&dy<=dx)return {p:[p[0],anchor[1]],kind:'Horizontal'};if(dx<=tolerance)return {p:[anchor[0],p[1]],kind:'Vertical'};return {p,kind:''}}
sketchUnproject=function(x,y){const p=sessionUnproject(x,y);snapHint='';if(!inferSketch||draft?.kind!=='polygon'||isEditingProfile||!points.length)return p;const tolerance=8/view.zoom;const first=points[0];if(points.length>=3&&Math.hypot(p[0]-first[0],p[1]-first[1])<=tolerance){snapHint='Close profile';return first.slice()}const r=inferPoint(p,points.at(-1),tolerance);snapHint=r.kind;return r.p};
function profileHandles(){if(!draft||!draft.kind)return [];const s=draft;if(s.kind==='polygon')return [...(s.points||[]).map((p,i)=>({p,i,kind:'vertex'})),...(s.holes||[]).flatMap((h,j)=>h.map((p,i)=>({p,i,j,kind:'hole_vertex'})))];if(s.kind==='circle')return [{p:[s.x,s.y],kind:'center'},{p:[s.x+s.r,s.y],kind:'radius'}];const a=(s.rotation||0)*Math.PI/180;return [{p:[s.x,s.y],kind:'center'},{p:[s.x+s.w/2*Math.cos(a)-s.h/2*Math.sin(a),s.y+s.w/2*Math.sin(a)+s.h/2*Math.cos(a)],kind:'corner'}]}
drawSketch=function(){if(draft?.type==='sketch'&&!draft.kind){const hold=draft;draft=null;sessionDraw();draft=hold;return}sessionDraw();if(draft?.type!=='sketch'||!draft.kind)return;if(isEditingProfile){for(const h of profileHandles()){const p=sketchProject(h.p);ctx.fillStyle='#bcf36b';ctx.fillRect(p[0]-4,p[1]-4,8,8)}}if(snapHint&&cursor&&!isEditingProfile){const p=sketchProject(cursor);ctx.fillStyle='#bcf36b';ctx.font='12px Segoe UI';ctx.fillText(snapHint,p[0]+12,p[1]+16)}};
c.addEventListener('pointerdown',e=>{if(e.button!==0||keyMode||mode!=='sketch'||draft?.type!=='sketch')return;if(handleAlignmentPick(e))return;if(!draft.kind){e.stopImmediatePropagation();status('Select a profile tool first',true);return}const [x,y]=loc(e);if(isEditingProfile){const hit=profileHandles().find(h=>{const p=sketchProject(h.p);return Math.hypot(x-p[0],y-p[1])<=12});e.stopImmediatePropagation();if(hit){editDrag=hit;c.setPointerCapture(e.pointerId)}return}if(draft.kind==='polygon'&&inferSketch&&points.length>=3){const p=sketchUnproject(x,y),f=points[0];if(p[0]===f[0]&&p[1]===f[1]){e.stopImmediatePropagation();draft.points=copy(points);points=[];snapHint='';renderForm();draw();status('Closed profile · ready to finish')}}},true);
c.addEventListener('pointermove',e=>{if(!editDrag||!draft||mode!=='sketch')return;e.stopImmediatePropagation();const p=sessionUnproject(...loc(e)),s=draft;if(editDrag.kind==='vertex'){s.points[editDrag.i]=p;if(s.curve_loops)s.curve_loops[0]=null}else if(editDrag.kind==='hole_vertex'){s.holes[editDrag.j][editDrag.i]=p;if(s.curve_loops)s.curve_loops[editDrag.j+1]=null}else if(editDrag.kind==='center'){s.x=p[0];s.y=p[1]}else if(editDrag.kind==='radius')s.r=Math.max(.01,Math.hypot(p[0]-s.x,p[1]-s.y));else{const a=-(s.rotation||0)*Math.PI/180,dx=p[0]-s.x,dy=p[1]-s.y;s.w=Math.max(.01,2*Math.abs(dx*Math.cos(a)-dy*Math.sin(a)));s.h=Math.max(.01,2*Math.abs(dx*Math.sin(a)+dy*Math.cos(a)))}draw()},true);
function stopProfileDrag(){if(!editDrag)return;editDrag=null;renderForm();draw();if(draft?.constraints?.length)solveDraftRelations(draft,draft.constraints)}c.addEventListener('pointerup',stopProfileDrag,true);c.addEventListener('pointercancel',stopProfileDrag,true);
$('new_sketch').onclick=newSketchCommand;$('finish_sketch').onclick=()=>{if(draft?.type==='sketch'&&draft.kind&&$('apply'))$('apply').click()};$('cancel_sketch').onclick=()=>{if(sketchActive())cancel()};
window.addEventListener('keydown',e=>{if(e.ctrlKey||e.altKey||e.metaKey||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;if(e.key.toLowerCase()==='s'&&!e.repeat){e.preventDefault();newSketchCommand()}});renderForm();draw();

// Motion-driven assembly workbench. Preview is transient; Apply commits a pose.
const motionBaseRender=renderForm;
let motionSession=null;
function closeMotion(){const m=motionSession;if(!m)return;motionSession=null;m.play=false;m.serial++;if(model===m.original)showMesh(m.originalMesh)}
renderForm=function(){closeMotion();motionBaseRender();if(draft?.type!=='component')return;const f=draft,j=f.joint||{kind:'fixed',axis:[0,0,1],pivot:[0,0,0],min:-180,max:180,value:0};const ix=model.features.findIndex(x=>x.id===f.id);const earlier=model.features.slice(0,ix<0?model.features.length:ix).filter(x=>x.type==='component'&&!x.suppressed);const html='<h3 style="margin-top:18px">Assembly joint</h3>'+select('Parent component','joint_parent',[['','World / grounded'],...earlier.map(x=>[x.id,x.name])],f.parent||'')+select('Joint type','joint_kind',[['fixed','Rigid'],['revolute','Revolute (deg)'],['slider','Slider (mm)']],j.kind)+field('Parent-local axis XYZ','joint_axis',JSON.stringify(j.axis),'text')+field('Parent-local pivot XYZ (mm)','joint_pivot',JSON.stringify(j.pivot),'text')+field('Minimum','joint_min',j.min)+field('Maximum','joint_max',j.max)+field('Driven position','joint_value',j.value)+'<p>Component placement is its zero pose relative to the parent. A moving joint requires a parent.</p>';const a=$('form').querySelector('.actions');a.insertAdjacentHTML('beforebegin',html);const previous=$('apply').onclick;$('apply').onclick=()=>{try{const kind=$('joint_kind').value;f.parent=$('joint_parent').value||null;f.joint={kind,axis:JSON.parse($('joint_axis').value),pivot:JSON.parse($('joint_pivot').value),min:readNumber('joint_min'),max:readNumber('joint_max'),value:kind==='fixed'?0:readNumber('joint_value')};previous()}catch(e){status(e.message,true)}}};
const driveButton=document.createElement('button');driveButton.className='tool';driveButton.id='drive_joint';driveButton.innerHTML='<span class="glyph">⏵</span>Drive joint';$('add_component').after(driveButton);const patternButton=document.createElement('button');patternButton.className='tool';patternButton.id='component_pattern';patternButton.textContent='Pattern Component';driveButton.after(patternButton);patternButton.onclick=startComponentPattern;driveButton.onclick=openMotion;
function openMotion(){if(draft){status('Finish or cancel the current feature first',true);return}closeMotion();const parts=model.features.filter(f=>f.type==='component'&&!f.suppressed&&['revolute','slider'].includes(f.joint?.kind)&&!f.joint.coupling);if(!parts.length){status('Define a revolute or slider joint on a component first',true);return}const m={original:model,originalMesh:mesh,driver:parts.find(f=>f.id===selected)||parts[0],serial:0,play:false};motionSession=m;renderMotionPanel(m,parts)}
function renderMotionPanel(m,parts){const j=m.driver.joint,unit=j.kind==='revolute'?'°':' mm';$('form').innerHTML='<h3>Drive assembly joint</h3><p>Rigid-body motion · transient preview</p>'+select('Moving component','motion_driver',parts.map(f=>[f.id,f.name]),m.driver.id)+field('Range start','motion_start',j.min)+field('Range end','motion_end',j.max)+field('Scan samples','motion_samples',21)+'<label for="motion_value">Position <b id="motion_label">'+fmt(j.value)+unit+'</b></label><input id="motion_value" type="range" min="'+j.min+'" max="'+j.max+'" step="any" value="'+j.value+'" style="width:100%;margin:10px 0;accent-color:var(--accent)"><div class="actions"><button id="motion_play">Play</button><button id="motion_scan">Check range</button></div><div class="actions"><button class="primary" id="motion_apply">Apply pose</button><button id="motion_close">Close</button></div><p id="motion_result">No range scan yet.</p><p>Range scans detect positive-volume intersections at discrete samples, not continuous collision-free travel.</p>';
$('motion_driver').onchange=()=>{m.play=false;m.serial++;m.driver=parts.find(f=>f.id===$('motion_driver').value);showMesh(m.originalMesh);renderMotionPanel(m,parts)};$('motion_value').oninput=()=>{m.play=false;$('motion_play').textContent='Play';previewMotion(m,readNumber('motion_value'))};$('motion_play').onclick=async()=>{if(m.play){m.play=false;$('motion_play').textContent='Play';return}const a=readNumber('motion_start'),b=readNumber('motion_end');if(!Number.isFinite(a)||!Number.isFinite(b)||Math.min(a,b)<j.min||Math.max(a,b)>j.max){status('Motion range must be within joint limits',true);return}m.play=true;$('motion_play').textContent='Stop';for(let i=0;i<=30&&m.play&&motionSession===m;i++){const q=a+(b-a)*i/30;$('motion_value').value=q;if(!await previewMotion(m,q))break;await new Promise(r=>setTimeout(r,35))}m.play=false;if(motionSession===m)$('motion_play').textContent='Play'};
$('motion_scan').onclick=async()=>{m.play=false;$('motion_play').textContent='Play';const serial=++m.serial;const out=$('motion_result');out.textContent='Checking exact intersections…';try{const r=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:'motion_scan',model:m.original,driver:m.driver.id,start:readNumber('motion_start'),end:readNumber('motion_end'),samples:readNumber('motion_samples')})});const data=await r.json();if(motionSession!==m||m.serial!==serial)return;if(!r.ok)throw Error(data.error);const bad=data.frames.filter(f=>f.interferences.length);out.textContent=bad.length?bad.length+' / '+data.frames.length+' sampled poses interfere. First at '+fmt(bad[0].value)+unit+'.':'No overlap detected at '+data.frames.length+' sampled poses.';out.style.color=bad.length?'#ff9d90':'var(--accent)'}catch(e){if(motionSession===m&&m.serial===serial)out.textContent=e.message}};
$('motion_apply').onclick=()=>{const next=motionDocument(m,readNumber('motion_value')),id=m.driver.id;closeMotion();commit(next,id)};$('motion_close').onclick=()=>{closeMotion();renderForm();status('Motion preview closed')};}
function motionDocument(m,q){const next=copy(m.original);next.features.find(f=>f.id===m.driver.id).joint.value=q;return next}
async function previewMotion(m,q){const serial=++m.serial;if(motionSession!==m||model!==m.original)return false;$('motion_label').textContent=fmt(q)+(m.driver.joint.kind==='revolute'?'°':' mm');try{const data=await build(motionDocument(m,q));if(motionSession!==m||m.serial!==serial||model!==m.original)return false;showMesh(data);status('Motion preview · pose not saved');return true}catch(e){if(motionSession===m&&m.serial===serial)status(e.message,true);return false}}
renderForm();draw();

// Simple parametric spur gear command.
const gearRender=renderForm;
const gearButton=document.createElement('button');gearButton.className='tool';gearButton.id='gear_generator';gearButton.innerHTML='<span class="glyph">⚙</span>Gear Generator';document.querySelector('[data-work="hole"]').before(gearButton);
gearButton.onclick=()=>{if(draft){status('Finish or cancel the active command first',true);return}if(model.features.some(f=>f.type==='component'&&!f.suppressed)){status('Generate a gear in its own part document first',true);return}draft={id:uid(),type:'gear',name:'Gear '+(model.features.filter(f=>f.type==='gear').length+1),teeth:24,pitch_system:'module',pitch_size:2,pressure_angle:20,width:8,bore:10,backlash:0};mode='model';renderForm();draw()};
renderForm=function(){gearRender();if(draft?.type!=='gear')return;const f=draft;$('form').innerHTML='<h3>⚙ Spur Gear Generator</h3><p>Choose a standard pitch and tooth count. Dimensions in mm except diametral pitch.</p>'+field('Number of teeth','g_teeth',f.teeth)+select('Pitch system','g_pitch_system',[['module','Metric module (mm)'],['dp','Diametral pitch (teeth/in)']],f.pitch_system)+field('Module / DP','g_pitch_size',f.pitch_size)+field('Face width (mm)','g_width',f.width)+field('Bore diameter (mm)','g_bore',f.bore)+'<details><summary>Advanced tooth settings</summary>'+field('Pressure angle (°)','g_pressure_angle',f.pressure_angle)+field('Tooth thickness reduction (mm)','g_backlash',f.backlash)+'</details><p id="gear_dims"></p><div class="actions"><button class="primary" id="apply">Generate gear</button><button id="cancel">Cancel</button></div><details><summary>Gear pair calculator</summary>'+field('Mating gear teeth','g_mate',48)+'<button id="gear_pair">Calculate pair</button><p id="gear_pair_result"></p></details><p>Spline-interpolated involute flanks; radial root transitions. Not cutter-generated root geometry.</p>';
function readGear(){for(const k of ['teeth','pitch_size','width','bore','pressure_angle','backlash'])f[k]=readNumber('g_'+k);f.pitch_system=$('g_pitch_system').value;const m=f.pitch_system==='dp'?25.4/f.pitch_size:f.pitch_size;const z=f.teeth;const risk=z<2/Math.sin(f.pressure_angle*Math.PI/180)**2;$('gear_dims').textContent=Number.isFinite(m)&&m>0?'Pitch Ø '+fmt(m*z)+' mm · Outside Ø '+fmt(m*(z+2))+' mm'+(risk?' · Undercut risk':''): 'Enter valid pitch'}
$('form').querySelectorAll('input,select').forEach(e=>e.oninput=readGear);$('apply').onclick=()=>{readGear();apply(copy(f))};$('cancel').onclick=cancel;$('gear_pair').onclick=async()=>{readGear();try{const r=await fetch('/api/gear',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gear:f,mate:{...f,teeth:readNumber('g_mate'),bore:0}})});const d=await r.json();if(!r.ok)throw Error(d.error);if(draft!==f)return;$('gear_pair_result').textContent='Center distance '+fmt(d.center_distance_mm)+' mm · driven / driver '+fmt(d.driven_deg_per_driver_deg)}catch(e){if(draft===f)$('gear_pair_result').textContent=e.message}};readGear()};
renderForm();draw();

// Joint couplings and analytical mechanism workbench.
const mechanismRender=renderForm;
renderForm=function(){mechanismRender();if(draft?.type!=='component')return;const f=draft,c=f.joint?.coupling||{},ix=model.features.findIndex(x=>x.id===f.id),sources=model.features.slice(0,ix<0?model.features.length:ix).filter(x=>x.type==='component'&&!x.suppressed&&x.joint?.kind==='revolute');const html='<h3 style="margin-top:15px">Mechanical coupling</h3>'+select('Coupling','c_kind',[['','Independent'],['gear','Gear pair'],['ratio','Rotary ratio'],['rack','Rack and pinion'],['screw','Lead screw']],c.kind||'')+select('Driver','c_source',[['','Select driver'],...sources.map(x=>[x.id,x.name])],c.source||'')+field('Driver teeth','c_driver_teeth',c.driver_teeth||24)+field('Driven teeth','c_driven_teeth',c.driven_teeth||48)+field('Pitch radius (mm)','c_pitch_radius',c.pitch_radius||10)+field('Lead (mm/rev)','c_lead',c.lead||4)+field('Rotary ratio','c_ratio',c.ratio??1)+select('Direction','c_sign',[['1','Normal'],['-1','Reverse']],String(c.sign??1))+field('Driven offset','c_offset',c.offset||0);$('form').querySelector('.actions').insertAdjacentHTML('beforebegin',html);function showCoupling(){const kind=$('c_kind').value;for(const [k,types] of Object.entries({source:['gear','ratio','rack','screw'],driver_teeth:['gear'],driven_teeth:['gear'],pitch_radius:['rack'],lead:['screw'],ratio:['ratio'],sign:['gear','ratio','rack','screw'],offset:['gear','ratio','rack','screw']}))$('c_'+k).closest('.field').hidden=!types.includes(kind)}$('c_kind').onchange=showCoupling;showCoupling();$('apply').onclick=()=>{try{formValues();const kind=$('joint_kind').value;f.parent=$('joint_parent').value||null;f.joint={kind,axis:JSON.parse($('joint_axis').value),pivot:JSON.parse($('joint_pivot').value),min:readNumber('joint_min'),max:readNumber('joint_max'),value:kind==='fixed'?0:readNumber('joint_value')};if($('c_kind').value){const c={kind:$('c_kind').value,source:$('c_source').value};for(const k of ['driver_teeth','driven_teeth','pitch_radius','lead','ratio','sign','offset'])c[k]=readNumber('c_'+k);f.joint.coupling=c}apply(copy(f))}catch(e){status(e.message,true)}}};
const mechButton=document.createElement('button');mechButton.className='tool';mechButton.id='mechanism_tools';mechButton.innerHTML='<span class="glyph">⌘</span>Mechanisms';$('drive_joint').after(mechButton);
mechButton.onclick=()=>{if(draft){status('Finish the current command first',true);return}closeMotion();const host=$('form');const movable=model.features.filter(f=>f.type==='component'&&!f.suppressed&&['slider','revolute'].includes(f.joint?.kind)&&!f.joint.coupling);const id=movable[0]?.id||'joint-id';const presets={fourbar:{ground:40,crank:10,coupler:40,rocker:10,angle:60,branch:1},inverse_kinematics:{tip:id,point:[0,0,0],target:[0,20,0],joints:[id],tolerance:.01},motion_sequence:{keyframes:[{time:0,joints:{[id]:0}},{time:1,joints:{[id]:10}}],samples_per_segment:5},swept_envelope:{component:id,poses:[{[id]:0},{[id]:10}],obstacles:[]}};host.innerHTML='<h3>Mechanism analysis</h3><p>Four-bar closure, position IK, synchronized keyframes and sampled swept volume.</p>'+select('Analysis','mech_op',[['fourbar','Four-bar linkage'],['inverse_kinematics','Inverse kinematics'],['motion_sequence','Motion sequence'],['swept_envelope','Swept envelope']],'fourbar')+'<label for="mech_params">Parameters · JSON</label><textarea id="mech_params" rows="10" style="width:100%;background:#101719;color:inherit;border:1px solid #394849;font:11px monospace"></textarea><div class="actions"><button class="primary" id="mech_run">Analyze</button><button id="mech_close">Close</button></div><pre id="mech_result" style="white-space:pre-wrap;overflow-wrap:anywhere;font:11px monospace"></pre>';function preset(){$('mech_params').value=JSON.stringify(presets[$('mech_op').value],null,2);$('mech_result').textContent=''}$('mech_op').onchange=preset;preset();$('mech_close').onclick=renderForm;$('mech_run').onclick=async()=>{const out=$('mech_result');try{out.textContent='Calculating…';const r=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:$('mech_op').value,model,parameters:JSON.parse($('mech_params').value)})});const d=await r.json();if(!r.ok)throw Error(d.error);out.textContent=JSON.stringify(d,null,2)}catch(e){out.textContent=e.message}}};
renderForm();draw();

// Task-oriented ribbon. Move existing buttons, preserving their original handlers and IDs.
(()=>{
const genGroup=document.createElement('div');genGroup.className='group';genGroup.innerHTML='<button class="tool" id="create_mold">Create Mold</button><button class="tool" id="cad_import">Import CAD</button><button class="tool" id="mesh_to_step">Convert Mesh to Solid</button><button class="tool" id="mesh_import">Import Mesh</button><button class="tool" id="mesh_base">Add Base</button><button class="tool" id="mesh_combine">Combine Mesh</button><button class="tool" id="insert_image">Insert Image</button><button class="tool" id="auto_sketch">Auto Sketch</button><button class="tool" id="pdf_to_cad">PDF to CAD</button><button class="tool" id="image_to_mesh">Image to Mesh</button><button class="tool" id="multi_view">Multi-View Reconstruction</button>';document.querySelector('.ribbon').append(genGroup);$('create_mold').onclick=createMold;$('cad_import').onclick=importCADPanel;$('mesh_to_step').onclick=convertMeshSolidPanel;$('mesh_import').onclick=importMeshPanel;$('mesh_base').onclick=addMeshBase;$('mesh_combine').onclick=combineMeshPanel;$('insert_image').onclick=insertSketchImage;$('auto_sketch').onclick=()=>generationPanel('trace');$('pdf_to_cad').onclick=()=>generationPanel('pdf');$('image_to_mesh').onclick=()=>generationPanel('photo');$('multi_view').onclick=multiViewPanel;
const smGroup=document.createElement('div');smGroup.className='group';smGroup.innerHTML='<button class="tool" id="sm_face">Face</button><button class="tool" id="sm_flange">Flange</button><button class="tool" id="sm_tab">Tab</button><button class="tool" id="sm_slot">Slot</button><button class="tool" id="sm_hole">Hole</button><button class="tool" id="sm_cut">Cut</button><button class="tool" id="sm_unfold">Unfold</button><button class="tool" id="sm_refold">Refold</button><button class="tool" id="sm_flat">Flat Pattern</button>';document.querySelector('.ribbon').append(smGroup);for(const key of ['face','flange','tab','slot','hole','cut'])$('sm_'+key).onclick=()=>startSheetFeature(key);$('sm_unfold').onclick=()=>sheetView(true);$('sm_refold').onclick=()=>sheetView(false);$('sm_flat').onclick=sheetPatternPanel;
const manufacturingGroup=document.createElement('div');manufacturingGroup.className='group';manufacturingGroup.innerHTML='<button class="tool" id="fair_workspace">Inspection Report</button><button class="tool" id="cam_workspace">Facing Preview</button>';document.querySelector('.ribbon').append(manufacturingGroup);$('fair_workspace').onclick=openFairWorkspace;$('cam_workspace').onclick=openCamWorkspace;
const specs=[
['#fair_workspace','Inspection Report','EZ FAIR','fair','Inspection','Review inspection requirements and generate a controlled Excel first article form.','drawing'],
['#cam_workspace','Facing Preview','EZ CAM','cam','Machining','Set stock, tool and datum; preview facing on the current solid.','path'],
['#sm_face','Face','Sheet metal base','fabricate','Create','Create a base panel with stock thickness, width and K factor.','sheetface'],
['#sm_flange','Flange','Straight bend','fabricate','Create','Append a straight flange to the end of the sheet with angle and inside radius.','bend'],
['#sm_tab','Tab','Panel edge tab','fabricate','Modify','Add a rectangular tab on a free panel edge.','sheettab'],
['#sm_slot','Slot','Rounded slot','fabricate','Modify','Cut a rounded slot through a selected planar panel.','slot'],
['#sm_hole','Hole','Sheet metal hole','fabricate','Modify','Cut a circular hole through a selected planar panel.','hole'],
['#sm_cut','Cut','Rectangular cutout','fabricate','Modify','Cut a rectangular opening in a selected planar panel.','sheetcut'],
['#sm_unfold','Unfold','Developed blank','fabricate','Flat Pattern','Display the neutral-axis flat blank with tabs and cutouts.','sheetunfold'],
['#sm_refold','Refold','Folded geometry','fabricate','Flat Pattern','Restore the formed solid without changing the feature tree.','bend'],
['#sm_flat','Flat Pattern','Bend allowance and DXF','fabricate','Flat Pattern','Inspect developed dimensions and bend table; export cut-only DXF or optional bend lines.','flat'],
['#create_mold','Create Mold','Negative cavity','generation','Mesh','Create an associative two-piece negative mold from a solid or closed mesh.','shell'],
['#cad_import','Import CAD','STEP / IGES / mesh','generation','Mesh','Import native solid or convert mesh to a validated solid.','meshbody'],
['#mesh_to_step','Convert Mesh to Solid','Faceted STEP','generation','Mesh','Convert a bounded closed mesh into editable faceted B-rep.','meshcombine'],
['#mesh_import','Import Mesh','GLB or STL','generation','Mesh','Import a mesh body into a parametric part.','meshbody'],
['#mesh_base','Add Base','Parametric solid','generation','Mesh','Create an editable circular or rectangular base below the mesh.','meshbase'],
['#mesh_combine','Combine Mesh','Mesh Boolean','generation','Mesh','Join or subtract the CAD solid and imported mesh.','meshcombine'],
['#insert_image','Insert Image','Image reference','sketch','Insert','Place an unmodified image on a sketch plane for manual tracing or Auto Sketch.','image'],
['#auto_sketch','Auto Sketch','Contour trace','generation','Generation','Place an image on a sketch plane and trace closed contours.','sketch'],
['#pdf_to_cad','PDF to CAD','Vector drawing','generation','Generation','Generate editable sketches and extrusion from selected PDF vector profiles.','sheet'],
['#multi_view','Multi-View Reconstruction','Photo set or video','generation','Generation','Reconstruct a shared 3D surface from overlapping photos or frames of a static subject.','multiview'],
['#image_to_mesh','Image to Mesh','Local reconstruction','generation','Generation','Export an exact photo reference or reconstruct an estimated mesh locally.','loft'],
['#construction_line','Construction Line','Reference only','sketch','Reference','Draw a construction line excluded from solid profiles.','path'],
['#project_geometry','Project Geometry','Associative reference','sketch','Reference','Project earlier sketch entities or native solid edges onto the active sketch.','sketch'],
['#new_sketch','Start 2D Sketch','Choose a plane','sketch','Draw','Start a 2D sketch on the top, front or right plane.','sketch'],
['#finish_sketch','Finish Sketch','Keep your profile','sketch','Draw','Save the closed sketch so it can become a solid.','check'],
['#cancel_sketch','Cancel Sketch','Discard changes','sketch','Draw','Exit the current sketch without applying the changes.','cross'],
['[data-tool="rectangle"]','Rectangle','Four straight sides','sketch','Draw','Click two opposite corners or enter width and height.','rect'],
['[data-tool="circle"]','Circle','Center and radius','sketch','Draw','Click a center, then set its radius.','circle'],
['[data-tool="polygon"]','Polyline','Polyline','sketch','Draw','Click corners in order and close the outline.','poly'],
['[data-tool="ellipse"]','Ellipse','Ellipse','sketch','Draw','Set width, height and rotation of an ellipse.','ellipse'],
['[data-tool="slot"]','Slot','Rounded ends','sketch','Draw','Draw a rounded slot using its total length and width.','slot'],
['[data-feature="path"]','3D Path','Sweep guide','sketch','Draw','Create a path for a profile to follow.','path'],
['[data-feature="extrude"]','Extrude','Extrude','solid','Create','Give a closed sketch thickness, or cut it into an existing solid.','extrude'],
['[data-feature="revolve"]','Revolve','Revolve','solid','Create','Rotate a sketch around its local Y axis to form a solid.','revolve'],
['[data-feature="sweep"]','Sweep','Sweep','solid','Create','Carry a closed sketch along a straight or curved path.','sweep'],
['[data-feature="loft"]','Loft','Loft','solid','Create','Connect two or more section sketches into one solid.','loft'],
['#gear_generator','Gear Generator','Spur gear generator','solid','Create','Generate gear teeth from tooth count, pitch, width and bore.','gear'],
['[data-work="hole"]','Hole','Hole wizard','modify','Modify','Cut a plain, counterbored, countersunk or nominal tapped hole.','hole'],
['[data-feature="fillet"]','Fillet','Fillet','modify','Modify','Round selected edges using a specified radius.','fillet'],
['[data-feature="chamfer"]','Chamfer','Chamfer','modify','Modify','Cut a straight bevel along selected edges.','chamfer'],
['[data-feature="shell"]','Shell','Shell','modify','Modify','Remove a face and leave walls of a chosen thickness.','shell'],
['[data-work="linear_pattern"]','Rectangular Pattern','Linear pattern','modify','Modify','Pattern a previous additive or cutting feature along one axis.','linear'],
['[data-work="circular_pattern"]','Circular Pattern','Circular pattern','modify','Modify','Copy a feature around an axis at angular intervals.','radial'],
['[data-work="mirror"]','Mirror','Reflect across plane','modify','Modify','Create a reflected copy of an additive or cutting feature.','mirror'],
['[data-work="sheet_metal"]','Contour Flange (Legacy)','Sheet metal','fabricate','Legacy','Create the original single 90-degree flange model. Use Face and Flange for new sheet metal documents.','bend'],
['#flat_export','Export Flat Pattern','Flat DXF','fabricate','Fabricate','Export the developed sheet metal blank with tabs and cutouts.','flat'],
['#component_pattern','Pattern Component','Rectangular / circular','assembly','Assemble','Pattern an existing component with associative occurrences.','linear'],
['#add_component','Place Component','Build an assembly','assembly','Assemble','Insert a saved native part into an empty or existing assembly.','assembly'],
['#drive_joint','Drive Joint','Drive motion','assembly','Assemble','Move an independent joint through its travel and check sampled interference.','motion'],
['#mechanism_tools','Mechanisms','Mechanisms','assembly','Assemble','Calculate linkages, inverse kinematics, sequences and sampled swept envelopes.','mechanism'],
['#drawing','Drawing View','2D drawing SVG','output','Drawings & files','Export a selected orthographic or isometric projection.','drawing'],
['#sheet_export','Drawing Sheet','A3 drawing','output','Drawings & files','Generate an A3 reference sheet with four views and overall dimensions.','sheet'],
['#export','Export','STEP / STL / DXF','output','Drawings & files','Choose a supported format to share a part or sketch.','export'],
['#undo','Undo','Previous change','view','View & history','Restore the previous successful document state.','undo'],
['#redo','Redo','Restore change','view','View & history','Restore the last undone document state.','redo'],
['#fit','Zoom All','Show entire part','view','View & history','Fit the entire model or current sketch into the viewport.','fit']
];
const icons={sketch:'M3 4h13v15H3z M8 15l9-9 3 3-9 9-4 1z',check:'M4 12l5 5L20 6',cross:'M6 6l12 12M18 6L6 18',rect:'M3 5h18v14H3z',circle:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M11 12h2',poly:'M3 18V8l8-5 10 7-4 9H3z M3 6v4M1 8h4',ellipse:'M12 5a10 7 0 1 0 0 14 10 7 0 0 0 0-14z',slot:'M7 6h10a6 6 0 0 1 0 12H7A6 6 0 0 1 7 6z',path:'M3 19C5 3 13 22 21 5M3 17v4M1 19h4',extrude:'M3 8l12-5 6 5-12 5z M3 8v10l6 3 12-5V8 M9 13v8',revolve:'M12 3v18 M12 7c-12 0-12 10 0 10s12-10 0-10 M17 5l3 3-4 1',sweep:'M3 18C3 7 12 5 20 5 M3 18l5 2 2-5-5-2z M17 2l4 3-4 3',loft:'M3 18l5-8 8 0 5 8z M8 10l2-7h4l2 7 M3 18l7-15M21 18L14 3',gear:'M10 2h4l1 3 3 1 3-1 2 4-2 2v2l2 2-2 4-3-1-3 1-1 3h-4l-1-3-3-1-3 1-2-4 2-2v-2L1 9l2-4 3 1 3-1z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',hole:'M3 7l12-4 6 4-12 5z M3 7v11l6 3 12-4V7 M9 12v9 M12 6a3 1.5 0 1 0 0 3 3 1.5 0 0 0 0-3z',fillet:'M3 3h10a8 8 0 0 1 8 8v10H3z M13 3v8h8',chamfer:'M3 3h11l7 7v11H3z M14 3v7h7',shell:'M3 7l9-4 9 4v12l-9 3-9-3z M3 7l9 4 9-4 M7 8l5-2 5 2-5 2z M12 11v11',linear:'M2 7h5v10H2z M10 7h5v10h-5z M18 7h5v10h-5z',radial:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 3v4M21 12h-4M12 21v-4M3 12h4',mirror:'M12 2v20 M3 5l6 7-6 7z M21 5l-6 7 6 7z',bend:'M3 5v12q0 4 4 4h14v-4H8q-1 0-1-1V5z',flat:'M3 5h18v14H3z M12 5v3m0 2v3m0 2v4',assembly:'M2 4h9v9H2z M13 11h9v9h-9z M11 8h6v3',motion:'M5 18l7-6 7-7 M5 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M19 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',mechanism:'M3 19L7 4l12 2 2 13z M7 4h1M19 6h1 M3 19h18',drawing:'M5 2h14v20H5z M8 6h8v6H8z M8 15h8M8 18h8',sheet:'M2 3h20v18H2z M5 6h6v5H5z M13 6h6v5h-6z M5 13h6v5H5z M13 14h6m-6 3h6',export:'M4 13v8h16v-8 M12 3v13 M7 11l5 5 5-5',undo:'M9 4L3 10l6 6 M3 10h10a7 7 0 0 1 7 7v3',redo:'M15 4l6 6-6 6 M21 10H11a7 7 0 0 0-7 7v3',fit:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6 M8 8h8v8H8z'};
const engineeringIcons={multiview:'<path d="M3 9h18v14H3Z M19 4h18v14H19Z" fill="#617986" stroke="#192126"/><path d="M5 20l5-7 4 4 4-3 2 6M21 15l5-7 4 4 5-3" fill="none" stroke="#bcf36b" stroke-width="1.5"/><path d="M12 27l8-4 8 4v8l-8 4-8-4Z" fill="#8196a8" stroke="#bcf36b"/><path d="M12 27l8 4 8-4M20 31v8" stroke="#bcf36b" fill="none"/>',sheetface:'<path d="M3 16 23 5 37 14 17 25Z" fill="#a4b9c2"/><path d="M3 16v4l14 9 20-11v-4L17 25Z" fill="#516874"/><path d="M4 16 17 24 36 14" stroke="#bcf36b" stroke-width="2"/>',sheettab:'<path d="M5 11h30v18H24v6h-8v-6H5Z" fill="#8196a8"/><path d="M16 29h8v6h-8Z" fill="#bcf36b"/><path d="M16 29h8" stroke="#26343e" stroke-dasharray="2 2"/>',sheetcut:'<path fill-rule="evenodd" d="M4 5h32v30H4Z M13 13h14v14H13Z" fill="#8196a8"/><path d="M13 13h14v14H13Z" fill="none" stroke="#bcf36b" stroke-width="2"/>',sheetunfold:'<path d="M3 11h34v18H3Z" fill="#8196a8"/><path d="M15 11v18M25 11v18" stroke="#bcf36b" stroke-dasharray="3 2"/><path d="M14 5 4 8l4-4M26 5l10 3-4-4" stroke="#bcf36b" fill="none"/>',meshbody:'<path d="M5 12 20 4 35 12 35 28 20 36 5 28Z" fill="#526977"/><path d="M5 12 20 20 35 12M20 4V20L20 36M5 28 20 20 35 28M5 12 20 36M20 4 35 28" stroke="#bcf36b" fill="none"/>',meshbase:'<path d="M3 29 22 21 37 28 18 36Z" fill="#bcf36b"/><path d="M3 29v4l15 6 19-7v-4" fill="#749d49"/><path d="M12 11 22 4 29 11 29 23 19 28 12 23Z" fill="#8196a8"/><path d="M12 11 19 16 29 11M19 16V28" fill="none"/>',meshcombine:'<path d="M4 9 16 3 28 9 16 15 4 9V24L16 31 28 24V9" fill="#8196a8"/><path d="M16 21 27 15 38 21 27 27 16 21V32L27 38 38 32V21" fill="#bcf36b"/><path d="M27 27V38M16 21 27 27 38 21" fill="none"/>',image:'<rect x="4" y="5" width="32" height="26" rx="2" fill="#435964"/><circle cx="13" cy="13" r="4" fill="#bcf36b"/><path d="M6 28 17 17 24 24 30 15 34 28Z" fill="#8196a8"/><path d="M4 35H36M8 33V37M32 33V37" stroke="#bcf36b" fill="none"/>',
extrude:'<path d="M5 27 22 19 35 25 18 34Z" fill="#526977"/><path d="M5 12 18 19 18 34 5 27Z" fill="#718797"/><path d="M18 19 35 11 35 25 18 34Z" fill="#435964"/><path d="M5 12 22 4 35 11 18 19Z" fill="#bcf36b"/><path d="M5 27 18 34 35 25" stroke="#e0e9eb"/>',
revolve:'<path d="M10 12C10 5 32 5 32 12V28C32 35 10 35 10 28Z" fill="#718797"/><ellipse cx="21" cy="12" rx="11" ry="5" fill="#b6c8d0"/><path d="M21 3V37" stroke="#bcf36b" stroke-dasharray="3 3"/><path d="M5 22C0 14 13 9 33 17M29 12l5 5-7 2" stroke="#bcf36b" fill="none"/>',
sweep:'<path d="M8 29V17Q8 7 18 7H32V17H20Q18 17 18 20V29Z" fill="#839aa7"/><path d="M18 29 24 24V20L38 13V7L32 7V17H20Q18 17 18 20Z" fill="#435964"/><ellipse cx="13" cy="29" rx="5" ry="3" fill="#bcf36b"/><path d="M13 29V19Q13 12 22 12H33" stroke="#bcf36b" stroke-dasharray="3 2" fill="none"/>',
loft:'<path d="M5 28 13 9 26 5 35 27 20 35Z" fill="#718797"/><path d="M26 5 26 13 35 27 20 35 20 17Z" fill="#435964"/><path d="M13 9 26 5 31 10 20 17Z" fill="#bcf36b"/><path d="M5 28 20 35 35 27" stroke="#bcf36b" fill="none"/>',
hole:'<path d="M4 15 23 6 36 13 17 22Z" fill="#b6c8d0"/><path d="M4 15 17 22 17 34 4 27Z" fill="#718797"/><path d="M17 22 36 13V25L17 34Z" fill="#435964"/><ellipse cx="20" cy="14" rx="6" ry="3.5" fill="#1b292f" stroke="#bcf36b"/><path d="M20 2V10M17 7l3 3 3-3" stroke="#bcf36b" fill="none"/>',
fillet:'<path d="M5 7H21Q34 7 34 20V29L19 36 5 29Z" fill="#718797"/><path d="M19 36V19Q19 13 13 10L21 7Q34 7 34 20V29Z" fill="#435964"/><path d="M5 7H21Q34 7 34 20L19 26V19Q19 13 13 10Z" fill="#bcf36b"/><path d="M5 7 19 14" stroke="#dce5e8"/>',
chamfer:'<path d="M5 9 20 3 34 10 34 28 19 35 5 28Z" fill="#718797"/><path d="M19 35V20L34 13V28Z" fill="#435964"/><path d="M5 9 20 3 34 10 19 17Z" fill="#b6c8d0"/><path d="M5 9 19 17 34 10 34 13 19 22 5 14Z" fill="#bcf36b"/>',
shell:'<path d="M4 12 21 4 36 12 36 28 19 36 4 28Z" fill="#718797"/><path d="M19 36V21L36 12V28Z" fill="#435964"/><path fill-rule="evenodd" d="M4 12 21 4 36 12 19 21Z M10 12 21 7 30 12 19 18Z" fill="#bcf36b"/><path d="M10 12 21 7 30 12 19 18Z" fill="#19262e"/><path d="M21 7V13L19 18" fill="#435964"/>',
linear:'<g stroke="#9fb3c1" fill="#526977"><path d="M3 5h9v9H3zM16 5h9v9h-9zM29 5h9v9h-9zM3 18h9v9H3zM16 18h9v9h-9zM29 18h9v9h-9z"/></g><path d="M3 5h9v9H3Z" fill="#bcf36b"/><path d="M3 33h34M33 30l4 3-4 3" stroke="#bcf36b" fill="none"/>',
radial:'<circle cx="20" cy="20" r="14" stroke="#8499a6" stroke-dasharray="2 3" fill="none"/><g fill="#8499a6" stroke="#bccbd1"><circle cx="20" cy="6" r="4"/><circle cx="34" cy="20" r="4"/><circle cx="20" cy="34" r="4"/><circle cx="6" cy="20" r="4"/></g><circle cx="20" cy="6" r="4" fill="#bcf36b"/><path d="M20 13v14M13 20h14" stroke="#bcf36b"/>',
mirror:'<path d="M4 13 13 8 13 27 4 31Z" fill="#bcf36b"/><path d="M36 13 27 8 27 27 36 31Z" fill="#8196a8"/><path d="M20 3V37" stroke="#7fc8e6" stroke-dasharray="3 2"/>',
bend:'<path d="M5 5 17 10V24Q17 27 20 27L35 20V27L20 34Q10 37 10 28V11L5 9Z" fill="#718797"/><path d="M5 5 10 2 22 7V22L17 24V10Z" fill="#b6c8d0"/><path d="M17 24Q17 27 20 27L35 20 38 23 20 31Q13 34 13 27Z" fill="#bcf36b"/>',
assembly:'<path d="M3 12 15 6 25 11 13 17 13 29 3 24Z" fill="#718797"/><path d="M13 17 25 11V23L13 29Z" fill="#435964"/><path d="M18 24 30 18 38 22 26 28 26 37 18 33Z" fill="#bcf36b"/><path d="M26 28 38 22V31L26 37Z" fill="#749d49"/>',
gear:'<path d="M17 3H23L24 8 28 10 33 8 37 14 33 17 33 23 37 26 33 32 28 30 24 32 23 37H17L16 32 12 30 7 32 3 26 7 23 7 17 3 14 7 8 12 10 16 8Z M20 13a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z" fill-rule="evenodd" fill="#8196a8" stroke="#bcf36b"/>',
sketch:'<path d="M4 11 26 3 36 16 14 25Z" fill="#526977" stroke="#a9bbc4"/><path d="M8 12 21 7 29 17 16 22Z" stroke="#bcf36b" fill="none"/><path d="M15 29 31 13 35 17 19 33 13 35Z" fill="#bcf36b"/>',
};
const css=document.createElement('style');css.textContent=' .cad-nav{display:flex;align-items:center;gap:5px;padding:7px 12px;background:#141a1e;border-bottom:1px solid var(--border);flex-wrap:wrap}.cad-nav button{font-size:12px;background:transparent;border-color:transparent;padding:7px 11px}.cad-nav button[aria-selected=true]{background:#293729;color:var(--accent);border-color:#506746}.cad-nav input{margin-left:auto;width:215px;padding:7px 10px}.cad-ribbon{display:flex;flex-wrap:wrap;align-content:flex-start;gap:6px 10px;max-height:180px;min-height:102px;overflow:auto;padding:8px 12px;background:#1a2024;border-bottom:1px solid var(--border)}.cad-ribbon .group{gap:3px;flex-wrap:wrap;align-content:flex-start;padding-bottom:16px}.cad-ribbon .tool{min-width:76px;width:92px;height:72px;gap:4px;white-space:normal;font-size:11px;line-height:13px;padding:4px 3px}.cad-ribbon .tool .cad-title{font-weight:650;text-align:center}.cad-ribbon .tool .cad-sub{font-size:10px;color:#a0adb3;text-align:center;line-height:11px}.cad-ribbon .tool svg{width:40px;height:40px;stroke:#a6bac4;fill:none;stroke-width:1.3;stroke-linejoin:round;stroke-linecap:round;flex-shrink:0}.cad-ribbon .tool:disabled{opacity:.45}.cad-ribbon .tool[aria-disabled=true]:not(:disabled){opacity:.54}.cad-ribbon .tool:focus-visible,.cad-nav button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}.cad-ribbon [hidden]{display:none!important}.cad-guidance{display:flex;align-items:center;gap:10px;padding:7px 14px;min-height:40px;background:#111719;border-bottom:1px solid var(--border);font-size:12px;line-height:1.35}.cad-guidance strong{color:var(--accent);white-space:nowrap}.cad-guidance span{color:#b4c0c6}.cad-guidance button{margin-left:auto;white-space:nowrap;padding:5px 9px;font-size:11px}.cad-ribbon #finish_sketch:not(:disabled) .cad-sub{color:#283823}.cad-ribbon #finish_sketch:not(:disabled) svg{stroke:#182113}.cad-noresults{color:var(--muted);padding:20px}.cad-noresults[hidden]{display:none}.cad-nav .cad-help{margin-left:0}.field[hidden]{display:none!important}';document.head.append(css);
const original=[...document.querySelectorAll('.ribbon')];const nav=document.createElement('nav');nav.className='cad-nav';nav.setAttribute('aria-label','CAD tool categories');const tabs=[['solid','3D Model'],['sketch','Sketch'],['modify','Modify'],['fabricate','Sheet Metal'],['assembly','Assembly & Motion'],['output','Drawings & Export'],['fair','EZ FAIR'],['cam','EZ CAM'],['generation','Model Generation'],['all','All Tools']];nav.innerHTML=tabs.map(([k,l])=>'<button data-cad-tab="'+k+'" aria-selected="false">'+l+'</button>').join('')+'<input id="cad_search" type="search" placeholder="Search commands" aria-label="Find a CAD tool"><button class="cad-help" id="cad_help">Help</button>';
const ribbon=document.createElement('div');ribbon.className='cad-ribbon';const guide=document.createElement('div');guide.className='cad-guidance';guide.innerHTML='<strong id="cad_step"></strong><span id="cad_tip" role="status"></span><button id="cad_next"></button>';document.querySelector('.main').before(nav,ribbon,guide);const groups={};const commands=[];
for(const spec of specs){const [sel,title,sub,cat,group,description,icon]=spec,b=document.querySelector(sel);if(!b)continue;const g=groups[group]||(()=>{const g=document.createElement('div');g.className='group';const label=document.createElement('small');label.textContent=group;g.append(label);ribbon.append(g);groups[group]=g;return g})();b.innerHTML='<svg viewBox="0 0 40 40" aria-hidden="true">'+(engineeringIcons[icon]||'<g transform="translate(3 3) scale(1.4)"><path d="'+icons[icon]+'"/></g>')+'</svg><span class="cad-title">'+title+'</span>';b.title=title+' · '+description;b.setAttribute('aria-label',title);g.insertBefore(b,g.lastElementChild);commands.push({b,sel,title,sub,cat,description,g});}
for(const el of original){for(const file of el.querySelectorAll('input[type=file]'))document.body.append(file);el.remove()}
const no=document.createElement('div');no.className='cad-noresults';no.textContent='No matching tools. Try a term such as hole, bevel, extrude, or gear.';ribbon.append(no);
let category='solid', lastMode='', focusCommand=null;const search=$('cad_search');
function choose(cat){category=cat;search.value='';refresh()}
function getState(){const fs=model.features.filter(f=>!f.suppressed);return {fs,solid:!!mesh?.properties,sketches:fs.filter(f=>f.type==='sketch'),assembly:fs.some(f=>f.type==='component'),moving:fs.some(f=>f.type==='component'&&['revolute','slider'].includes(f.joint?.kind)&&!f.joint?.coupling)}}
function prerequisite(c,s){if(c.sel==='#finish_sketch')return draft?.type==='sketch'&&draft.kind?'':'Start a sketch and draw a profile first.';if(c.sel==='#cancel_sketch')return ['sketch','sketch_setup'].includes(draft?.type)?'':'No sketch is being edited.';if(c.sel==='#new_sketch'&&draft)return 'Finish or cancel the current command first.';if(c.sel==='[data-feature="loft"]'&&s.sketches.length<2)return 'Create two or more closed sketches on separate planes first.';if(['[data-feature="extrude"]','[data-feature="revolve"]','[data-feature="sweep"]'].includes(c.sel)&&!s.sketches.length)return 'Create and finish a closed sketch first.';if(['[data-work="hole"]','[data-feature="fillet"]','[data-feature="chamfer"]','[data-feature="shell"]','#sheet_export'].includes(c.sel)&&!s.solid)return 'Create a solid part first.';if(c.sel==='#drive_joint'&&!s.moving)return 'Insert parts and define an independent moving joint first.';if(c.sel==='#add_component'&&s.fs.length&&!s.assembly)return 'Start a new empty assembly document first.';if(c.sel==='#flat_export'&&!s.fs.some(f=>['sheet_face','sheet_metal'].includes(f.type)))return 'Create a sheet metal part first.';if(c.sel==='#sm_face'&&s.fs.length)return 'Start an empty document for a sheet metal Face.';if(['#sm_flange','#sm_tab','#sm_slot','#sm_hole','#sm_cut'].includes(c.sel)&&!s.fs.some(f=>f.type==='sheet_face'))return 'Create a native sheet metal Face first.';if(['#sm_unfold','#sm_refold','#sm_flat'].includes(c.sel)&&!s.fs.some(f=>['sheet_face','sheet_metal'].includes(f.type)))return 'Create a sheet metal part first.';if(['[data-work="linear_pattern"]','[data-work="circular_pattern"]','[data-work="mirror"]'].includes(c.sel)&&!s.fs.some(f=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(f.type)))return 'Create a repeatable solid or cut feature first.';return ''}
function context(s){if(draft?.type==='sketch_setup')return ['1 · Choose a plane','Pick the top, front or right plane in Properties.','Choose plane',()=>document.querySelector('[data-plane]')?.focus()];if(draft?.type==='sketch'&&!draft.kind)return ['2 · Draw a shape','Choose a sketch tool, Insert Image, or Auto Sketch.','Show sketch tools',()=>choose('sketch')];if(draft?.type==='sketch')return ['3 · Finish your sketch','Set exact dimensions or drag the profile; a closed sketch need not be fully constrained.','Finish Sketch',()=>$('finish_sketch').click()];if(draft)return ['Editing a feature','Set the dimensions in Properties, then apply or cancel the command.','Show properties',()=>$('form').scrollIntoView({block:'nearest'})];if(s.assembly)return ['Assembly','Insert another part, edit a component to add a joint, or drive an existing joint.','Assembly tools',()=>choose('assembly')];if(s.sketches.length&&!s.solid)return ['4 · Make it 3D','Choose Extrude, Revolve, Sweep or Loft.','Extrude',()=>{choose('solid');document.querySelector('[data-feature="extrude"]').click()}];if(s.solid)return ['Refine your part','Add holes, round or bevel edges, repeat features, or export your design.','Modify tools',()=>choose('modify')];return ['1 · Start your first part','Create a 2D sketch, draw a closed profile, then use Extrude.','Start 2D Sketch',()=>{choose('sketch');$('new_sketch').click()}]}
function refresh(){const state=getState();const q=search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);let count=0;for(const c of commands){const allowed=category==='all'||category===c.cat||c.cat==='view'||(category==='solid'&&c.sel==='#new_sketch')||(category==='sketch'&&c.sel==='#auto_sketch')||(category==='generation'&&c.sel==='#insert_image');const hay=[c.title,c.sub,c.description,c.cat].join(' ').toLowerCase();const visible=q.length?q.every(v=>hay.includes(v)):allowed;c.b.hidden=!visible;if(visible)count++;const reason=prerequisite(c,state);if(reason)c.b.setAttribute('aria-disabled','true');else c.b.removeAttribute('aria-disabled');c.b.title=c.title+' · '+c.description+(reason?' '+reason:'')}
for(const g of Object.values(groups))g.hidden=!commands.some(c=>c.g===g&&!c.b.hidden);no.hidden=count!==0;nav.querySelectorAll('[data-cad-tab]').forEach(b=>b.setAttribute('aria-selected',String(!q.length&&b.dataset.cadTab===category)));const [step,tip,label,action]=context(state);$('cad_step').textContent=focusCommand?focusCommand.title:step;$('cad_tip').textContent=focusCommand?(prerequisite(focusCommand,state)||focusCommand.description):tip;$('cad_next').textContent=label;$('cad_next').onclick=action;}
for(const c of commands){c.b.addEventListener('mouseenter',()=>{focusCommand=c;refresh()});c.b.addEventListener('mouseleave',()=>{focusCommand=null;refresh()});c.b.addEventListener('focus',()=>{focusCommand=c;refresh()});c.b.addEventListener('blur',()=>{focusCommand=null;refresh()});c.b.addEventListener('click',e=>{const reason=prerequisite(c,getState());if(reason&&!c.b.disabled){e.stopImmediatePropagation();status(reason,true);$('cad_tip').textContent=reason}},true)}
nav.querySelectorAll('[data-cad-tab]').forEach(b=>b.onclick=()=>choose(b.dataset.cadTab));search.oninput=refresh;$('cad_help').onclick=()=>{focusCommand=null;refresh();$('cad_tip').textContent='Scroll to zoom. Middle mouse pans. Shift + middle mouse orbits. Double-click a feature in the left browser to edit it. Search finds tools by everyday words or CAD names.'};
const observer=new MutationObserver(()=>{const current=draft?.type==='sketch'||draft?.type==='sketch_setup'?'sketch':'model';if(category!=='all'&&!search.value&&current!==lastMode){if(current==='sketch')category='sketch';else if(lastMode==='sketch')category='solid'}lastMode=current;focusCommand=null;refresh()});observer.observe($('form'),{childList:true});observer.observe($('tree'),{childList:true});lastMode='model';refresh();
})();

// Local model generation and Auto Sketch.
const generationRefs=new Map(),generationImages=new Map();
async function generationCall(body){const r=await fetch('/api/generation',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||'Generation failed');return d}
function sourceBase64(file){return new Promise((resolve,reject)=>{if(!file||file.size>10000000){reject(Error('Choose a source file under 10 MB'));return}const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('Cannot read source'));r.readAsDataURL(file)})}
function downloadGLB(d){const a=document.createElement('a'),url=URL.createObjectURL(new Blob([Uint8Array.from(atob(d.glb),x=>x.charCodeAt(0))],{type:'model/gltf-binary'}));a.href=url;a.download=d.estimated?'estimated-mesh.glb':'photo-reference.glb';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function generationPanel(kind){if(draft&&!(kind==='trace'&&draft.type==='sketch'&&!draft.kind)){status('Finish or cancel the active command first',true);return}const baseModel=model,setup=draft?.type==='sketch'?copy(draft):null;const panel=$('form');const title={trace:'Auto Sketch',pdf:'PDF to CAD',photo:'Image to Mesh'}[kind];const common='<h3>'+title+'</h3><p>Source files are processed locally.</p><div class="field"><label for="gen_file">'+(kind==='pdf'?'PDF drawing':'PNG / JPEG image')+'</label><input type="file" id="gen_file" accept="'+(kind==='pdf'?'.pdf':'image/png,image/jpeg')+'"></div>';
panel.innerHTML=common+(kind==='trace'?select('Sketch plane','gen_plane',[['XY','XY · Top'],['XZ','XZ · Front'],['YZ','YZ · Right']],setup?.plane||'XY')+field('Plane offset (mm)','gen_offset',setup?.offset||0)+field('Full image width (mm)','gen_width',setup?.reference?.width_mm||100)+select('Foreground','gen_foreground',[['dark','Dark on light'],['light','Light on dark'],['alpha','Opaque on transparent']],'dark')+field('Threshold (0–255)','gen_threshold',128)+field('Fit tolerance (pixels)','gen_simplify',1)+'<label><input type="checkbox" id="gen_smooth" checked> Fit native curves automatically</label>'+field('Minimum area (pixels²)','gen_area',16):kind==='pdf'?field('PDF page (1-based)','gen_page',1)+field('Outer profile width (mm)','gen_width',100)+field('Extrusion thickness (mm)','gen_depth',5):field('Reference width (mm)','gen_width',100)+select('Mesh resolution','gen_resolution',[['128','128 · CAD editing'],['192','192 · Detail'],['256','256 · High detail']],'128')+select('Compute device','gen_device',[['auto','Automatic'],['cpu','CPU'],['cuda:0','CUDA GPU']],'auto')+'<p>Exact reference: original image on a textured plane. 3D reconstruction estimates unseen geometry and may differ from the source. No exact likeness guarantee.</p>')+'<div class="actions"><button class="primary" id="gen_scan">'+(kind==='photo'?'Export Photo Reference':'Detect Profiles')+'</button><button id="gen_close">Close</button></div>'+(kind==='photo'?'<label><input type="checkbox" id="gen_estimate"> Allow estimated 3D geometry (not exact likeness)</label><button id="gen_mesh" style="margin-top:10px">Reconstruct 3D Mesh</button><div id="gen_mesh_actions" hidden class="actions"><button id="gen_mesh_insert">Insert Mesh Body</button><button id="gen_mesh_save">Export GLB</button></div><p id="gen_engine"></p>':'<div id="gen_choices"></div>')+'<p id="gen_result" role="status"></p>';
const active=()=>model===baseModel&&panel.querySelector('#gen_result');let source=kind==='trace'?(setup?.reference?.source||generationRefs.get(setup?.reference?.source_sha256)||null):null,serial=0;const report=m=>{if(active())$('gen_result').textContent=m};$('gen_close').onclick=()=>{serial++;renderForm();draw()};$('gen_file').onchange=()=>{serial++;source=null;if($('gen_mesh_actions'))$('gen_mesh_actions').hidden=true;if($('gen_choices'))$('gen_choices').replaceChildren();report('')};async function read(){return source||(source=await sourceBase64($('gen_file').files[0]))}if(source)report('Using the image already inserted on the sketch plane. Choose another file to replace it.');
if(kind==='photo'){generationCall({operation:'status'}).then(d=>{if(active()&&$('gen_engine')){$('gen_engine').textContent=d.photo_engine_configured?'Local reconstruction engine configured.':'Optional local TripoSR runtime is not configured.';$('gen_mesh').disabled=!d.photo_engine_configured}}).catch(e=>report(e.message));$('gen_mesh').onclick=async()=>{const request=++serial;try{if(!$('gen_estimate').checked)throw Error('Enable estimated geometry first');report('Reconstructing locally…');const d=await generationCall({operation:'photo_mesh',source:await read(),allow_estimate:true,resolution:readNumber('gen_resolution'),device:$('gen_device').value});if(active()&&serial===request){$('gen_mesh_actions').hidden=false;$('gen_mesh_insert').onclick=()=>insertMeshData(d.glb,'glb','Generated Mesh',d.artifact_sha256,d.source_sha256);$('gen_mesh_save').onclick=()=>downloadGLB(d);report('Estimated mesh generated · insert into CAD or export GLB')}}catch(e){report(e.message)}}}
$('gen_scan').onclick=async()=>{const request=++serial;try{report(kind==='photo'?'Preparing reference…':'Detecting contours…');const raw=await read();const num=id=>readNumber(id);if(kind==='photo'){const d=await generationCall({operation:'photo_reference',source:raw,width_mm:num('gen_width')});if(active()&&serial===request){downloadGLB(d);report('Original photo embedded unchanged in GLB')}return}const args=kind==='trace'?{operation:'auto_sketch',source:raw,parameters:{width_mm:num('gen_width'),plane:$('gen_plane').value,offset:num('gen_offset'),foreground:$('gen_foreground').value,threshold:num('gen_threshold'),simplify_px:num('gen_simplify'),minimum_area:num('gen_area'),smooth:$('gen_smooth').checked}}:{operation:'pdf_inspect',source:raw,page:num('gen_page')-1};const d=await generationCall(args);if(!active()||serial!==request)return;const choices=$('gen_choices');choices.replaceChildren();if(!d.profiles.length){report('No vector profiles detected. Render/crop a drawing as an image and use Auto Sketch.');return}const wrap=document.createElement('div');wrap.style.cssText='position:relative;width:100%;background:#fff;line-height:0;margin:10px 0';const im=document.createElement('img');im.style.cssText='width:100%;display:block';im.src=kind==='pdf'?'data:image/png;base64,'+d.preview_png:'data:'+d.reference.mime+';base64,'+raw;wrap.append(im);const overlay=document.createElementNS('http://www.w3.org/2000/svg','svg');overlay.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';const size=kind==='pdf'?d.page_size_pt:[d.reference.width_mm,d.reference.height_mm];overlay.setAttribute('viewBox','0 0 '+size.join(' '));function shape(tag,attrs){const el=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);overlay.append(el);return el}d.profiles.forEach((p,i)=>{const color=i===0?'#19a253':'#d78316';if(kind==='trace'){for(const [i,loop] of [p.points,...p.holes].map((v,i)=>[i,p.curve_loops?.[i]?.preview||v]))shape('polygon',{points:loop.map(([x,y])=>[x+size[0]/2,size[1]/2-y].join(',')).join(' '),fill:'none',stroke:color,'stroke-width':size[0]/220});const [x,y]=p.points[0];shape('text',{x:x+size[0]/2,y:size[1]/2-y,fill:color,'font-size':size[0]/18}).textContent=i+1}else{const [x,y,x1,y1]=p.bounds_pt;if(p.kind==='circle')shape('ellipse',{cx:(x+x1)/2,cy:(y+y1)/2,rx:(x1-x)/2,ry:(y1-y)/2,fill:'none',stroke:color,'stroke-width':size[0]/300});else if(p.kind==='polygon')shape('polygon',{points:p.points_pt.map(q=>q.join(',')).join(' '),fill:'none',stroke:color,'stroke-width':size[0]/300});else shape('rect',{x,y,width:x1-x,height:y1-y,fill:'none',stroke:color,'stroke-width':size[0]/300});shape('text',{x,y,fill:color,'font-size':size[0]/35}).textContent=p.id+1}});wrap.append(overlay);choices.append(wrap);choices.insertAdjacentHTML('beforeend',select(kind==='trace'?'Closed profile':'Outer profile','gen_profile',d.profiles.map((p,i)=>[String(i),kind==='trace'?'Profile '+(i+1)+' · '+p.holes.length+' inner loop(s)':(p.id+1)+' · '+p.kind]),'0')+(kind==='pdf'?'<div id="gen_holes"></div>':'')+'<button class="primary" id="gen_apply">'+(kind==='trace'?'Create Sketch':'Generate CAD')+'</button>');if(kind==='pdf'){for(const p of d.profiles){const label=document.createElement('label');label.style.cssText='display:block;margin:6px 0';const check=document.createElement('input');check.type='checkbox';check.value=p.id;label.append(check,document.createTextNode(' Cutout '+(p.id+1)+' · '+p.kind));$('gen_holes').append(label)}}report(d.profiles.length+' detected profile(s). Review the numbered outlines.');$('gen_apply').onclick=async()=>{try{if(!active()||serial!==request||model!==baseModel)throw Error('Source or document changed; detect again');const p=d.profiles[readNumber('gen_profile')];if(kind==='trace'){const previous=setup?.reference;const same=previous?.source_sha256===d.reference.source_sha256;const ref={...d.reference,opacity:same?(previous.opacity??.48):.48,rotation:same?(previous.rotation??0):0,center_x:same?(previous.center_x??0):0,center_y:same?(previous.center_y??0):0};transformTraceProfile(p,ref);generationRefs.set(ref.source_sha256,raw);draft={id:setup?.id||uid(),name:'Auto Sketch '+(model.features.filter(f=>f.type==='sketch').length+1),type:'sketch',kind:'polygon',plane:d.plane,offset:d.offset,x:0,y:0,points:p.points,holes:p.holes,curve_loops:p.curve_loops,reference:ref};mode='sketch';points=[];cursor=null;isEditingProfile=true;view.zoom=Math.min(W()/ref.width_mm,H()/ref.height_mm)*.82;view.px=-(ref.center_x||0)*view.zoom;view.py=(ref.center_y||0)*view.zoom;renderForm();draw();status('Review traced geometry, then Finish Sketch')}else{if(model.features.length&&!confirm('Replace the current document with the generated part?'))return;const result=await generationCall({operation:'pdf_model',source:raw,page:d.page,outer_id:p.id,holes:[...$('gen_holes').querySelectorAll('input:checked')].map(e=>Number(e.value)),reference_width_mm:num('gen_width'),thickness_mm:num('gen_depth')});if(active()&&serial===request){const ok=await commit(result.model,result.model.features.at(-1).id);if(ok)status('Generated CAD · verify against drawing')}}}catch(e){report(e.message)}}}catch(e){if(serial===request)report(e.message)}};
}
const generationDraw=drawSketch;drawSketch=function(){const ref=draft?.reference;if(ref){const bytes=ref.source||generationRefs.get(ref.source_sha256);if(bytes){let im=generationImages.get(ref.source_sha256);if(!im){im=new Image();generationImages.set(ref.source_sha256,im);im.onload=()=>draw();im.src='data:'+ref.mime+';base64,'+bytes}if(im.complete&&im.naturalWidth){const [x,y]=sketchProject([ref.center_x??0,ref.center_y??0]);ctx.save();ctx.translate(x,y);ctx.rotate(-(ref.rotation??0)*Math.PI/180);ctx.globalAlpha=Math.max(0,Math.min(1,ref.opacity??.48));ctx.drawImage(im,-ref.width_mm*view.zoom/2,-ref.height_mm*view.zoom/2,ref.width_mm*view.zoom,ref.height_mm*view.zoom);ctx.restore()}}}generationDraw();if(draft?.kind==='polygon')for(const h of draft.holes||[]){ctx.beginPath();h.forEach((p,i)=>{const q=sketchProject(p);i?ctx.lineTo(...q):ctx.moveTo(...q)});ctx.closePath();ctx.strokeStyle='#bcf36b';ctx.lineWidth=1.7;ctx.stroke()}};
const generationRender=renderForm;renderForm=function(){generationRender();if(draft?.kind!=='polygon'||!draft.reference)return;const f=draft,a=$('form').querySelector('.actions');if(!a)return;a.insertAdjacentHTML('beforebegin',field('Inner contours [[vertices],…]','f_holes',JSON.stringify(f.holes||[]),'text')+'<p>Original image reference · '+(f.reference.source?'embedded':'session only')+'. Trace is editable geometry, not a modified image.</p>');$('f_holes').oninput=()=>{try{const h=JSON.parse($('f_holes').value);if(Array.isArray(h)){if(JSON.stringify(h)!==JSON.stringify(f.holes))delete f.curve_loops;f.holes=h;draw()}}catch{}}};

// Preserve exact fitted curves in the sketch preview; anchor edits deliberately invalidate
// the affected fit instead of retaining stale geometry.
const fittedDraw=drawSketch;
drawSketch=function(){const f=draft;if(!f?.curve_loops?.some(Boolean))return fittedDraw();const old=f.points,holes=f.holes,editing=isEditingProfile;try{f.points=f.curve_loops[0]?.preview||old;f.holes=(holes||[]).map((h,i)=>f.curve_loops[i+1]?.preview||h);isEditingProfile=false;fittedDraw()}finally{f.points=old;f.holes=holes;isEditingProfile=editing}if(editing){for(const h of profileHandles()){const p=sketchProject(h.p);ctx.fillStyle='#bcf36b';ctx.fillRect(p[0]-3,p[1]-3,6,6)}}};
const fittedRender=renderForm;
renderForm=function(){fittedRender();if(!draft?.curve_loops?.some(Boolean))return;const f=draft,a=$('form').querySelector('.actions');if(!a)return;const curves=f.curve_loops.filter(Boolean),err=Math.max(...curves.map(c=>c.sampled_deviation_mm));a.insertAdjacentHTML('beforebegin','<p>Native fitted curves: '+curves.flatMap(c=>c.entities.map(e=>e.kind)).join(', ')+'. Sampled deviation '+fmt(err)+' mm. Dragging an anchor clears that loop’s fit; retrace for automatic refitting.</p><button id="clear_curve_fit">Convert fits to line segments</button>');$('clear_curve_fit').onclick=()=>{delete f.curve_loops;renderForm();draw()};const p=$('f_points');if(p)p.addEventListener('input',()=>{try{if(JSON.stringify(JSON.parse(p.value))!==JSON.stringify(f.curve_loops?.[0]?.anchors)&&f.curve_loops)f.curve_loops[0]=null;draw()}catch{}})};

/* Insert Image is independent of contour tracing, and works on a blank or active sketch. */
async function referenceMetadata(raw){
    const data=Uint8Array.from(atob(raw),c=>c.charCodeAt(0));
    const png=data.length>8&&[137,80,78,71,13,10,26,10].every((v,i)=>data[i]===v);
    const jpg=data.length>3&&data[0]===255&&data[1]===216&&data[2]===255;
    if(!png&&!jpg)throw Error('Choose a PNG or JPEG image');
    if(!globalThis.crypto?.subtle)return generationCall({operation:'image_info',source:raw});
    const mime=png?'image/png':'image/jpeg',im=new Image();
    const url=URL.createObjectURL(new Blob([data],{type:mime}));
    try{
        im.src=url;await im.decode();
        if(im.naturalWidth*im.naturalHeight>24000000)throw Error('Image exceeds 24 megapixels');
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),v=>v.toString(16).padStart(2,'0')).join('');
        return {width:im.naturalWidth,height:im.naturalHeight,mime,source_sha256:hash};
    }finally{URL.revokeObjectURL(url)}
}
function insertSketchImage(){
    if(draft&&!['sketch','sketch_setup'].includes(draft.type)){status('Finish or cancel the current feature first',true);return}
    const original=draft,base=model,ref=original?.reference;
    $('form').innerHTML='<h3>Insert Image</h3><p>Place a reference image on the sketch plane. Trace manually or use Auto Sketch. The original pixels are retained.</p><div class="field"><label for="ref_file">PNG / JPEG</label><input id="ref_file" type="file" accept="image/png,image/jpeg"></div>'+
        select('Sketch plane','ref_plane',[['XY','XY · Top'],['XZ','XZ · Front'],['YZ','YZ · Right']],original?.plane||'XY')+
        field('Plane offset (mm)','ref_offset',original?.offset||0)+field('Full image width (mm)','ref_width',ref?.width_mm||100)+field('Opacity (%)','ref_opacity',Math.round((ref?.opacity??.48)*100))+field('Rotation (°)','ref_rotation',ref?.rotation||0)+field('Center X (mm)','ref_x',ref?.center_x||0)+field('Center Y (mm)','ref_y',ref?.center_y||0)+
        '<div class="actions"><button class="primary" id="ref_apply">Insert Image</button><button id="ref_cancel">Cancel</button></div><p id="ref_result" role="status"></p>';
    if(original?.type==='sketch'){$('ref_plane').disabled=true;$('ref_offset').disabled=true}
    if(ref)$('ref_result').textContent='Keep the existing image or select a replacement file.';
    const panel=$('ref_result');
    const current=()=>model===base&&draft===original&&$('ref_result')===panel;
    $('ref_cancel').onclick=()=>{renderForm();draw()};
    $('ref_apply').onclick=async()=>{
        const button=$('ref_apply');button.disabled=true;
        try{
            const file=$('ref_file').files[0],width=readNumber('ref_width'),offset=readNumber('ref_offset'),opacity=readNumber('ref_opacity')/100,plane=$('ref_plane').value,rotation=readNumber('ref_rotation'),center_x=readNumber('ref_x'),center_y=readNumber('ref_y');if([rotation,center_x,center_y].some(v=>!Number.isFinite(v)||Math.abs(v)>1e6))throw Error('Invalid image transform');
            if(!Number.isFinite(width)||width<=0||width>1e6||!Number.isFinite(offset)||Math.abs(offset)>1e6||!Number.isFinite(opacity)||opacity<0||opacity>1)throw Error('Invalid image width, offset or opacity');
            const raw=file?await sourceBase64(file):ref?.source||generationRefs.get(ref?.source_sha256);
            if(!raw)throw Error('Select an image file');
            const meta=await referenceMetadata(raw);if(!current())return;
            const reference={source_sha256:meta.source_sha256,mime:meta.mime,width_mm:width,height_mm:width*meta.height/meta.width,opacity,rotation,center_x,center_y,source:raw.length<=1333336?raw:null};
            generationRefs.set(meta.source_sha256,raw);
            draft=original?.type==='sketch'?{...original,reference}:{id:original?.id||uid(),name:original?.name||'Sketch '+(model.features.filter(f=>f.type==='sketch').length+1),type:'sketch',kind:null,plane,offset,x:0,y:0,w:60,h:40,r:15,rotation:0,points:[],reference};
            mode='sketch';cursor=null;if(!original?.kind){points=[];isEditingProfile=false}
            view.zoom=Math.min(W()/reference.width_mm,H()/reference.height_mm)*.82;view.px=-center_x*view.zoom;view.py=center_y*view.zoom;
            renderForm();draw();status('Image inserted · select a sketch tool or Auto Sketch');
        }catch(e){if(current()){panel.textContent=e.message;button.disabled=false}}
    };
}
const referenceRender=renderForm;
renderForm=function(){
    referenceRender();
    if(draft?.type!=='sketch')return;
    const host=$('form'),tools=document.createElement('div');tools.className='actions';
    const insert=document.createElement('button');insert.textContent=draft.reference?'Edit Image':'Insert Image';insert.id='sketch_insert_image';insert.onclick=insertSketchImage;tools.append(insert);
    if(draft.reference){const remove=document.createElement('button');remove.textContent='Remove Image';remove.onclick=()=>{delete draft.reference;renderForm();draw()};tools.append(remove);if(!draft.kind){const trace=document.createElement('button');trace.textContent='Auto Sketch';trace.onclick=()=>generationPanel('trace');tools.append(trace)}}
    host.append(tools);
};
renderForm();draw();

/* Hybrid mesh body tools: parametric CAD remains separate until an explicit Boolean. */
function activeMeshBody(){return model.features.find(f=>f.type==='mesh_body'&&!f.suppressed)}
async function insertMeshData(source,format,name='Mesh Body',digest=null,photoHash=null){
    if(draft){status('Finish or cancel the current command first',true);return}
    if(model.features.some(f=>f.type==='mesh_body')){status('One mesh body per document is supported currently',true);return}
    if(model.features.some(f=>f.type==='component'&&!f.suppressed)){status('Use a part document, not a motion assembly',true);return}
    if(typeof source!=='string'||source.length>10666668){status('Mesh exceeds the 8 MB native document limit; simplify it or export GLB',true);return}
    const f={id:uid(),type:'mesh_body',name,source,format,source_sha256:digest,photo_sha256:photoHash,size_mm:100,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0,mesh_operation:'separate'};
    draft=f;mode='model';renderForm();draw();status('Set physical size and orientation, then Apply');
}
function importMeshPanel(){
    if(draft){status('Finish or cancel the current feature first',true);return}
    $('form').innerHTML='<h3>Import Mesh</h3><p>GLB or STL geometry. Original source bytes are stored unchanged. Native solid features remain editable separately.</p><div class="field"><label for="mesh_file">Mesh file · max 8 MB</label><input id="mesh_file" type="file" accept=".glb,.stl"></div><div class="actions"><button class="primary" id="mesh_load">Import</button><button id="mesh_cancel">Cancel</button></div>';
    const base=model,marker=$('mesh_load');
    $('mesh_cancel').onclick=renderForm;
    marker.onclick=async()=>{try{const file=$('mesh_file').files[0];if(!file||file.size>8000000)throw Error('Select a GLB or STL under 8 MB');const format=file.name.split('.').at(-1).toLowerCase();if(!['glb','stl'].includes(format))throw Error('Choose GLB or STL');const raw=await sourceBase64(file);if(model!==base||$('mesh_load')!==marker)return;insertMeshData(raw,format,file.name)}catch(e){status(e.message,true)}};
}
function addMeshBase(){
    if(draft){status('Finish or cancel the current feature first',true);return}
    const f=activeMeshBody(),b=mesh.hybrid?.mesh_bounds;
    if(!f||!b){status('Import or generate a mesh body first',true);return}
    const x=(b[0][0]+b[1][0])/2,y=(b[0][1]+b[1][1])/2,w=b[1][0]-b[0][0]+10,h=b[1][1]-b[0][1]+10;
    $('form').innerHTML='<h3>Add Base</h3><p>Create an editable base sketch and extrusion at the bottom of the mesh. Combine Mesh can fuse the two bodies afterward.</p>'+
        select('Shape','base_shape',[['circle','Circular'],['rectangle','Rectangular']],'circle')+
        field('Diameter (mm)','base_diameter',Math.hypot(w,h))+field('Width (mm)','base_width',w)+field('Length (mm)','base_length',h)+
        field('Thickness (mm)','base_depth',6)+field('Overlap into mesh (mm)','base_overlap',1)+field('Center X','base_x',x)+field('Center Y','base_y',y)+
        '<div class="actions"><button class="primary" id="base_apply">Create Base</button><button id="base_cancel">Cancel</button></div>';
    const base=model,marker=$('base_apply');
    function update(){const circle=$('base_shape').value==='circle';$('base_diameter').closest('.field').hidden=!circle;$('base_width').closest('.field').hidden=circle;$('base_length').closest('.field').hidden=circle}
    $('base_shape').onchange=update;update();$('base_cancel').onclick=renderForm;
    marker.onclick=()=>{try{if(model!==base)return;const n=k=>readNumber(k),depth=n('base_depth'),overlap=n('base_overlap'),kind=$('base_shape').value;const values=[depth,overlap,n('base_x'),n('base_y'),n('base_diameter'),n('base_width'),n('base_length')];if(values.some(x=>!Number.isFinite(x))||depth<=0||overlap<0||overlap>=depth||Math.min(...values.slice(4))<=0)throw Error('Positive dimensions required; overlap must be less than thickness');const sid=uid(),eid=uid(),next=copy(model);next.features.push({id:sid,type:'sketch',kind,name:'Base Sketch',plane:'XY',offset:b[0][2]+overlap-depth,x:n('base_x'),y:n('base_y'),r:n('base_diameter')/2,w:n('base_width'),h:n('base_length')},{id:eid,type:'extrude',name:'Base Extrusion',sketch:sid,distance:depth,operation:'join'});commit(next,eid)}catch(e){status(e.message,true)}};
}
function combineMeshPanel(){
    if(draft){status('Finish or cancel the current command first',true);return}
    const f=activeMeshBody();if(!f||!mesh.hybrid?.has_cad){status('Create a mesh body and a CAD solid first',true);return}
    draft=copy(f);if(draft.mesh_operation==='separate')draft.mesh_operation='union';mode='model';renderForm();draw()
}
const meshRender=renderForm;
renderForm=function(){
    if(draft?.type==='mesh_body'){
        const f=draft;
        $('form').innerHTML='<h3>'+escape(f.name)+'</h3><p>Mesh Body · scale by longest dimension. Centered on XY and grounded on Z before translation. Source mesh stays unchanged.</p>'+
            field('Longest dimension (mm)','m_size_mm',f.size_mm)+['tx','ty','tz','rx','ry','rz'].map(k=>field((k[0]==='t'?'Translate ':'Rotate ')+k[1].toUpperCase()+(k[0]==='t'?' (mm)':' (°)'),'m_'+k,f[k]||0)).join('')+
            select('Mesh Boolean','m_operation',[['separate','Separate bodies'],['union','Union with CAD solid'],['difference','Subtract CAD solid from mesh']],f.mesh_operation||'separate')+
            '<p>Boolean requires closed meshes; Manifold3D is preferred, with a limited low-poly fallback. CAD solids remain independently editable. Vertex colors are shown when available. Separate GLB exports retain source materials; Boolean exports are geometry-only.</p>'+
            '<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div><button id="mesh_source">Export Original Mesh</button>';
        $('apply').onclick=()=>{for(const k of ['size_mm','tx','ty','tz','rx','ry','rz'])f[k]=readNumber('m_'+k);f.mesh_operation=$('m_operation').value;apply(copy(f))};$('cancel').onclick=cancel;
        $('mesh_source').onclick=()=>download(new Blob([Uint8Array.from(atob(f.source),v=>v.charCodeAt(0))]),'original.'+f.format);return
    }
    meshRender();
    if(!draft&&mesh.hybrid){$('form').insertAdjacentHTML('beforeend','<p>Hybrid mesh · '+fmt(mesh.hybrid.mesh_triangles)+' triangles · '+(mesh.hybrid.mesh_watertight?'closed mesh':'open mesh')+' · '+(mesh.hybrid.combined?'Boolean result':'separate bodies')+'</p>')}
};
const meshShow=showMesh;
showMesh=function(data,doFit=false){meshShow(data,doFit);const tag=document.querySelector('.stats .tag');if(tag)tag.textContent=data.hybrid?'HYBRID / TESSELLATED GEOMETRY':'GEOMETRY / EXACT B-REP';if(data.properties?.volume===null)$('vol').textContent='Not combined';if(data.properties?.solids===null)$('solids').textContent='—';if(!draft&&data.hybrid)renderForm()};
const meshExport=exportPanel;
exportPanel=function(drawing=false){
    if(!activeMeshBody())return meshExport(drawing);
    if(drawing){status('Native drawing projections are not available for mesh bodies',true);return}
    cancel();$('form').innerHTML='<h3>Export Hybrid Model</h3><p>STL and OBJ require a combined result if both bodies exist. GLB can retain separate geometry. Separate GLB preserves materials; fused exports are geometry-only. Save the native document to preserve the original mesh and CAD history.</p><div class="actions"><button data-out="STL">STL</button><button data-out="OBJ">OBJ</button><button data-out="GLB">GLB</button><button id="back">Back</button></div>';$('form').querySelectorAll('[data-out]').forEach(b=>b.onclick=()=>output(b.dataset.out));$('back').onclick=renderForm
};
$('export').onclick=()=>exportPanel();
renderForm();draw();

/* Non-destructive placement transforms and explicit polygon relations. */
function transformTraceProfile(p,ref){
    const a=(ref.rotation||0)*Math.PI/180,c=Math.cos(a),s=Math.sin(a),x=ref.center_x||0,y=ref.center_y||0;
    const point=([u,v])=>[c*u-s*v+x,s*u+c*v+y];
    p.points=p.points.map(point);p.holes=(p.holes||[]).map(loop=>loop.map(point));
    for(const fit of p.curve_loops||[]){
        if(!fit)continue;
        fit.anchors=fit.anchors.map(point);fit.preview=fit.preview.map(point);
        for(const e of fit.entities){
            for(const k of ['start','mid','end','center'])if(e[k])e[k]=point(e[k]);
            if(e.points)e.points=e.points.map(point);
            if(e.kind==='ellipse')e.angle=(e.angle||0)+(ref.rotation||0);
        }
    }
}
let imageAlignment=null;
function beginImageAlignment(axis){
    if(!draft?.reference)return;
    imageAlignment={draft,axis,first:null};status('Select the first point on a straight image edge');draw();
}
function handleAlignmentPick(e){
    if(!imageAlignment)return false;
    if(imageAlignment.draft!==draft){imageAlignment=null;return false}
    e.stopImmediatePropagation();const p=sessionUnproject(...loc(e));
    if(!imageAlignment.first){imageAlignment.first=p;status('Select the second point along the same image edge');draw();return true}
    const a=imageAlignment.first,b=p,axis=imageAlignment.axis;imageAlignment=null;
    const dx=b[0]-a[0],dy=b[1]-a[1];if(Math.hypot(dx,dy)<.1){status('Alignment points must be distinct',true);return true}
    const theta=Math.atan2(dy,dx)*180/Math.PI,target=axis==='vertical'?90:0;
    const delta=((target-theta+270)%180)-90;
    draft.reference={...draft.reference,rotation:(draft.reference.rotation||0)+delta};renderForm();draw();status('Image aligned '+axis+' · geometry and source unchanged');return true
}
const alignmentDraw=drawSketch;
drawSketch=function(){alignmentDraw();if(imageAlignment?.draft===draft&&imageAlignment.first){const p=sketchProject(imageAlignment.first);ctx.strokeStyle='#f3bf73';ctx.beginPath();ctx.arc(p[0],p[1],6,0,2*Math.PI);ctx.stroke()}};
async function solveDraftRelations(f,constraints){
    const snapshot=JSON.stringify(f.points),existing=JSON.stringify(f.constraints||[]);
    try{
        if(f.curve_loops?.[0])throw Error('Convert the fitted outer loop to line segments before adding line relations');
        const result=await generationCall({operation:'sketch_relations',points:f.points,holes:f.holes||[],constraints});
        if(draft!==f||JSON.stringify(f.points)!==snapshot||JSON.stringify(f.constraints||[])!==existing)return;
        f.points=result.points;f.constraints=result.constraints;isEditingProfile=true;points=[];renderForm();draw();status('Sketch relations solved');
    }catch(e){if(draft===f)status(e.message,true)}
}
const relationRender=renderForm;
renderForm=function(){
    relationRender();
    if(draft?.type!=='sketch')return;
    const host=$('form'),f=draft;
    if(f.reference){
        host.insertAdjacentHTML('beforeend','<h3>Image Alignment</h3><p>Rotation '+fmt(f.reference.rotation||0)+'° · center ('+fmt(f.reference.center_x||0)+', '+fmt(f.reference.center_y||0)+') mm</p><div class="actions"><button id="align_h">Align Horizontal</button><button id="align_v">Align Vertical</button></div><button id="align_cancel">Cancel Alignment</button>');
        $('align_h').onclick=()=>beginImageAlignment('horizontal');$('align_v').onclick=()=>beginImageAlignment('vertical');$('align_cancel').onclick=()=>{imageAlignment=null;draw();status('Image alignment cancelled')};
    }
    if(f.kind!=='polygon'||!Array.isArray(f.points)||f.points.length<3||points.length||f.points.length>100)return;
    if(f.curve_loops?.[0]){host.insertAdjacentHTML('beforeend','<p>Line relations require a polyline outer loop. Convert the fitted curves to line segments first if needed.</p>');return}
    const edges=f.points.map((p,i)=>[String(i),'Edge '+(i+1)+' · vertices '+(i+1)+' / '+((i+1)%f.points.length+1)]);
    host.insertAdjacentHTML('beforeend','<h3>Sketch Relations</h3>'+select('Relation','rel_type',[['horizontal','Horizontal'],['vertical','Vertical'],['parallel','Parallel'],['perpendicular','Perpendicular'],['equal','Equal Length'],['length','Dimension Length'],['fixed','Fix Vertex']],'horizontal')+select('Edge / start vertex','rel_i',edges,'0')+select('Second edge','rel_j',edges,'1')+field('Length (mm)','rel_length',Math.hypot(f.points[1][0]-f.points[0][0],f.points[1][1]-f.points[0][1]))+'<button id="rel_add" class="primary">Add Relation</button><div id="rel_list" style="margin-top:10px"></div>');
    const list=$('rel_list');(f.constraints||[]).forEach((r,i)=>{const row=document.createElement('div');row.className='actions';const label=document.createElement('span');label.textContent=r.type+' · '+(r.i+1)+(r.j!==undefined?' / '+(r.j+1):'');const del=document.createElement('button');del.textContent='Remove';del.onclick=()=>solveDraftRelations(f,(f.constraints||[]).filter((_,j)=>j!==i));row.append(label,del);list.append(row)});
    const type=$('rel_type');function toggle(){ $('rel_j').closest('.field').hidden=!['parallel','perpendicular','equal'].includes(type.value);$('rel_length').closest('.field').hidden=type.value!=='length'}type.onchange=toggle;toggle();
    $('rel_add').onclick=()=>{const t=type.value,i=readNumber('rel_i'),r={type:t,i};if(['parallel','perpendicular','equal'].includes(t)){r.j=readNumber('rel_j');if(i===r.j){status('Select two different edges',true);return}}if(t==='length')r.value=readNumber('rel_length');if(t==='fixed'){r.x=f.points[i][0];r.y=f.points[i][1]}solveDraftRelations(f,[...(f.constraints||[]),r])};
};
renderForm();draw();

/* Sheet metal feature history and reversible developed view. */
const smTypes=new Set(['sheet_face','sheet_flange','sheet_tab','sheet_slot','sheet_hole','sheet_cut']);
function smPanels(){return model.features.filter(f=>['sheet_face','sheet_flange'].includes(f.type)&&!f.suppressed)}
function smRoot(){return smPanels()[0]}
function startSheetFeature(kind){
    if(draft){status('Finish or cancel the current feature first',true);return}
    const panels=smPanels(),root=panels[0],last=panels.at(-1),active=model.features.filter(f=>!f.suppressed);
    if(kind==='face'&&active.length){status('Start a new sheet metal document first',true);return}
    if(kind!=='face'&&!root){status('Create a Face before adding sheet features',true);return}
    const type='sheet_'+kind;
    const panel=panels.find(f=>f.id===selected)||last;
    draft={id:uid(),type,name:kind[0].toUpperCase()+kind.slice(1)+' '+(active.filter(f=>f.type===type).length+1),length:kind==='face'?60:kind==='flange'?25:10,width:kind==='face'?40:kind==='hole'?6:4,thickness:2,radius:3,k_factor:root?.k_factor??.4,angle:90,panel:panel?.id,edge:'end',position:0,span:8,depth:5,x:panel?(panel.length/2):0,y:0};
    if(kind==='hole')draft.length=6;
    mode='model';renderForm();draw()
}
const smRender=renderForm;
renderForm=function(){
    if(!draft||!smTypes.has(draft.type)){smRender();return}
    const f=draft,typ=f.type,p=$('form'),panels=smPanels();
    let h='<h3>'+escape(f.name)+'</h3>';
    if(typ==='sheet_face')h+='<p>Base rectangular sheet · all dimensions in mm.</p>'+numberFields(f,[['length','Panel tangent length'],['width','Sheet width'],['thickness','Stock thickness'],['k_factor','Default K factor']]);
    else if(typ==='sheet_flange')h+='<p>Full-width flange at the end of the preceding panel. Signed bend angle sets bend direction. Length is tangent-to-edge, not an outside dimension.</p>'+numberFields(f,[['length','Flange tangent length'],['angle','Signed bend angle (°)'],['radius','Inside bend radius'],['k_factor','K factor']]);
    else {
        h+=select('Panel','sm_panel',panels.map(p=>[p.id,p.name]),f.panel);
        if(typ==='sheet_tab')h+=select('Free edge','sm_edge',[['start','Start edge'],['end','End edge'],['left','Left side'],['right','Right side']],f.edge)+numberFields(f,[['position','Edge center position (mm)'],['span','Tab width'],['depth','Tab projection']])+'<p>Start/end positions are measured across the width from center. Side positions are measured along the panel from its starting tangent.</p>';
        else h+=numberFields(f,[['x','Center along panel'],['y','Center across width'],['length',typ==='sheet_hole'?'Diameter':'Cut length'],...(typ==='sheet_hole'?[]:[['width','Cut width']])])+'<p>Through cut on the selected planar panel; geometry must stay clear of bends and edges.</p>'
    }
    p.innerHTML=h+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
    $('apply').onclick=()=>{for(const k of ['length','width','thickness','k_factor','angle','radius','position','span','depth','x','y'])if($('f_'+k))f[k]=readNumber('f_'+k);if($('sm_panel'))f.panel=$('sm_panel').value;if($('sm_edge'))f.edge=$('sm_edge').value;apply(copy(f))};
    $('cancel').onclick=cancel;
};
let sheetViewSerial=0;
async function sheetView(flat){
    if(draft){status('Finish or cancel the current feature first',true);return}
    const source=model,serial=++sheetViewSerial;
    try{
        status(flat?'Developing flat pattern…':'Restoring folded model…');
        const result=await build({...source,sheet_flat_view:flat});
        if(model!==source||serial!==sheetViewSerial||draft)return;
        showMesh(result,true);setView(flat?'top':'iso');status(flat?'Flat Pattern · developed neutral-axis blank':'Folded model restored');
    }catch(e){status(e.message,true)}
}
async function sheetDXF(bends=false){
    try{
        const fmt=bends?'FLAT_DXF_BENDS':'FLAT_DXF';
        const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model,format:fmt})});
        if(!r.ok)throw Error((await r.json()).error);
        download(await r.blob(),bends?'flat-pattern-bends.dxf':'flat-pattern.dxf');status('Developed flat pattern exported')
    }catch(e){status(e.message,true)}
}
async function sheetPatternPanel(){
    if(draft){status('Finish or cancel the current feature first',true);return}
    await sheetView(true);
    if(!mesh.sheet_flat_view)return;
    const q=mesh.sheet,p=$('form');
    let h='<h3>Flat Pattern</h3><p>Developed geometry, not a projected view of the folded part.</p>';
    if(q){h+='<p>Blank size: '+q.bounds.map(fmt).join(' × ')+' mm<br>Stock thickness: '+fmt(q.thickness)+' mm<br>Blank area: '+fmt(q.area)+' mm²</p><h3>Bend table</h3>';
        q.bends.forEach((b,i)=>{h+='<p>Bend '+(i+1)+' · '+fmt(b.angle*180/Math.PI)+'° · R '+fmt(b.radius)+'<br>K '+fmt(b.k_factor)+' · BA '+fmt(b.allowance)+' mm<br>Center from start: '+fmt((b.flat_start+b.flat_end)/2)+' mm</p>'});
        if(!q.bends.length)h+='<p>No bends.</p>';
    }
    p.innerHTML=h+'<div class="actions"><button id="sm_cut_dxf" class="primary">Export Cut DXF</button>'+(q?'<button id="sm_bend_dxf">DXF + Bend Lines</button>':'')+'<button id="sm_back_fold">Refold</button></div>';
    $('sm_cut_dxf').onclick=()=>sheetDXF(false);if($('sm_bend_dxf'))$('sm_bend_dxf').onclick=()=>sheetDXF(true);$('sm_back_fold').onclick=async()=>{await sheetView(false);renderForm()}
}
$('flat_export').onclick=()=>sheetDXF(false);
const smShow=showMesh;
showMesh=function(data,doFit=false){smShow(data,doFit);const tag=document.querySelector('.stats .tag');if(data.sheet_flat_view&&tag)tag.textContent='SHEET METAL / DEVELOPED BLANK';else if(data.sheet&&tag)tag.textContent='SHEET METAL / FOLDED MODEL'};
renderForm();draw();

/* One reconstruction from many viewpoints, never independent single-image meshes. */
async function multiCall(body){const r=await fetch('/api/multiview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||'Multi-view reconstruction failed');return d}
function multiRead(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('Cannot read '+file.name));r.readAsDataURL(file)})}
function multiViewPanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,p=$('form');
    p.innerHTML='<h3>Multi-View Reconstruction</h3><p>Reconstruct one shared surface from overlapping views. For a person, keep the same pose and move the camera around the subject. No face or body retouching.</p>'+
        select('Source','mv_kind',[['photos','Multiple photographs'],['video','Video frames']],'photos')+
        '<div class="field" id="mv_photos_field"><label for="mv_photos">8–48 PNG/JPEG images · 48 MB total</label><input id="mv_photos" type="file" accept="image/png,image/jpeg" multiple></div>'+
        '<div class="field" id="mv_video_field" hidden><label for="mv_video">Video · 64 MB, up to 3 minutes</label><input id="mv_video" type="file" accept=".mp4,.mov,.avi,.mkv,.webm"></div>'+
        field('Sample frame count','mv_frames',32)+
        '<p id="mv_engine">Checking local engine…</p><label><input type="checkbox" id="mv_accept"> Allow estimated 3D surface. Exact likeness, scale and unseen details are not guaranteed.</label>'+
        '<div class="actions"><button id="mv_inspect">Inspect Views</button><button id="mv_run" class="primary" disabled>Reconstruct</button><button id="mv_close">Close</button></div><div id="mv_receipt" role="status"></div><div id="mv_actions" class="actions" hidden><button id="mv_insert">Insert Mesh Body</button><button id="mv_export">Export GLB</button><button id="mv_report">Export Receipt</button></div>';
    const marker=$('mv_receipt');let serial=0,configured=false,busy=false,result=null;
    const active=()=>model===base&&$('mv_receipt')===marker&&!draft;
    const report=m=>{if(active())marker.textContent=m};
    function buttons(){if(!active())return;$('mv_inspect').disabled=busy;$('mv_run').disabled=busy||!configured||!$('mv_accept').checked;$('mv_close').disabled=busy;for(const id of ['mv_kind','mv_photos','mv_video','mv_frames','mv_accept'])$(id).disabled=busy}
    function clear(){serial++;result=null;$('mv_actions').hidden=true;report('');buttons()}
    function toggle(){const v=$('mv_kind').value==='video';$('mv_photos_field').hidden=v;$('mv_video_field').hidden=!v;$('mv_frames').closest('.field').hidden=!v;clear()}
    $('mv_kind').onchange=toggle;$('mv_photos').onchange=clear;$('mv_video').onchange=clear;$('mv_frames').onchange=clear;$('mv_accept').onchange=buttons;$('mv_close').onclick=()=>{serial++;renderForm();draw()};toggle();
    multiCall({operation:'status'}).then(d=>{if(active()){configured=d.configured;$('mv_engine').textContent=configured?'COLMAP executable detected. Dense CUDA support is tested during reconstruction.':'COLMAP not installed. View inspection still works; install CUDA-enabled COLMAP for reconstruction.';buttons()}}).catch(e=>{if(active())$('mv_engine').textContent=e.message});
    async function request(op){
        if(busy||!active())return;const id=++serial;busy=true;buttons();$('mv_actions').hidden=true;result=null;
        try{
            const kind=$('mv_kind').value,body={operation:op,source_kind:kind,allow_estimate:$('mv_accept').checked};
            if(kind==='photos'){const files=[...$('mv_photos').files];if(files.length<8||files.length>48||files.some(f=>f.size>10000000)||files.reduce((a,f)=>a+f.size,0)>48000000)throw Error('Select 8–48 images, max 10 MB each and 48 MB total');body.images=[];for(const f of files)body.images.push(await multiRead(f))}
            else{const file=$('mv_video').files[0];if(!file||file.size>64000000)throw Error('Choose a video under 64 MB');body.extension=file.name.split('.').at(-1).toLowerCase();body.frame_count=readNumber('mv_frames');body.video=await multiRead(file)}
            if(!active()||id!==serial)return;
            report(op==='inspect'?'Extracting and validating views…':'Registering cameras and reconstructing dense surface locally…');
            const d=await multiCall(body);if(!active()||id!==serial)return;
            if(op==='inspect'){report(d.count+' distinct views. '+(kind==='video'?'Sampled decoded frames; original video unchanged.':'Original photo bytes unchanged.'));return}
            result=d;report('Registered '+d.registered_views+' / '+d.views.length+' views. '+d.triangles.toLocaleString()+' triangles. '+(d.positive_volume?'Closed positive-volume mesh.':'Surface requires repair before printing.')+' Scale is not calibrated.');
            $('mv_actions').hidden=false;$('mv_insert').disabled=!d.native_import;
            if(!d.native_import)marker.textContent+=' Exceeds native mesh import limits; export GLB.';
        }catch(e){if(active()&&id===serial)report(e.message)}
        finally{busy=false;buttons()}
    }
    $('mv_inspect').onclick=()=>request('inspect');$('mv_run').onclick=()=>request('reconstruct');
    $('mv_export').onclick=()=>{if(result&&active())download(new Blob([Uint8Array.from(atob(result.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'multi-view.glb')};
    $('mv_report').onclick=()=>{if(result&&active()){const {glb,...receipt}=result;download(new Blob([JSON.stringify(receipt,null,2)],{type:'application/json'}),'multi-view-receipt.json')}};
    $('mv_insert').onclick=async()=>{if(!result?.native_import||!active())return;const d=result;await insertMeshData(d.glb,'glb','Multi-View Mesh',d.artifact_sha256,d.source_sha256);if(draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){const {glb,...receipt}=d;draft.reconstruction=receipt}};
}
renderForm();draw();


async function interchangeCall(body){
    const response=await fetch('/api/interchange',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const result=await response.json();if(!response.ok)throw Error(result.error);return result;
}
function importCADPanel(){
    if(draft){status('Finish or cancel the current command first',true);return}
    if(model.features.length){status('Import into a new part document to preserve the current feature history',true);return}
    $('form').innerHTML='<h3>Import CAD / Mesh</h3><p>STEP, IGES and BREP retain native solid geometry. STL, OBJ, PLY, OFF and GLB can remain mesh bodies or convert to faceted STEP solids (maximum 2,000 triangles).</p><div class="field"><label>Source file</label><input id="cad_file" type="file" accept=".step,.stp,.iges,.igs,.brep,.stl,.obj,.ply,.off,.glb"></div>'+
        select('Mesh input units','cad_unit',[['mm','Millimeters'],['in','Inches'],['cm','Centimeters'],['m','Meters']],'mm')+
        select('Mesh import mode','cad_mode',[['mesh','Organic mesh body'],['solid','Convert to native faceted STEP solid']],'mesh')+
        '<p>Mesh units must match the source. GLB convention is meters. Native solid files use their declared units. Faceted conversion does not recover analytic curves or original feature history.</p><div class="actions"><button class="primary" id="cad_load">Import</button><button id="cad_cancel">Cancel</button></div><p id="cad_result"></p>';
    const base=model,marker=$('cad_load');
    $('cad_cancel').onclick=renderForm;
    $('cad_file').onchange=()=>{if($('cad_file').files[0]?.name.toLowerCase().endsWith('.glb'))$('cad_unit').value='m'};
    marker.onclick=async()=>{
        try{
            const file=$('cad_file').files[0];if(!file||file.size>8000000)throw Error('Choose a supported file under 8 MB');
            marker.disabled=true;$('cad_result').textContent='Importing and validating source…';
            const result=await interchangeCall({operation:'import',source:await sourceBase64(file),format:file.name.split('.').at(-1),mode:$('cad_mode').value,unit:$('cad_unit').value});
            if(model!==base||$('cad_load')!==marker)return;
            const feature={...result.feature,id:uid(),name:file.name,import_receipt:result.receipt};
            if(await commit({version:1,features:[feature]},feature.id)){documentName=file.name.replace(/\.[^.]+$/,'');$('docname').textContent=documentName;status('Import verified and ready for modeling')}
        }catch(e){if($('cad_load')===marker){$('cad_result').textContent=e.message;status(e.message,true)}}
        finally{marker.disabled=false}
    };
}
function convertMeshSolidPanel(){
    if(draft){status('Finish or cancel the current command first',true);return}
    const f=activeMeshBody();
    if(!f||model.features.length!==1){status('Conversion requires a standalone mesh part. Preserve hybrid documents separately.',true);return}
    const base=model;
    $('form').innerHTML='<h3>Convert Mesh to STEP</h3><p>Convert a closed mesh of at most 2,000 triangles into a validated faceted B-rep. Coplanar faces are merged. Original mesh bytes remain embedded. No analytic surface fitting is claimed.</p><div class="actions"><button class="primary" id="convert_mesh">Convert</button><button id="convert_cancel">Cancel</button></div><p id="convert_result"></p>';
    const marker=$('convert_mesh');$('convert_cancel').onclick=renderForm;
    marker.onclick=async()=>{try{marker.disabled=true;$('convert_result').textContent='Sewing and validating solid…';
        const result=await interchangeCall({operation:'convert_mesh_body',body:f});
        if(model!==base||$('convert_mesh')!==marker)return;
        const feature={...result.feature,id:f.id,name:f.name+' (converted solid)',import_receipt:result.receipt};
        if(await commit({...model,features:[feature]},feature.id))status('Native STEP solid created; source preserved')
    }catch(e){if($('convert_mesh')===marker){$('convert_result').textContent=e.message;status(e.message,true)}}finally{marker.disabled=false}};
}
const interchangeRender=renderForm;
renderForm=function(){
    if(draft?.type==='imported_solid'){
        const f=draft;
        $('form').innerHTML='<h3>'+escape(f.name)+'</h3><p>Imported '+(f.faceted?'faceted':'native')+' solid. Add new CAD features to modify the body. Original upstream parametric history is not reconstructed.</p><div class="actions"><button id="import_step">Export Imported STEP</button><button id="import_original">Export Original Source</button><button id="cancel">Close</button></div>';
        $('import_step').onclick=()=>download(new Blob([Uint8Array.from(atob(f.source),c=>c.charCodeAt(0))]),'imported.step');
        $('import_original').onclick=()=>download(new Blob([Uint8Array.from(atob(f.original_source||f.source),c=>c.charCodeAt(0))]),'original.'+(f.original_format||'step'));
        $('cancel').onclick=cancel;return
    }
    interchangeRender();
};

renderForm();draw();


function createMold(){
    if(draft){status('Finish or cancel the current command first',true);return}
    const existing=model.features.find(f=>f.type==='mold');
    if(existing){edit(existing);return}
    if(!mesh.properties||model.features.some(f=>!f.suppressed&&(f.type==='component'||f.type==='sheet_metal'||f.type.startsWith('sheet_')))){
        status('Create a solid or closed mesh part before generating a mold',true);return
    }
    apply({id:uid(),type:'mold',name:'Casting Mold',axis:'Z',piece:'both',wall:10,split_fraction:.5,gap:10,clearance:0,allowance_percent:0});
}
const moldRender=renderForm;
renderForm=function(){
    if(draft?.type==='mold'){
        const f=draft,organic=Boolean(activeMeshBody());
        $('form').innerHTML='<h3>Casting Mold</h3><p>Associative negative of the preceding part geometry. Edit the original features and both mold halves regenerate.</p>'+
            select('Parting axis','mold_axis',axisOptions,f.axis)+
            field('Stock wall (mm)','mold_wall',f.wall)+
            field('Split position (% of source extent)','mold_split',100*f.split_fraction)+
            select('Output','mold_piece',[['both','Both halves'],['lower','Lower half'],['upper','Upper half']],f.piece)+
            field('Half separation (mm)','mold_gap',f.gap)+
            (organic?'<p>Organic mesh: use scale allowance; uniform surface offset requires B-rep.</p>':field('Cavity clearance (mm)','mold_clearance',f.clearance))+
            field('Linear scale allowance (%)','mold_allowance',f.allowance_percent)+
            '<p>Automatic cavity and stock only. Parting suitability, undercuts, sprues, vents and registration are not automatically resolved.</p><div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
        $('apply').onclick=()=>{f.axis=$('mold_axis').value;f.piece=$('mold_piece').value;f.wall=readNumber('mold_wall');f.split_fraction=readNumber('mold_split')/100;f.gap=readNumber('mold_gap');f.clearance=organic?0:readNumber('mold_clearance');f.allowance_percent=readNumber('mold_allowance');apply(copy(f))};
        $('cancel').onclick=cancel;return;
    }
    moldRender();
};

renderForm();draw();


// SpaceMouse: native HID snapshots; viewport-only movement, no model mutations.
const spaceSettings={enabled:false,pan:1,zoom:1,rotation:1,deadzone:.06,range:350,horizon:false,sign:[1,1,1,1,1,1],neutral:[0,0,0,0,0,0],buttons:['none','none']};
const spaceUnit=a=>{const n=Math.hypot(...a);return n>1e-12?a.map(x=>x/n):null};
function rotateSpaceView(local,horizon){
    const b=basis(),angle=Math.hypot(...local);
    if(angle<1e-10)return;
    const axis=spaceUnit(b[0].map((_,i)=>b[0][i]*local[0]+b[1][i]*local[1]+b[2][i]*local[2]));
    if(!axis)return;
    const ca=Math.cos(angle),sa=Math.sin(angle);
    const rotate=v=>{const k=cross(axis,v),d=dot(axis,v);return v.map((x,i)=>x*ca+k[i]*sa+axis[i]*d*(1-ca))};
    const depth=spaceUnit(rotate(b[2]));
    let right=spaceUnit(cross(rotate(b[1]),depth));
    if(horizon){
        // Keep world Z upright unless looking directly down the pole.
        const horizontal=spaceUnit(cross([0,0,1],depth));
        if(horizontal&&Math.hypot(depth[0],depth[1])>.015)right=horizontal;
    }
    if(!depth||!right)return;
    view.ndofBasis=[right,spaceUnit(cross(depth,right)),depth];
}
function spaceMouseStep(raw,dt,settings=spaceSettings,sketch=mode==='sketch'){
    if(!Array.isArray(raw)||raw.length!==6||raw.some(x=>!Number.isFinite(x)))return false;
    if(!Number.isFinite(dt)||dt<=0)return false;
    dt=Math.min(dt,.05);
    const a=raw.map((x,i)=>{
        const v=Math.max(-1,Math.min(1,(x-settings.neutral[i])/settings.range))*settings.sign[i];
        return Math.sign(v)*Math.max(0,(Math.abs(v)-settings.deadzone)/(1-settings.deadzone));
    });
    const [tx,ty,tz,rx,ry,rz]=a;
    if(!a.some(Boolean))return false;
    const size=Math.min(W(),H());
    view.px+=tx*size*settings.pan*.75*dt;
    view.py-=tz*size*settings.pan*.75*dt;
    view.zoom=Math.max(.02,Math.min(500,view.zoom*Math.exp(-ty*settings.zoom*1.8*dt)));
    if(!sketch)rotateSpaceView([rx*settings.rotation*1.7*dt,rz*settings.rotation*1.7*dt,settings.horizon?0:-ry*settings.rotation*1.7*dt],settings.horizon);
    return true;
}
(()=>{
    const header=document.querySelector('header'),button=document.createElement('button');
    button.id='spacemouse';button.textContent='SpaceMouse';button.title='Six-axis navigation settings';
    header.append(button);
    const panel=document.createElement('div');
    panel.id='spacemouse_settings';panel.hidden=true;
    panel.style.cssText='position:fixed;right:16px;top:56px;z-index:1000;background:#20292e;color:#dbe5e7;border:1px solid #54636b;padding:14px;width:310px;max-width:calc(100vw - 32px);max-height:80vh;overflow:auto;box-shadow:0 8px 24px #0008;';
    panel.innerHTML='<h3>SpaceMouse navigation</h3><p id="space_status">Disabled</p><label><input type="checkbox" id="space_enable"> Enable native SpaceMouse</label>'+
        field('Pan speed','space_pan',1)+field('Zoom speed','space_zoom',1)+field('Rotation speed','space_rotation',1)+
        field('Dead zone (0–40%)','space_deadzone',6)+field('Raw full-scale range','space_range',350)+
        '<label><input type="checkbox" id="space_horizon"> Horizon lock</label><p>Invert physical axes:</p>'+
        ['X','Y','Z','Rx','Ry','Rz'].map((k,i)=>'<label style="display:inline-block;margin-right:9px"><input type="checkbox" id="space_inv_'+i+'">'+k+'</label>').join('')+
        select('Button 1','space_button_0',[['none','None'],['fit','Zoom All'],['iso','Isometric'],['front','Front'],['top','Top']],'none')+
        select('Button 2','space_button_1',[['none','None'],['fit','Zoom All'],['iso','Isometric'],['front','Front'],['top','Top']],'none')+
        '<p>Sketch mode permits pan and zoom only. Leave buttons unmapped if the vendor driver handles them.</p><div class="actions"><button id="space_calibrate">Zero center</button><button id="space_close">Close</button></div>';
    document.body.append(panel);
    button.onclick=()=>{panel.hidden=!panel.hidden};
    $('space_close').onclick=()=>{panel.hidden=true;c.focus()};
    let latest=null,lastTime=0,previous=null,inFlight=false,epoch=0,timer=null;
    const stateText=t=>{$('space_status').textContent=t;button.title=t};
    const reset=()=>{latest=null;lastTime=0;previous=null;epoch++};
    $('space_enable').onchange=()=>{
        spaceSettings.enabled=$('space_enable').checked;clearTimeout(timer);reset();
        stateText(spaceSettings.enabled?'Looking for SpaceMouse…':'Disabled');
        if(spaceSettings.enabled)tick();
    };
    const bounded=(id,lo,hi,old)=>{const value=readNumber(id);return Number.isFinite(value)?Math.max(lo,Math.min(hi,value)):old};
    function settings(){
        for(const key of ['pan','zoom','rotation'])spaceSettings[key]=bounded('space_'+key,.1,5,spaceSettings[key]);
        spaceSettings.range=bounded('space_range',100,2048,spaceSettings.range);
        spaceSettings.deadzone=bounded('space_deadzone',0,40,spaceSettings.deadzone*100)/100;
        spaceSettings.horizon=$('space_horizon').checked;
        for(let i=0;i<6;i++)spaceSettings.sign[i]=$('space_inv_'+i).checked?-1:1;
        for(let i=0;i<2;i++)spaceSettings.buttons[i]=$('space_button_'+i).value;
    }
    panel.addEventListener('change',settings);
    $('space_calibrate').onclick=()=>{
        if(!latest||latest.status!=='connected'){stateText('Connect device before calibration');return}
        if(latest.axes.some(x=>Math.abs(x)>spaceSettings.range*.2)){stateText('Release the cap before zeroing');return}
        spaceSettings.neutral=latest.axes.map((x,i)=>latest.fresh?.[i]?x:0);stateText('Center calibrated');c.focus()
    };
    function active(){
        return spaceSettings.enabled&&document.visibilityState==='visible'&&document.hasFocus()&&
            !['INPUT','SELECT','TEXTAREA'].includes(document.activeElement?.tagName)&&!drag;
    }
    window.addEventListener('blur',reset);document.addEventListener('visibilitychange',reset);
    async function tick(){
        if(inFlight||!spaceSettings.enabled)return;
        inFlight=true;
        const token=epoch;
        try{
            if(!active()){previous=null;lastTime=0;return}
            const response=await fetch('/api/spacemouse',{headers:{'X-EZCAD-Navigation':'1'},cache:'no-store'});
            if(!response.ok)throw Error('Native SpaceMouse endpoint unavailable');
            const sample=await response.json();
            if(token!==epoch||!active())return;
            latest=sample;
            if(sample.status!=='connected'){
                const names={hidapi_unavailable:'Native HID runtime unavailable',not_found:'No supported SpaceMouse detected',unavailable:'Device unavailable; retrying',idle:'Looking for SpaceMouse…'};
                stateText(names[sample.status]||'Looking for SpaceMouse…');previous=null;lastTime=0;return
            }
            stateText('Connected: '+sample.device);
            const now=performance.now(),dt=lastTime?(now-lastTime)/1000:0;lastTime=now;
            if(previous&&previous.generation===sample.generation&&mode!=='sketch'){
                for(let i=0;i<2;i++)if(sample.presses[i]>previous.presses[i]){
                    const command=spaceSettings.buttons[i];
                    if(command==='fit')fit();else if(['iso','front','top'].includes(command))setView(command)
                }
            }
            previous=sample;
            if(spaceMouseStep(sample.axes.map((x,i)=>sample.fresh?.[i]?x:spaceSettings.neutral[i]),dt))draw();
        }catch(e){if(token===epoch){stateText(e.message);previous=null;lastTime=0}}
        finally{inFlight=false;if(spaceSettings.enabled){clearTimeout(timer);timer=setTimeout(tick,33)}}
    }
    // Hosted browser demo has no native endpoint and must never start HID polling.
    if(!['localhost','127.0.0.1','[::1]'].includes(location.hostname)&&location.protocol!=='file:'){
        button.disabled=true;button.title='Available in desktop EZ-CAD only';
    }
})();


// Viewport preferences affect display only, never native geometry or export.
var viewportPrefs={style:'edges',quality:'light',navigation:'inventor',grid:true,axes:true,cursorZoom:true,reverseZoom:false};
const viewStyles=[['edges','Shaded with Edges'],['shaded','Shaded'],['wire','Wireframe'],['hlr','Hidden Lines Removed'],['hlv','Hidden Lines Visible'],['hiddenedges','Shaded with Hidden Edges'],['technical','Technical Illustration'],['meshwire','Mesh Wireframe']];
let edgeCache=new WeakMap();
function displayEdges(data,style){
    if(style!=='meshwire'&&data.edges?.length)return data.edges;
    if(style==='shaded')return [];
    let cache=edgeCache.get(data);
    if(!cache){cache={};edgeCache.set(data,cache)}
    const key=style==='meshwire'?'all':'crease';
    if(cache[key])return cache[key];
    const pairs=new Map(),vertices=data.vertices;
    for(const t of data.triangles){
        const normal=spaceUnit(cross(sub(vertices[t[1]],vertices[t[0]]),sub(vertices[t[2]],vertices[t[0]])));
        for(let i=0;i<3;i++){
            const a=Math.min(t[i],t[(i+1)%3]),b=Math.max(t[i],t[(i+1)%3]),id=a+':'+b;
            const prev=pairs.get(id);
            if(prev){prev.count++;if(normal&&prev.normal&&dot(normal,prev.normal)<.819152)prev.crease=true}
            else pairs.set(id,{a,b,normal,count:1,crease:false})
        }
    }
    const lines=[];
    for(const p of pairs.values())if(key==='all'||p.crease||p.count!==2)lines.push([vertices[p.a],vertices[p.b]]);
    cache[key]=lines;return lines;
}
function cadDragMode(e){
    if(viewportPrefs.navigation==='solidworks')return e.shiftKey?'zoom':e.ctrlKey?'pan':'orbit';
    return e.shiftKey?'orbit':'pan';
}
function cadWheel(e){
    const [x,y]=loc(e),old=view.zoom;
    view.zoom=Math.max(.02,Math.min(500,old*Math.exp(-e.deltaY*.001*(viewportPrefs.reverseZoom?-1:1))));
    if(viewportPrefs.cursorZoom){
        const ratio=view.zoom/old;
        view.px=x-W()/2-(x-W()/2-view.px)*ratio;
        view.py=y-H()/2-(y-H()/2-view.py)*ratio;
    }
    draw();
}

// Offscreen WebGL renderer. Projection matches the CAD viewport's picking
// convention. No external scripts, network calls, or geometry modification.
class CADGraphics {
    constructor(){
        this.canvas=document.createElement('canvas');
        this.gl=this.canvas.getContext('webgl2',{alpha:true,antialias:false,premultipliedAlpha:false,preserveDrawingBuffer:true});
        const gl=this.gl;if(!gl)throw Error('WebGL 2 unavailable');
        const shader=(type,src)=>{
            const sh=gl.createShader(type);gl.shaderSource(sh,src);gl.compileShader(sh);
            if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
            return sh
        };
        const vs=shader(gl.VERTEX_SHADER,'#version 300 es\nprecision highp float;in vec3 p;in vec3 col;in vec3 normal;uniform vec3 right,up,depth,center;uniform vec2 screen,pan;uniform float zoom,range,bias,ground;uniform bool shadow;out vec3 color;out vec3 n;void main(){vec3 q=p;if(shadow){float h=max(0.0,q.z-ground);q.xy+=h*vec2(.48,.65);q.z=ground;}q-=center;vec2 xy=vec2(dot(q,right),dot(q,up))*zoom+vec2(pan.x,-pan.y);gl_Position=vec4(2.0*xy/screen,-dot(q,depth)/range+bias,1.0);color=col;n=normal;}');
        const fs=shader(gl.FRAGMENT_SHADER,'#version 300 es\nprecision highp float;in vec3 color;in vec3 n;uniform int pass;uniform bool highQuality;uniform bool technical;out vec4 pixel;void main(){if(pass==1){pixel=vec4(.19,.25,.28,1.);return;}if(pass==2){pixel=vec4(.05,.06,.07,.30);return;}vec3 base=technical?vec3(.84,.86,.87):color;vec3 normal=normalize(n);vec3 light=normalize(vec3(-.35,-.6,.72));float tone=.55+.43*max(0.,dot(normal,light));if(highQuality){float spec=pow(max(0.,dot(normal,normalize(light+vec3(.0,-.5,.8)))),24.);pixel=vec4(clamp(base*tone+vec3(.17*spec),0.,1.),1.);}else pixel=vec4(base*tone,1.);}');
        const program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
        gl.deleteShader(vs);gl.deleteShader(fs);this.program=program;
        this.uniform={};for(const k of ['right','up','depth','center','screen','pan','zoom','range','bias','ground','shadow','pass','highQuality','technical'])this.uniform[k]=gl.getUniformLocation(program,k);
        this.attributes=['p','col','normal'].map(k=>gl.getAttribLocation(program,k));
        this.surface=gl.createBuffer();this.lines=gl.createBuffer();this.data=null;this.lineStyle=null;
    }
    upload(data,style){
        const gl=this.gl;
        if(this.data!==data){
            const buffer=new Float32Array(data.triangles.length*27);let k=0;
            for(let i=0;i<data.triangles.length;i++){
                const t=data.triangles[i],v=t.map(j=>data.vertices[j]),n=spaceUnit(cross(sub(v[1],v[0]),sub(v[2],v[0])))||[0,0,1],col=(data.face_colors?.[i]||[154,179,188]).map(x=>x/255);
                for(const p of v){buffer.set(p,k);buffer.set(col,k+3);buffer.set(n,k+6);k+=9}
            }
            gl.bindBuffer(gl.ARRAY_BUFFER,this.surface);gl.bufferData(gl.ARRAY_BUFFER,buffer,gl.STATIC_DRAW);this.surfaceCount=buffer.length/9;
            this.data=data;this.lineStyle=null;
        }
        if(this.lineStyle!==style){
            const paths=style==='shaded'?[]:displayEdges(data,style);let count=0;
            for(const p of paths)count+=Math.max(0,p.length-1)*2;
            const buffer=new Float32Array(count*9);let k=0;
            for(const path of paths)for(let i=1;i<path.length;i++)for(const p of [path[i-1],path[i]]){
                buffer.set(p,k);buffer[k+8]=1;k+=9
            }
            gl.bindBuffer(gl.ARRAY_BUFFER,this.lines);gl.bufferData(gl.ARRAY_BUFFER,buffer,gl.STATIC_DRAW);this.lineCount=count;this.lineStyle=style;
        }
    }
    bind(buffer){
        const gl=this.gl;gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        this.attributes.forEach((a,i)=>{gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,3,gl.FLOAT,false,36,i*12)});
    }
    frame(data,camera,w,h,opts={}){
        const gl=this.gl;if(gl.isContextLost())throw Error('Graphics context lost');
        w=Math.max(1,Math.floor(w));h=Math.max(1,Math.floor(h));
        if(this.canvas.width!==w||this.canvas.height!==h){this.canvas.width=w;this.canvas.height=h}
        const style=opts.style||'shaded';this.upload(data,style);
        const u=this.uniform,b=camera.basis,center=camera.center;
        const radius=Math.max(1,...(data.properties?.bounds||[100]))*4;
        gl.viewport(0,0,w,h);gl.useProgram(this.program);
        gl.clearColor(0,0,0,0);gl.clearDepth(1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
        gl.disable(gl.BLEND);gl.disable(gl.CULL_FACE);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(true);
        gl.uniform3fv(u.right,b[0]);gl.uniform3fv(u.up,b[1]);gl.uniform3fv(u.depth,b[2]);gl.uniform3fv(u.center,center);
        gl.uniform2f(u.screen,w,h);gl.uniform2f(u.pan,camera.px,camera.py);
        gl.uniform1f(u.zoom,camera.zoom);gl.uniform1f(u.range,radius);
        gl.uniform1i(u.technical,style==='technical'?1:0);gl.uniform1i(u.highQuality,opts.high?1:0);
        this.bind(this.surface);gl.uniform1f(u.bias,0);
        if(opts.shadows){
            let ground=Infinity;for(const p of data.vertices)ground=Math.min(ground,p[2]);
            gl.uniform1f(u.ground,ground);gl.uniform1i(u.shadow,1);gl.uniform1i(u.pass,2);
            gl.disable(gl.DEPTH_TEST);gl.depthMask(false);gl.drawArrays(gl.TRIANGLES,0,this.surfaceCount);
            gl.enable(gl.DEPTH_TEST);gl.depthMask(true);
        }
        gl.uniform1i(u.shadow,0);gl.uniform1i(u.pass,0);gl.drawArrays(gl.TRIANGLES,0,this.surfaceCount);
        if(this.lineCount){
            this.bind(this.lines);gl.uniform1i(u.pass,1);
            gl.uniform1f(u.bias,-Math.max(.00001,1.2/camera.zoom/radius));
            gl.drawArrays(gl.LINES,0,this.lineCount)
        }
        return this.canvas;
    }
}
let viewportGPU=null,viewportGPUFailed=false;
const cpuRaster=rasterSolid;
rasterSolid=function(vs,triangles,b){
    const style=viewportPrefs.style;
    if(style==='wire'||style==='meshwire'){
        for(const path of displayEdges(mesh,style)){
            const points=path.map(p=>project(p,b));
            for(let i=1;i<points.length;i++)line(points[i-1],points[i],'#bed3da');
        }return
    }
    if(viewportPrefs.quality!=='light'&&['edges','shaded','technical'].includes(style)&&!viewportGPUFailed){
        try{
            viewportGPU=viewportGPU||new CADGraphics();
            const img=viewportGPU.frame(mesh,{basis:b,center:view.center,px:view.px,py:view.py,zoom:view.zoom},W(),H(),{style,high:viewportPrefs.quality==='high'});
            ctx.drawImage(img,0,0,W(),H());return;
        }catch(e){viewportGPUFailed=true;status('GPU unavailable; using lightweight renderer')}
    }
    cpuRaster(vs,triangles,b);
};
(()=>{
    const host=document.querySelector('.viewcontrols'),wrap=document.createElement('div');
    wrap.style.cssText='grid-column:span 2;display:flex;flex-direction:column;gap:4px;margin-top:4px';
    wrap.innerHTML='<button id="viewport_display">Display ▾</button><button id="viewport_fit">Zoom All</button><button id="viewport_home">Home</button>';
    host.append(wrap);
    $('viewport_fit').onclick=fit;$('viewport_home').onclick=()=>{setView('iso');fit()};
    const panel=document.createElement('div');
    panel.id='viewport_settings';panel.hidden=true;
    panel.style.cssText='position:absolute;right:124px;top:15px;z-index:30;width:245px;background:#20292e;border:1px solid #54636b;padding:12px;box-shadow:0 8px 24px #0008';
    panel.innerHTML='<h3>Display & Navigation</h3>'+
        select('Visual style','view_style',viewStyles,viewportPrefs.style)+
        select('Graphics quality','view_quality',[['light','Lightweight (CPU)'],['gpu','GPU accelerated'],['high','GPU enhanced lighting']],'light')+
        select('Navigation profile','view_navigation',[['inventor','Inventor'],['solidworks','SolidWorks']],'inventor')+
        '<label><input type="checkbox" id="view_grid" checked> Model grid</label><br><label><input type="checkbox" id="view_axes" checked> Origin axes</label><br><label><input type="checkbox" id="view_cursor" checked> Zoom toward cursor</label><br><label><input type="checkbox" id="view_reverse"> Reverse wheel zoom</label><p id="view_backend"></p><button id="view_close">Close</button>';
    document.querySelector('.viewport').append(panel);
    $('viewport_display').onclick=()=>{panel.hidden=!panel.hidden};
    $('view_close').onclick=()=>{panel.hidden=true;c.focus()};
    panel.addEventListener('change',()=>{
        viewportPrefs.style=$('view_style').value;viewportPrefs.quality=$('view_quality').value;viewportPrefs.navigation=$('view_navigation').value;
        viewportPrefs.grid=$('view_grid').checked;viewportPrefs.axes=$('view_axes').checked;
        viewportPrefs.cursorZoom=$('view_cursor').checked;viewportPrefs.reverseZoom=$('view_reverse').checked;
        viewportGPUFailed=false;draw();
        $('view_backend').textContent=viewportPrefs.quality==='light'?'Lightweight display':viewportGPUFailed?'GPU unavailable; CPU fallback':['hlr','hlv','hiddenedges','wire','meshwire'].includes(viewportPrefs.style)?'CPU line display':'WebGL accelerated';
        $('hint').textContent=viewportPrefs.navigation==='inventor'?'Wheel: zoom · MMB: pan · Shift + MMB: orbit · Double MMB: fit':'Wheel: zoom · MMB: orbit · Ctrl + MMB: pan · Shift + MMB: zoom';
    });
})();
draw();


// Separate presentation workspace, using a snapshot of the visible geometry.
(()=>{
    const button=document.createElement('button');button.id='render_workspace';button.textContent='Render';document.querySelector('header').append(button);
    const dialog=document.createElement('dialog');dialog.id='render_dialog';
    dialog.style.cssText='width:min(1100px,95vw);max-height:94vh;background:#171e23;color:#e1e8eb;border:1px solid #56656c;padding:16px';
    dialog.innerHTML='<div style="display:flex;align-items:center;gap:10px"><h2 style="margin:0">Render workspace</h2><span class="spacer"></span><button id="render_close">Close</button></div>'+
        '<div style="display:grid;grid-template-columns:235px minmax(0,1fr);gap:16px;margin-top:12px"><div>'+
        '<label><input type="checkbox" id="render_shadows"> Ground shadows</label><p><label><input type="checkbox" id="render_background" checked> Background</label></p>'+
        select('Background type','render_bg_type',[['studio','Studio gradient'],['image','Custom image'],['panorama','360° equirectangular']],'studio')+
        '<div class="field"><label>Custom background · PNG / JPEG / WebP</label><input id="render_bg_file" type="file" accept="image/png,image/jpeg,image/webp"></div>'+
        field('Panorama rotation (degrees)','render_yaw',0)+
        '<p>Quick: 960 × 640, one sample. Full: 1280 × 854, 16 progressive antialiasing samples.</p>'+
        '<div class="actions"><button class="primary" id="render_quick">Quick Render</button><button id="render_full">Full Progressive Render</button></div>'+
        '<div class="actions"><button id="render_stop" disabled>Stop</button><button id="render_save" disabled>Save PNG</button></div><p id="render_status" role="status">Ready</p></div>'+
        '<div style="min-width:0;background:repeating-conic-gradient(#263039 0% 25%,#1d252a 0% 50%) 50% / 24px 24px"><canvas id="render_canvas" width="960" height="640" style="width:100%;height:auto"></canvas></div></div>'+
        '<p style="color:#91a1aa;margin-bottom:0">Local raster rendering with optional projected ground shadows. Panorama is a visual environment, not HDR lighting or a VR headset mode.</p>';
    document.body.append(dialog);
    const canvas=$('render_canvas'),out=canvas.getContext('2d');
    let snapshot=null,image=null,renderer=null,serial=0,busy=false,loadSerial=0;
    const message=s=>{$('render_status').textContent=s};
    const setBusy=v=>{busy=v;$('render_quick').disabled=v;$('render_full').disabled=v;$('render_stop').disabled=!v};
    function cancelRender(){serial++;setBusy(false)}
    button.onclick=()=>{
        if(mode==='sketch'||!mesh.triangles.length){status('Finish sketch and create a model before rendering',true);return}
        snapshot={data:mesh,basis:basis().map(v=>v.slice()),center:(mesh.properties?.center||view.center).slice()};
        canvas.width=960;canvas.height=640;$('render_save').disabled=true;message('Ready');dialog.showModal();
    };
    $('render_close').onclick=()=>{cancelRender();dialog.close()};
    dialog.addEventListener('cancel',cancelRender);
    $('render_stop').onclick=()=>{cancelRender();message('Stopped; current completed preview retained')};
    $('render_bg_file').onchange=async()=>{
        const id=++loadSerial;image=null;
        try{
            const file=$('render_bg_file').files[0];
            if(!file)return;
            if(file.size>20000000||!['image/png','image/jpeg','image/webp'].includes(file.type))throw Error('Choose a PNG, JPEG or WebP under 20 MB');
            const img=await createImageBitmap(file);
            try{
                if(id!==loadSerial)return;
                if(img.width*img.height>40000000)throw Error('Background exceeds 40 megapixels');
                const scale=Math.min(1,4096/img.width,4096/img.height),c=document.createElement('canvas');
                c.width=Math.max(1,Math.round(img.width*scale));c.height=Math.max(1,Math.round(img.height*scale));
                c.getContext('2d').drawImage(img,0,0,c.width,c.height);image=c;
                if($('render_bg_type').value==='studio')$('render_bg_type').value='image';
                message('Background loaded locally');
            }finally{img.close()}
        }catch(e){if(id===loadSerial)message(e.message)}
    };
    function background(w,h,opts,b){
        const bg=document.createElement('canvas');bg.width=w;bg.height=h;const ctx=bg.getContext('2d');
        if(!opts.background)return bg;
        if(opts.kind==='studio'){
            const g=ctx.createLinearGradient(0,0,0,h);g.addColorStop(0,'#e4ebee');g.addColorStop(.65,'#8497a4');g.addColorStop(1,'#566875');ctx.fillStyle=g;ctx.fillRect(0,0,w,h);return bg;
        }
        if(!opts.image)throw Error('Load a custom background first');
        const img=opts.image;
        if(opts.kind==='image'){
            const s=Math.max(w/img.width,h/img.height);ctx.drawImage(img,(w-img.width*s)/2,(h-img.height*s)/2,img.width*s,img.height*s);return bg;
        }
        if(Math.abs(img.width/img.height-2)>.05)throw Error('360° background requires a 2:1 equirectangular panorama');
        const src=img.getContext('2d').getImageData(0,0,img.width,img.height).data,frame=ctx.createImageData(w,h),dst=frame.data;
        const yaw=opts.yaw*Math.PI/180,aspect=w/h;
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
            const dx=(2*(x+.5)/w-1)*aspect*.58,dy=(1-2*(y+.5)/h)*.58;
            const v=[0,1,2].map(i=>-b[2][i]+dx*b[0][i]+dy*b[1][i]),n=Math.hypot(...v);
            const u=((Math.atan2(v[1],v[0])+yaw)/(2*Math.PI)+.5)%1;
            const sx=Math.floor((u+1)%1*img.width),sy=Math.max(0,Math.min(img.height-1,Math.floor((.5-Math.asin(v[2]/n)/Math.PI)*img.height)));
            const i=4*(y*w+x),j=4*(sy*img.width+sx);
            dst[i]=src[j];dst[i+1]=src[j+1];dst[i+2]=src[j+2];dst[i+3]=src[j+3];
        }
        ctx.putImageData(frame,0,0);return bg;
    }
    const yieldFrame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
    async function run(full){
        if(busy||!snapshot)return;
        const id=++serial,shot=snapshot,w=full?1280:960,h=full?854:640,n=full?16:1;
        const opts={shadows:$('render_shadows').checked,background:$('render_background').checked,kind:$('render_bg_type').value,image,yaw:readNumber('render_yaw')||0};
        setBusy(true);$('render_save').disabled=true;message('Preparing render…');
        try{
            if(!renderer)renderer=new CADGraphics();
            const bg=background(w,h,opts,shot.basis);
            const frame=document.createElement('canvas');frame.width=w;frame.height=h;const fc=frame.getContext('2d',{willReadFrequently:true});
            canvas.width=w;canvas.height=h;
            const accum=new Float32Array(w*h*4);
            const scale=Math.min(w,h)*.68/Math.max(1,...(shot.data.properties?.bounds||[100]));
            for(let i=0;i<n;i++){
                await yieldFrame();if(id!==serial||!dialog.open)return;
                const jitter=full?[(i%4+.5)/4-.5,(Math.floor(i/4)+.5)/4-.5]:[0,0];
                const rendered=renderer.frame(shot.data,{basis:shot.basis,center:shot.center,px:jitter[0],py:jitter[1],zoom:scale},w,h,{style:'shaded',high:true,shadows:opts.shadows});
                fc.clearRect(0,0,w,h);fc.drawImage(bg,0,0);fc.drawImage(rendered,0,0);
                const pixels=fc.getImageData(0,0,w,h),p=pixels.data;
                for(let j=0;j<p.length;j+=4){
                    const a=p[j+3]/255;accum[j]+=p[j]*a;accum[j+1]+=p[j+1]*a;accum[j+2]+=p[j+2]*a;accum[j+3]+=a;
                    const sum=accum[j+3];
                    p[j]=sum?accum[j]/sum:0;p[j+1]=sum?accum[j+1]/sum:0;p[j+2]=sum?accum[j+2]/sum:0;p[j+3]=255*sum/(i+1);
                }
                out.putImageData(pixels,0,0);$('render_save').disabled=false;
                message('Rendered '+(i+1)+' / '+n+' samples');
            }
            message('Complete · '+w+' × '+h+' · '+n+' sample'+(n===1?'':'s'));
        }catch(e){if(id===serial){renderer=null;message('Render unavailable: '+e.message)}}
        finally{if(id===serial)setBusy(false)}
    }
    $('render_quick').onclick=()=>run(false);$('render_full').onclick=()=>run(true);
    $('render_save').onclick=()=>canvas.toBlob(blob=>{if(blob)download(blob,'EZ-CAD-render.png')},'image/png');
})();


// Sketch reference tools. Reference paths are displayed separately from profile geometry.
let referenceMode=null,referenceDisplay=null,referenceRequest=0,showSketchConstraints=true;
async function projectCall(f){
    const r=await fetch('/api/project_geometry',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model,sketch:f})});
    const d=await r.json();if(!r.ok)throw Error(d.error||'Projection failed');return d;
}
function referenceReady(){
    if(draft?.type!=='sketch'||mode!=='sketch'){status('Start a 2D Sketch and choose its plane first',true);return false}
    return true;
}
function stopReferenceMode(){referenceMode=null;draw()}
async function refreshReferences(f=draft,showCandidates=false){
    if(!f||f.type!=='sketch')return;
    const serial=++referenceRequest;
    try{
        const data=await projectCall(f);
        if(draft!==f||serial!==referenceRequest)return;
        referenceDisplay={...data,id:f.id};
        if(data.resolved.kind==='polygon'&&f.constraints?.some(c=>c.type==='reference_point'))f.points=data.resolved.points;
        if(f.center_reference){f.x=data.resolved.x;f.y=data.resolved.y}
        if(f.profile_source)copyLinkedProfile(f,data.resolved);
        if(showCandidates)referenceMode={kind:'project'};
        renderForm();draw();
    }catch(e){if(draft===f&&serial===referenceRequest)status(e.message,true)}
}
function constructionCommand(){
    if(!referenceReady())return;
    referenceMode={kind:'construction',first:null};status('Construction Line: click the first and second endpoint');draw();c.focus()
}
function projectCommand(){
    if(!referenceReady())return;
    refreshReferences(draft,true);status('Project Geometry: select a source edge or sketch curve');c.focus()
}
$('construction_line').onclick=constructionCommand;
$('project_geometry').onclick=projectCommand;
const referenceStart=startSketch;
startSketch=function(kind){
    const f=draft?.type==='sketch'?draft:null;
    const saved=f?{construction:f.construction,projected:f.projected}:null;
    if(f?.kind==='reference')f.kind=null;
    referenceStart(kind);
    if(saved&&draft?.id===f.id&&draft!==f){Object.assign(draft,saved);referenceMode=null;renderForm();draw()}
};
const referenceEdit=edit;
edit=function(f){referenceMode=null;referenceDisplay=null;referenceEdit(f);if(f.type==='sketch'&&(f.projected?.length||f.center_reference||f.profile_source))refreshReferences(draft)};
const referenceCancel=cancel;
cancel=function(){referenceMode=null;referenceDisplay=null;referenceRequest++;referenceCancel()};
const finishReference=$('finish_sketch').onclick;
$('finish_sketch').onclick=()=>{
    if(draft?.type==='sketch'&&(!draft.kind||draft.kind==='reference')&&(draft.construction?.length||draft.projected?.length)){
        referenceMode=null;apply({...copy(draft),kind:'reference'});return
    }
    referenceMode=null;finishReference();
};
function bindAnchor(binding){
    const f=draft;if(!f?.kind||f.kind==='reference'){status('Create a profile before binding an anchor',true);return}
    if(f.kind==='polygon'){
        const i=readNumber('reference_vertex');
        f.constraints=[...(f.constraints||[]).filter(x=>!(x.type==='reference_point'&&x.i===i)),{type:'reference_point',i,...binding}];
    }else if(['circle','rectangle','ellipse','slot'].includes(f.kind))f.center_reference=binding;
    else{status('Unsupported profile anchor',true);return}
    refreshReferences(f);
}
async function addProjection(candidate){
    const f=draft;
    if(!f||!candidate)return;
    f.projected=f.projected||[];
    if(f.projected.some(r=>same(r,candidate.ref)))return;
    if(f.projected.length>=100){status('Maximum 100 projected references',true);return}
    f.projected.push(copy(candidate.ref));await refreshReferences(f,true);
}
const geometryReferenceRender=renderForm;
renderForm=function(){
    const f=draft,referenceOnly=f?.type==='sketch'&&f.kind==='reference';
    if(referenceOnly)f.kind=null;
    geometryReferenceRender();
    if(referenceOnly)f.kind='reference';
    if(f?.type==='component_pattern'){
        const candidates=model.features.slice(0,model.features.findIndex(x=>x.id===f.id)<0?model.features.length:model.features.findIndex(x=>x.id===f.id)).filter(x=>x.type==='component'&&!x.suppressed);
        $('form').innerHTML='<h3>Pattern Component</h3><p>Linked occurrences follow changes to the source component. Pattern axes are assembly world axes.</p>'+
            select('Source component','pc_source',candidates.map(x=>[x.id,x.name]),f.source)+select('Pattern type','pc_kind',[['rectangular','Rectangular'],['circular','Circular']],f.kind)+
            select('First / rotation axis','pc_axis',axisOptions,f.axis)+field('Count (including source)','pc_count',f.count)+
            field('Spacing (mm)','pc_spacing',f.spacing)+select('Second axis','pc_axis2',axisOptions,f.axis2)+field('Second count','pc_count2',f.count2)+field('Second spacing (mm)','pc_spacing2',f.spacing2)+
            field('Total angle (deg)','pc_angle',f.angle)+field('Rotation center XYZ','pc_center',JSON.stringify(f.center),'text')+'<div class="actions"><button id="apply" class="primary">Apply</button><button id="cancel">Cancel</button></div>';
        const toggle=()=>{const circular=$('pc_kind').value==='circular';for(const k of ['spacing','axis2','count2','spacing2'])$('pc_'+k).closest('.field').hidden=circular;for(const k of ['angle','center'])$('pc_'+k).closest('.field').hidden=!circular};
        $('pc_kind').onchange=toggle;toggle();
        $('cancel').onclick=cancel;$('apply').onclick=()=>{try{
            for(const k of ['source','kind','axis','axis2'])f[k]=$('pc_'+k).value;
            for(const k of ['count','spacing','count2','spacing2','angle'])f[k]=readNumber('pc_'+k);
            f.center=JSON.parse($('pc_center').value);apply(copy(f))
        }catch(e){status(e.message,true)}};return
    }
    if(f?.type!=='sketch')return;
    const host=$('form'),data=referenceDisplay?.id===f.id?referenceDisplay:null;
    const construction=f.construction||[],projected=f.projected||[];
    if(construction.length||projected.length)$('finish_sketch').disabled=false;
    host.insertAdjacentHTML('beforeend','<h3>Construction & Projected Geometry</h3><div class="actions"><button id="ref_line">Construction Line</button><button id="ref_project">Project Geometry</button><button id="ref_done">Done</button></div><p>Construction: '+construction.length+' · Projected: '+projected.length+'</p>');
    $('ref_line').onclick=constructionCommand;$('ref_project').onclick=projectCommand;$('ref_done').onclick=stopReferenceMode;
    if(referenceOnly){host.insertAdjacentHTML('beforeend','<button id="ref_finish" class="primary">Finish Reference Sketch</button>');$('ref_finish').onclick=()=>apply(copy(f))}
    if(data&&referenceMode?.kind==='project'){
        host.insertAdjacentHTML('beforeend',select('Source geometry','ref_candidate',data.candidates.map((x,i)=>[String(i),x.ref.source==='origin'?'Origin':x.ref.source==='sketch'?'Sketch '+(model.features.find(y=>y.id===x.ref.id)?.name||x.ref.id)+' · '+x.kind+' '+(x.ref.entity+1):'Solid edge '+(i+1)+' · '+x.kind]),'0')+'<button id="ref_add">Project selected geometry</button>');
        $('ref_add').onclick=()=>addProjection(data.candidates[readNumber('ref_candidate')]);
    }
    if(construction.length||projected.length){
        const options=[];
        construction.forEach((x,i)=>[0,1].forEach(j=>options.push(['construction:'+i+':'+j,'Construction '+(i+1)+' · endpoint '+(j+1)])));
        (data?.projected||[]).forEach((x,i)=>x.anchors.forEach((a,j)=>options.push(['projected:'+i+':'+j,'Projection '+(i+1)+' · anchor '+(j+1)])));
        if(options.length&&f.kind&&f.kind!=='reference'){
            host.insertAdjacentHTML('beforeend',select('Anchor','reference_anchor',options,options[0][0])+(f.kind==='polygon'?select('Profile vertex','reference_vertex',f.points.map((_,i)=>[String(i),'Vertex '+(i+1)]),'0'):'')+'<button id="ref_bind">Constrain '+(f.kind==='polygon'?'vertex':'center')+' to anchor</button>');
            $('ref_bind').onclick=()=>{const [source,i,j]=$('reference_anchor').value.split(':');bindAnchor({source,ref:Number(i),anchor:Number(j)})};
        }
        host.insertAdjacentHTML('beforeend','<div class="actions"><button id="ref_refresh">Refresh References</button><button id="ref_clear">Clear References & Bindings</button></div>');
        $('ref_refresh').onclick=()=>refreshReferences(f);
        $('ref_clear').onclick=()=>{delete f.projected;delete f.construction;delete f.center_reference;f.constraints=(f.constraints||[]).filter(c=>c.type!=='reference_point');referenceDisplay=null;referenceMode=null;renderForm();draw()};
    }
    if($('rel_list'))$('rel_list').hidden=!showSketchConstraints;
};
function startComponentPattern(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const parts=model.features.filter(f=>f.type==='component'&&!f.suppressed);
    if(!parts.length){status('Place a component first',true);return}
    draft={id:uid(),type:'component_pattern',name:'Component Pattern '+(model.features.filter(f=>f.type==='component_pattern').length+1),source:parts.find(f=>f.id===selected)?.id||parts[0].id,kind:'rectangular',axis:'X',axis2:'Y',count:3,count2:1,spacing:20,spacing2:20,angle:360,center:[0,0,0]};
    mode='model';renderForm();draw();
}
const oldReferenceDraw=drawSketch;
drawSketch=function(){
    oldReferenceDraw();
    const f=draft;if(f?.type!=='sketch')return;
    const data=referenceDisplay?.id===f.id?referenceDisplay:null;
    const path=(p,color,dash=[])=>{
        ctx.save();ctx.setLineDash(dash);ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=1.5;
        if(p.length===1){const a=sketchProject(p[0]);ctx.beginPath();ctx.arc(a[0],a[1],4,0,Math.PI*2);ctx.stroke()}
        else{ctx.beginPath();p.forEach((x,i)=>{const a=sketchProject(x);i?ctx.lineTo(...a):ctx.moveTo(...a)});ctx.stroke()}
        ctx.restore()
    };
    if(referenceMode?.kind==='project')for(const x of data?.candidates||[])path(x.points,'#738793',[3,4]);
    for(const x of f.construction||[])path([x.a,x.b],'#70b7df',[8,4]);
    for(const x of data?.projected||[])path(x.points,'#e9c56a',[5,3]);
    if(referenceMode?.kind==='construction'&&referenceMode.first&&cursor)path([referenceMode.first,cursor],'#70b7df',[8,4]);
    if(showSketchConstraints&&f.kind==='polygon')for(const r of f.constraints||[]){
        const p=f.points?.[r.i];if(!p)continue;const a=sketchProject(p);ctx.fillStyle='#e9c56a';ctx.fillText(r.type==='reference_point'?'REF':r.type.toUpperCase(),a[0]+6,a[1]-6)
    }
};
window.addEventListener('pointerdown',e=>{
    if(e.target!==c||e.button!==0||keyMode||!referenceMode||mode!=='sketch'||draft?.type!=='sketch')return;
    e.preventDefault();e.stopImmediatePropagation();c.focus();
    if(referenceMode.kind==='construction'){
        const p=sessionUnproject(...loc(e));
        if(!referenceMode.first){referenceMode.first=p;cursor=p;draw();return}
        if(Math.hypot(p[0]-referenceMode.first[0],p[1]-referenceMode.first[1])<1e-6)return;
        draft.construction=draft.construction||[];
        if(draft.construction.length>=100){status('Maximum 100 construction lines',true);return}
        draft.construction.push({a:referenceMode.first,b:p});referenceMode.first=null;renderForm();draw();return;
    }
    if(referenceMode.kind==='project'){
        const [x,y]=loc(e);let best=10,hit=null;
        for(const candidate of referenceDisplay?.candidates||[]){
            const p=candidate.points.map(sketchProject);
            for(let i=0;i<p.length;i++){
                const a=p[i],b=p[Math.min(i+1,p.length-1)],dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy||1)));
                const d=Math.hypot(x-a[0]-t*dx,y-a[1]-t*dy);if(d<best){best=d;hit=candidate}
            }
        }
        if(hit)addProjection(hit);
    }
},true);
window.addEventListener('pointermove',e=>{
    if(e.target===c&&referenceMode?.kind==='construction'&&mode==='sketch'&&!drag){cursor=sessionUnproject(...loc(e));draw();e.stopImmediatePropagation()}
},true);


// Use the same associative solver for ordinary line relations when a sketch
// also has projected bindings. Never silently replace a reference with a constant.
const priorRelationSolver=solveDraftRelations;
solveDraftRelations=async function(f,constraints){
    if(!constraints.some(x=>x.type==='reference_point')&&!f.projected?.length&&!f.construction?.length)return priorRelationSolver(f,constraints);
    const old=JSON.stringify(f.constraints||[]),p=JSON.stringify(f.points);
    try{
        const result=await projectCall({...f,constraints});
        if(draft!==f||JSON.stringify(f.constraints||[])!==old||JSON.stringify(f.points)!==p)return;
        f.points=result.resolved.points;f.constraints=constraints;referenceDisplay={...result,id:f.id};isEditingProfile=true;points=[];renderForm();draw();status('Sketch constraints solved');
    }catch(e){if(draft===f)status(e.message,true)}
};
const priorBindAnchor=bindAnchor;
bindAnchor=async function(binding){
    const f=draft;if(!f?.kind||f.kind==='reference')return priorBindAnchor(binding);
    const before=copy(f),next=copy(f);
    if(f.kind==='polygon'){
        const i=readNumber('reference_vertex');
        next.constraints=[...(f.constraints||[]).filter(x=>!(x.type==='reference_point'&&x.i===i)),{type:'reference_point',i,...binding}];
    }else next.center_reference=binding;
    try{
        const data=await projectCall(next);
        if(draft!==f||JSON.stringify(f)!==JSON.stringify(before))return;
        Object.assign(f,next);
        if(f.kind==='polygon')f.points=data.resolved.points;else{f.x=data.resolved.x;f.y=data.resolved.y}
        referenceDisplay={...data,id:f.id};renderForm();draw();status('Associative constraint added');
    }catch(e){if(draft===f)status(e.message,true)}
};

// Context-sensitive Inventor shortcuts. P for projection in a sketch is an
// EZ-CAD convenience alias; in an assembly P and PC retain their usual meanings.
let priorCamera=null,aliasTimer=null,aliasPrefix='';
function cameraSnapshot(){return copy(view)}
const standardSetView=setView;
setView=function(name){priorCamera=cameraSnapshot();standardSetView(name)};
function previousView(){
    if(!priorCamera)return;
    const old=cameraSnapshot();view=priorCamera;priorCamera=old;draw()
}
function dimensionCommand(){
    if(!referenceReady())return;
    if(draft.kind==='polygon'&&$('rel_type')){
        $('rel_type').value='length';$('rel_type').dispatchEvent(new Event('change'));$('rel_length').focus();$('rel_length').select();
    }else{
        const el=$('f_r')||$('f_w');
        if(el){el.focus();el.select()}else status('Create a profile before dimensioning',true)
    }
}
function constraintCommand(){
    if(referenceReady()&&$('rel_type'))$('rel_type').focus();
}
function shortcutAction(e){
    e.preventDefault();e.stopImmediatePropagation()
}
window.addEventListener('keydown',e=>{
    if(e.repeat||e.altKey||e.metaKey||e.target?.isContentEditable||['INPUT','SELECT','TEXTAREA'].includes(e.target?.tagName)||document.querySelector('dialog[open]'))return;
    const key=e.key.toLowerCase(),sketch=mode==='sketch'&&draft?.type==='sketch',assembly=model.features.some(f=>f.type==='component');
    if(e.ctrlKey){
        if(key==='y'){shortcutAction(e);redo()}
        else if(e.shiftKey&&key==='r'&&!draft){shortcutAction(e);assembly?startComponentPattern():startFeature('linear_pattern')}
        return
    }
    if(key==='escape'&&referenceMode){shortcutAction(e);stopReferenceMode();return}
    if(key==='f5'){shortcutAction(e);previousView();return}
    if(key==='f6'){shortcutAction(e);setView('iso');return}
    if(sketch&&['f8','f9'].includes(key)){shortcutAction(e);showSketchConstraints=key==='f8';renderForm();draw();return}
    if(sketch){
        const actions={c:()=>startSketch('circle'),l:()=>startSketch('polygon'),d:dimensionCommand,p:projectCommand,'-':()=>{if($('rel_type')){$('rel_type').value='horizontal';$('rel_type').dispatchEvent(new Event('change'));$('rel_i').focus()}},i:()=>{if($('rel_type')){$('rel_type').value='vertical';$('rel_type').dispatchEvent(new Event('change'));$('rel_i').focus()}}};
        if(actions[key]){shortcutAction(e);if(!['d','p','-','i'].includes(key))referenceMode=null;actions[key]()}return
    }
    if(draft)return;
    if(aliasPrefix==='p'){
        clearTimeout(aliasTimer);aliasPrefix='';
        if(key==='c'&&assembly){shortcutAction(e);startComponentPattern();return}
    }
    if(key==='p'&&(assembly||!model.features.length)){
        shortcutAction(e);aliasPrefix='p';aliasTimer=setTimeout(()=>{aliasPrefix='';$('add_component').click()},450);return
    }
    if(assembly){
        if(key==='c'){const f=model.features.find(x=>x.id===selected&&x.type==='component');if(f){shortcutAction(e);edit(f)}}return
    }
    const features={e:'extrude',r:'revolve',f:'fillet',h:'hole'};
    if(features[key]){shortcutAction(e);startFeature(features[key])}
},true);


function copyLinkedProfile(f,resolved){
    f.kind=resolved.kind;
    for(const key of ['x','y','w','h','r','rotation','points','holes','curve_loops']){
        if(Object.hasOwn(resolved,key))f[key]=copy(resolved[key]);else delete f[key]
    }
}
async function linkProjectedProfile(){
    const f=draft,data=referenceDisplay;
    if(!f||!data||data.id!==f.id)return;
    const source=data.profiles.find(x=>x.id===$('ref_profile_source').value);
    if(!source)return;
    if(f.kind&&f.kind!=='reference'&&!confirm('Replace this profile with the associative projected profile?'))return;
    const before=JSON.stringify(f),next={...copy(f),kind:source.kind,profile_source:{id:source.id,kind:source.kind},constraints:[]};
    delete next.center_reference;
    try{
        const result=await projectCall(next);
        if(draft!==f||JSON.stringify(f)!==before)return;
        Object.assign(f,next);delete f.center_reference;copyLinkedProfile(f,result.resolved);
        referenceDisplay={...result,id:f.id};referenceMode=null;points=[];isEditingProfile=false;renderForm();draw();status('Associative closed profile projected');
    }catch(e){if(draft===f)status(e.message,true)}
}
const projectedProfileRender=renderForm;
renderForm=function(){
    projectedProfileRender();
    const f=draft;if(f?.type!=='sketch')return;
    const data=referenceDisplay?.id===f.id?referenceDisplay:null;
    if(referenceMode?.kind==='project'&&data?.profiles?.length){
        $('form').insertAdjacentHTML('beforeend','<h3>Project Closed Profile</h3><p>Use a previous parallel sketch as an exact, linked extrusion or cut profile.</p>'+
            select('Source profile','ref_profile_source',data.profiles.map(x=>[x.id,x.name+' · '+x.kind]),data.profiles[0].id)+'<button id="ref_link_profile">Project Profile</button>');
        $('ref_link_profile').onclick=linkProjectedProfile;
    }
    if(f.profile_source){
        $('form').insertAdjacentHTML('beforeend','<h3>Associative profile</h3><p>Dimensions are driven by '+escape(model.features.find(x=>x.id===f.profile_source.id)?.name||f.profile_source.id)+'. Detach to edit independently.</p><button id="ref_detach_profile">Detach Profile</button>');
        $('ref_detach_profile').onclick=async()=>{
            try{const result=await projectCall(f);if(draft!==f)return;copyLinkedProfile(f,result.resolved);delete f.profile_source;renderForm();draw()}catch(e){status(e.message,true)}
        };
        for(const id of ['f_x','f_y','f_w','f_h','f_r','f_points','f_rotation','f_constraints','rel_add','ref_bind','ref_clear']){
            if($(id))$(id).disabled=true
        }
    }
};
const linkedProfileStart=startSketch;
startSketch=function(kind){
    if(draft?.profile_source){status('Detach projected profile before changing its geometry',true);return}
    referenceMode=null;return linkedProfileStart(kind)
};
window.addEventListener('pointerdown',e=>{
    if(e.target===c&&e.button===0&&mode==='sketch'&&draft?.profile_source&&!keyMode&&!referenceMode){
        e.preventDefault();e.stopImmediatePropagation();status('Projected profile is driven by its source; detach to edit',true)
    }
},true);
renderForm();draw();


// Native feature controls.
let chamferPickFace=false;
const controlsRender=renderForm;
renderForm=function(){
    controlsRender();
    const f=draft,a=$('form').querySelector('.actions');
    if(!f||!a||!$('apply')||!['extrude','revolve','sweep','chamfer'].includes(f.type))return;
    let html='';
    if(f.type==='extrude'){
        html=select('Extent','extent_control',[['distance','Distance'],['through_all','Through All (cut)']],f.extent||'distance')+
        select('Direction','direction_control',[['forward','Forward'],['reverse','Reverse'],['symmetric','Symmetric (total length)'],['two_sides','Two sides']],f.direction==='legacy'||!f.direction?(f.distance<0?'reverse':'forward'):f.direction)+field('Second distance','f_distance2',f.distance2??Math.abs(f.distance));
    }else if(f.type==='revolve'){
        const source=model.features.find(x=>x.id===f.sketch);
        html=select('Axis','axis_control',[['y','Sketch Y'],['x','Sketch X'],['construction','Construction line'],['custom','Two sketch points']],f.axis_mode||'y')+
        select('Construction axis','axis_index_control',(source?.construction||[]).map((_,i)=>[String(i),'Construction '+(i+1)]),String(f.axis_index||0))+
        field('Axis start X','axis_x1',f.axis_start?.[0]??0)+field('Axis start Y','axis_y1',f.axis_start?.[1]??0)+field('Axis end X','axis_x2',f.axis_end?.[0]??0)+field('Axis end Y','axis_y2',f.axis_end?.[1]??25.4)+
        select('Direction','direction_control',[['forward','Forward'],['reverse','Reverse'],['symmetric','Symmetric']],f.direction||'forward');
        $('f_angle').closest('.field').querySelector('label').textContent='Angle (degrees)';
    }else if(f.type==='sweep'){
        html=select('Profile orientation','sweep_orientation',[['minimum_twist','Minimum twist'],['frenet','Follow path (Frenet)']],f.orientation||'minimum_twist')+'<p>Saved 3D paths or local XYZ coordinates (mm). Path begins at the profile origin.</p>';
    }else{
        html=select('Chamfer type','chamfer_mode',[['equal','Equal distance'],['two_distance','Two distances'],['distance_angle','Distance and angle']],f.chamfer_mode||'equal')+
        field('Second distance','f_size2',f.size2??f.size)+field('Angle (degrees)','chamfer_angle',f.chamfer_angle??45)+
        '<label><input id="chamfer_flip" type="checkbox" '+(f.flip?'checked':'')+'> Flip orientation</label><div><button id="pick_chamfer_face">Pick reference face</button><button id="clear_chamfer_face">Clear face</button></div><p id="chamfer_face_status">'+(f.chamfer_face_ref?'Reference face selected':'Automatic adjacent face')+'</p>';
    }
    a.insertAdjacentHTML('beforebegin',html);
    const show=(id,on)=>{if($(id))$(id).closest('.field').hidden=!on};
    const toggle=()=>{
        if(f.type==='extrude'){show('f_distance2',$('direction_control').value==='two_sides');show('f_distance',$('extent_control').value!=='through_all')}
        if(f.type==='revolve'){show('axis_index_control',$('axis_control').value==='construction');for(const id of ['axis_x1','axis_y1','axis_x2','axis_y2'])show(id,$('axis_control').value==='custom')}
        if(f.type==='chamfer'){const m=$('chamfer_mode').value;show('f_size2',m==='two_distance');show('chamfer_angle',m==='distance_angle');$('chamfer_flip').disabled=m==='equal'}
    };
    for(const id of ['extent_control','direction_control','axis_control','chamfer_mode'])if($(id))$(id).addEventListener('change',toggle);
    toggle();
    if(f.type==='extrude'&&f.distance<0)writeLength('f_distance',Math.abs(f.distance));
    if(f.type==='chamfer'){
        $('pick_chamfer_face').onclick=()=>{chamferPickFace=true;status('Pick an adjacent reference face');c.focus()};
        $('clear_chamfer_face').onclick=()=>{delete f.chamfer_face_ref;chamferPickFace=false;$('chamfer_face_status').textContent='Automatic adjacent face'};
    }
    const prior=$('apply').onclick;
    $('apply').onclick=()=>{
        if(f.type==='extrude'){f.direction=$('direction_control').value;f.extent=$('extent_control').value;f.distance=readNumber('f_distance');f.distance2=readNumber('f_distance2')}
        if(f.type==='revolve'){f.direction=$('direction_control').value;f.axis_mode=$('axis_control').value;f.axis_index=readNumber('axis_index_control');f.axis_start=[readNumber('axis_x1'),readNumber('axis_y1')];f.axis_end=[readNumber('axis_x2'),readNumber('axis_y2')]}
        if(f.type==='sweep')f.orientation=$('sweep_orientation').value;
        if(f.type==='chamfer'){f.chamfer_mode=$('chamfer_mode').value;f.size2=readNumber('f_size2');f.chamfer_angle=readNumber('chamfer_angle');f.flip=$('chamfer_flip').checked}
        chamferPickFace=false;prior()
    };
};
window.addEventListener('click',e=>{
    if(e.target!==c||!chamferPickFace||draft?.type!=='chamfer'||e.button!==0)return;
    e.preventDefault();e.stopImmediatePropagation();const hit=frontFace(...loc(e)).hit;
    if(hit){draft.chamfer_face_ref=hit.ref;chamferPickFace=false;$('chamfer_face_status').textContent='Reference face selected';status('Reference face set')}
},true);

// Precise cursor input: type a number or Tab after placing the first point.
const precisionBox=document.createElement('div');
precisionBox.id='dynamic_dimensions';precisionBox.hidden=true;
precisionBox.style.cssText='position:absolute;z-index:35;background:#20292e;border:1px solid #789452;padding:8px;max-width:90%;';
precisionBox.innerHTML='<label id="dynamic_label"></label> <input id="dynamic_length" type="text" style="width:105px"> <input id="dynamic_second" type="text" style="width:105px" hidden> <button id="dynamic_accept">Apply</button> <button id="dynamic_cancel">Cancel</button>';
document.querySelector('.viewport').append(precisionBox);
let precisionState=null;
function closePrecision(){precisionState=null;precisionBox.hidden=true}
function openPrecision(first=''){
    if(!draft||draft.profile_source)return false;
    const f=draft;let kind,p=null,v,v2=null,label;
    if(mode==='sketch'&&f.type==='sketch'&&points.length&&cursor&&!referenceMode&&!isEditingProfile){
        p=points.at(-1).slice();const d=[cursor[0]-p[0],cursor[1]-p[1]];
        if(f.kind==='polygon'){kind='line';v=Math.hypot(...d);label='Line length'}
        else if(f.kind==='circle'){kind='circle';v=Math.hypot(...d);label='Radius'}
        else if(['rectangle','ellipse','slot'].includes(f.kind)){kind='rectangle';v=Math.abs(d[0]);v2=Math.abs(d[1]);label='Width × height'}
    }else if(mode==='model'&&f.type==='extrude'&&$('f_distance')){kind='extrude';v=f.distance;label='Distance'}
    else if(mode==='model'&&f.type==='revolve'&&$('f_angle')){kind='revolve';v=f.angle;label='Angle (deg)'}
    if(!kind)return false;
    precisionState={f,kind,p,delta:p?[cursor[0]-p[0],cursor[1]-p[1]]:null};
    $('dynamic_label').textContent=label+(kind==='revolve'?'':' ('+displayUnit()+')');
    $('dynamic_length').value=first|| (kind==='revolve'?String(v):lengthInputValue(v));$('dynamic_second').hidden=v2===null;
    $('dynamic_second').value=v2===null?'':lengthInputValue(v2);
    const xy=p?sketchProject(cursor):[W()/2,H()/2];
    precisionBox.style.left=Math.max(4,Math.min(W()-350,xy[0]+12))+'px';precisionBox.style.top=Math.max(4,Math.min(H()-60,xy[1]+12))+'px';
    precisionBox.hidden=false;$('dynamic_length').focus();if(!first)$('dynamic_length').select();return true
}
function acceptPrecision(){
    const t=precisionState;if(!t||draft!==t.f){closePrecision();return}
    try{
        if(t.kind==='extrude'||t.kind==='revolve'){
            const id=t.kind==='extrude'?'f_distance':'f_angle';
            $(id).value=$('dynamic_length').value;$(id).dispatchEvent(new Event('input'));closePrecision();$('apply').click();return
        }
        const d=parseLength($('dynamic_length').value);
        if(d<=0)throw Error('Length must be positive');
        const f=t.f,p=t.p,dx=t.delta[0],dy=t.delta[1];
        if(t.kind==='line'){
            const n=Math.hypot(dx,dy);if(n<1e-9)throw Error('Move cursor to specify line direction');
            points.push([p[0]+dx/n*d,p[1]+dy/n*d]);f.points=copy(points);
        }else if(t.kind==='circle'){f.x=p[0];f.y=p[1];f.r=d;points=[]}
        else{const h=parseLength($('dynamic_second').value);if(h<=0)throw Error('Height must be positive');f.w=d;f.h=h;f.x=p[0]+Math.sign(dx||1)*d/2;f.y=p[1]+Math.sign(dy||1)*h/2;points=[]}
        closePrecision();renderForm();draw();c.focus()
    }catch(e){status(e.message,true)}
}
$('dynamic_accept').onclick=acceptPrecision;$('dynamic_cancel').onclick=()=>{closePrecision();c.focus()};
precisionBox.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();e.stopPropagation();acceptPrecision()}if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closePrecision();c.focus()}});
window.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.altKey||e.metaKey||e.repeat||['INPUT','SELECT','TEXTAREA'].includes(e.target?.tagName)||document.querySelector('dialog[open]'))return;
    if((e.key==='Tab'||/^[0-9.=]$/.test(e.key))&&openPrecision(e.key==='Tab'?'':e.key)){e.preventDefault();e.stopImmediatePropagation()}
},true);
window.addEventListener('pointerdown',e=>{if(precisionState&&e.target===c){e.preventDefault();e.stopImmediatePropagation();closePrecision();draw()}},true);


// Named dimensions and equations use the same resolver as headless clients.
const parameterFields={
 sketch:{x:'mm',y:'mm',w:'mm',h:'mm',r:'mm',offset:'mm',rotation:'deg'},
 extrude:{distance:'mm',distance2:'mm'},revolve:{angle:'deg'},
 fillet:{size:'mm'},chamfer:{size:'mm',size2:'mm',chamfer_angle:'deg'},
 shell:{size:'mm'},hole:{x:'mm',y:'mm',offset:'mm',diameter:'mm',depth:'mm',head_diameter:'mm',head_depth:'mm',major_diameter:'mm',pitch:'mm',included_angle:'deg'},
 linear_pattern:{spacing:'mm',count:'ul'},circular_pattern:{angle:'deg',count:'ul'}
};
function parameterFor(id,key,params=model.parameters||{}){
    return Object.keys(params).find(n=>params[n].feature===id&&params[n].field===key)
}
function addDimension(doc,f,key,unit,equation){
    doc.parameters=doc.parameters||{};
    let name=parameterFor(f.id,key,doc.parameters);
    if(!name){
        let i=Number.isInteger(doc.parameter_next)?doc.parameter_next:0;
        while(Object.hasOwn(doc.parameters,'d'+i))i++;
        name='d'+i;doc.parameter_next=i+1;
    }
    doc.parameters[name]={feature:f.id,field:key,unit,equation};return name
}
async function resolveParameters(doc){
    const response=await fetch('/api/parameters',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:doc})});
    const result=await response.json();if(!response.ok)throw Error(result.error||'Invalid equation');return result
}
const equationReadNumber=readNumber;
readNumber=function(id){
    const input=$(id);
    if(input?.dataset.parameter&&input.value.trim().startsWith('=')){
        input.removeAttribute('aria-invalid');return Number(input.dataset.parameterValue)
    }
    return equationReadNumber(id)
};
const parameterRender=renderForm;
renderForm=function(){
    parameterRender();if(!draft||window.ezcadBrowserPreview)return;
    for(const [key,unit] of Object.entries(parameterFields[draft.type]||{})){
        const input=$(key==='chamfer_angle'?'chamfer_angle':'f_'+key);
        if(!input||input.disabled||!Number.isFinite(Number(draft[key]??input.dataset.mm??input.value)))continue;
        if(draft.profile_source||draft.center_reference&&['x','y'].includes(key))continue;
        const name=parameterFor(draft.id,key);
        input.dataset.parameter=key;input.dataset.parameterUnit=unit;
        input.dataset.parameterValue=String(draft[key]??input.dataset.mm??input.value);
        input.type='text';input.title='Type a value or =d0 / =Width*2';
        if(name){
            const p=model.parameters[name];
            const label=input.closest('.field')?.querySelector('label');if(label)label.textContent+=' · '+name;
            if(p.equation.startsWith('='))input.value=p.equation
        }
    }
};
const parameterApply=apply;
apply=async function(f){
    if(window.ezcadBrowserPreview||draft?.id!==f.id)return parameterApply(f);
    const base=model,activeDraft=draft,fields=parameterFields[f.type]||{},next=copy(model);
    const i=next.features.findIndex(x=>x.id===f.id);
    if(i<0)next.features.push(f);else next.features[i]=f;
    let changed=false;
    for(const [key,unit] of Object.entries(fields)){
        const input=$(key==='chamfer_angle'?'chamfer_angle':'f_'+key);
        if(!input?.dataset.parameter||input.disabled||input.closest('.field')?.hidden)continue;
        if(input.value.trim().startsWith('=')){
            addDimension(next,f,key,unit==='mm'?displayUnit():unit,input.value.trim());changed=true
        }else{
            const value=readNumber(input.id);
            if(!Number.isFinite(value)||input.getAttribute('aria-invalid')==='true'){input.focus();status('Invalid dimension',true);return}
            f[key]=value;addDimension(next,f,key,unit,String(value)+' '+unit);changed=true
        }
    }
    if(!changed)return parameterApply(f);
    try{
        const resolved=await resolveParameters(next);
        if(model!==base||draft!==activeDraft)return;
        await commit(resolved.model,f.id)
    }catch(e){if(draft===activeDraft)status(e.message,true)}
};
const parameterCommit=commit;
commit=async function(next,id,record=true){
    if(window.ezcadBrowserPreview||!next.parameters)return parameterCommit(next,id,record);
    const base=model,activeDraft=draft,ids=new Set(next.features.map(f=>f.id));
    next={...next,parameters:Object.fromEntries(Object.entries(next.parameters).filter(([n,p])=>!p.feature||ids.has(p.feature)))};
    try{
        const resolved=await resolveParameters(next);
        if(model!==base||draft!==activeDraft)return false;
        return parameterCommit(resolved.model,id,record)
    }catch(e){status(e.message,true);return false}
};
const parameterButton=document.createElement('button');parameterButton.id='parameters';parameterButton.textContent='Parameters (fx)';document.querySelector('header').append(parameterButton);
const parameterDialog=document.createElement('dialog');parameterDialog.id='parameter_dialog';parameterDialog.style.cssText='width:min(850px,90vw);background:#20292e;color:#e1e8eb;border:1px solid #56656c;max-height:85vh;overflow:auto';
document.body.append(parameterDialog);
let parameterDraft=null,parameterBase=null;
function parameterTable(){
    parameterDialog.innerHTML='<h2>Parameters</h2><p>Model dimensions and named user parameters. Enter equations such as =d9, =Width/2 or =d0+0.125 in.</p><table style="width:100%;text-align:left"><thead><tr><th>Name</th><th>Dimension</th><th>Unit</th><th>Equation</th><th>Value</th></tr></thead><tbody id="parameter_rows"></tbody></table><hr><div class="actions"><button id="parameter_add">Add user parameter</button><button id="parameter_check">Evaluate</button><button id="parameter_apply" class="primary">Apply & Regenerate</button><button id="parameter_cancel">Cancel</button></div><p id="parameter_status"></p>';
    const tbody=$('parameter_rows');
    for(const [name,p] of Object.entries(parameterDraft.parameters)){
        const row=document.createElement('tr'),feature=parameterDraft.features.find(x=>x.id===p.feature);
        for(const text of [name,feature?(feature.name+' · '+p.field):'User parameter',p.unit]){
            const cell=document.createElement('td');cell.textContent=text;row.append(cell)
        }
        const cell=document.createElement('td'),input=document.createElement('input');input.value=p.equation;input.style.width='100%';
        input.oninput=()=>{p.equation=input.value};cell.append(input);row.append(cell);
        const value=document.createElement('td');value.dataset.result=name;value.textContent='—';row.append(value);tbody.append(row)
    }
    $('parameter_add').onclick=()=>{
        const name=prompt('Parameter name (example: Width)');
        if(!name)return;
        if(!/^[A-Za-z_][A-Za-z_0-9]{0,63}$/.test(name)||Object.hasOwn(parameterDraft.parameters,name)||/^(?:d\d+|pi|Q)$/.test(name)){ $('parameter_status').textContent='Choose a unique user parameter name';return }
        const unit=prompt('Unit: in, mm, deg or ul (unitless)',displayUnit());
        if(!['in','mm','deg','ul'].includes(unit))return;
        parameterDraft.parameters[name]={unit,equation:'1 '+unit};parameterTable()
    };
    async function evaluate(save){
        try{
            const candidate=copy(parameterDraft),result=await resolveParameters(candidate);
            if(!parameterDialog.open||model!==parameterBase||JSON.stringify(candidate)!==JSON.stringify(parameterDraft))return;
            for(const cell of tbody.querySelectorAll('[data-result]')){
                const p=candidate.parameters[cell.dataset.result],v=result.values[cell.dataset.result];
                cell.textContent=String(Number((v/(p.unit==='in'?25.4:1)).toFixed(6)));
            }
            $('parameter_status').textContent='All equations resolved';
            if(save){if(await commit(result.model,selected)){parameterDialog.close();parameterDraft=null}}
        }catch(e){$('parameter_status').textContent=e.message}
    }
    $('parameter_check').onclick=()=>evaluate(false);$('parameter_apply').onclick=()=>evaluate(true);$('parameter_cancel').onclick=()=>parameterDialog.close()
}
parameterButton.onclick=()=>{
    if(window.ezcadBrowserPreview){status('Parameters require the desktop geometry engine',true);return}
    if(draft){status('Finish or cancel the active command first',true);return}
    parameterBase=model;parameterDraft=copy(model);parameterDraft.parameters=parameterDraft.parameters||{};
    for(const f of parameterDraft.features){
        if(f.profile_source)continue;
        for(const [key,unit] of Object.entries(parameterFields[f.type]||{})){
            if(f.center_reference&&['x','y'].includes(key))continue;
            if(Number.isFinite(f[key])&&!parameterFor(f.id,key,parameterDraft.parameters))
                addDimension(parameterDraft,f,key,unit,String(f[key])+' '+unit)
        }
    }
    parameterTable();parameterDialog.showModal()
};
parameterDialog.addEventListener('close',()=>{parameterDraft=null;parameterBase=null});


// Integrated manufacturing workspaces. Same theme and local server as CAD.
async function manufacturingCall(body){
    if(window.ezcadBrowserPreview)throw Error('Manufacturing workspaces require desktop EZ-CAD');
    const r=await fetch('/api/workspaces',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const d=await r.json();if(!r.ok)throw Error(d.error||'Workspace request failed');return d
}
function manufacturingDialog(title,html){
    const d=document.createElement('dialog');d.className='manufacturing-workspace';
    d.style.cssText='width:min(1100px,94vw);max-height:90vh;overflow:auto;background:#20292e;color:#e1e8eb;border:1px solid #56656c;padding:18px;';
    d.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center"><h2 style="margin:0;color:var(--accent)">'+title+'</h2><button data-close>Close</button></div><hr>'+html+'<p data-status role="status"></p>';
    document.body.append(d);d.querySelector('[data-close]').onclick=()=>d.close();d.addEventListener('close',()=>d.remove());d.showModal();return d
}
function manufacturingDownload(data,key,name,type){
    const raw=Uint8Array.from(atob(data[key]),x=>x.charCodeAt(0));download(new Blob([raw],{type}),name)
}
function openFairWorkspace(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const d=manufacturingDialog('EZ FAIR · First Article Inspection',
        '<p>Review inspection requirements, preserve your Excel master, and export a clean first article workbook. Actual measurements remain blank.</p>'+
        '<div class="actions"><label>Drawing PDF <input id="fair_pdf" type="file" accept="application/pdf"></label><label>Optional Excel master <input id="fair_master" type="file" accept=".xlsx"></label><label><input id="fair_ocr" type="checkbox"> Include offline OCR</label><button id="fair_extract">Extract characteristics</button></div>'+
        '<div style="max-height:48vh;overflow:auto"><table style="width:100%;border-collapse:collapse"><thead><tr>'+['#','Location','Requirement','Type','LSL','Nominal','USL','Tooling','Limits confirmed','Remove'].map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody id="fair_rows"></tbody></table></div>'+
        '<div class="actions"><button id="fair_add">Add characteristic</button><button id="fair_export" class="primary">Generate report</button></div><label><input id="fair_review" type="checkbox"> I reviewed the selected characteristics and limits against the source drawing.</label>');
    const msg=t=>{d.querySelector('[data-status]').textContent=t};
    let rows=[],pdf=null,sha=null,busy=false;
    const render=()=>{
        const body=d.querySelector('#fair_rows');body.replaceChildren();d.querySelector('#fair_review').checked=false;
        rows.forEach((r,i)=>{
            const tr=document.createElement('tr'),cell=el=>{const td=document.createElement('td');td.append(el);tr.append(td)};
            cell(document.createTextNode(i+1));
            for(const key of ['reference_location','raw_text','type','lsl','nominal','usl','tooling']){
                const x=document.createElement('input');x.value=r[key]??'';x.style.width=key==='raw_text'?'180px':key==='reference_location'?'85px':'80px';
                x.oninput=()=>{r[key]=x.value;d.querySelector('#fair_review').checked=false;if(['lsl','nominal','usl'].includes(key)){r.limits_confirmed=false;check.checked=false}};cell(x)
            }
            const check=document.createElement('input');check.type='checkbox';check.checked=r.limits_confirmed===true;check.onchange=()=>{r.limits_confirmed=check.checked;d.querySelector('#fair_review').checked=false};cell(check);
            const remove=document.createElement('button');remove.textContent='×';remove.onclick=()=>{rows.splice(i,1);render()};cell(remove);body.append(tr)
        })
    };
    d.querySelector('#fair_pdf').onchange=()=>{pdf=null;sha=null;rows=[];render();msg('Drawing changed; extract again or enter characteristics manually')};
    d.querySelector('#fair_add').onclick=()=>{if(sha){msg('Manual additions to PDF ballooning need an explicit source rectangle; clear the PDF to use manual report mode');return}rows.push({reference_location:'',raw_text:'',type:'LINEAR',lsl:null,nominal:null,usl:null,tooling:'',limits_confirmed:false});render()};
    async function run(fn){if(busy)return;busy=true;for(const x of d.querySelectorAll('button:not([data-close]),input'))x.disabled=true;try{await fn()}catch(e){msg(e.message)}finally{busy=false;for(const x of d.querySelectorAll('button,input'))x.disabled=false}}
    d.querySelector('#fair_extract').onclick=()=>run(async()=>{
        const source=d.querySelector('#fair_pdf').files[0];if(!source)throw Error('Choose a drawing PDF');
        const raw=await sourceBase64(source);msg('Extracting local drawing characteristics…');
        const result=await manufacturingCall({operation:'fair_extract',pdf:raw,ocr:d.querySelector('#fair_ocr').checked});
        if(!d.open)return;
        pdf=raw;sha=result.source_sha256;rows=result.rows.map(r=>({...r,limits_confirmed:false}));render();
        msg(rows.length+' candidates; review against original drawing. No inspection results assumed.')
    });
    d.querySelector('#fair_export').onclick=()=>run(async()=>{
        if(!rows.length||!d.querySelector('#fair_review').checked)throw Error('Add or extract characteristics and confirm review');
        const clean=rows.map(r=>({...r,nominal:r.nominal===''?null:r.nominal,lsl:r.lsl===''?null:r.lsl,usl:r.usl===''?null:r.usl}));
        if(clean.some(r=>(r.lsl!=null||r.usl!=null)&&!r.limits_confirmed))throw Error('Confirm each populated tolerance limit');
        const file=d.querySelector('#fair_master').files[0],template=file?await sourceBase64(file):null;
        msg('Generating inspection report…');
        const result=await manufacturingCall(sha?{operation:'fair_pdf_report',pdf,source_sha256:sha,rows:clean,reviewed:true,template}:{operation:'fair_report',rows:clean,reviewed:true,template,drawing_name:documentName});
        if(!d.open)return;
        if(sha)manufacturingDownload(result,'zip','EZ-FAIR-report.zip','application/zip');
        else manufacturingDownload(result,'xlsx','EZ-FAIR-report.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
        msg('Exported '+result.count+' reviewed characteristics. Actuals are blank.')
    });
    manufacturingCall({operation:'status'}).then(x=>{if(d.open)msg(x.fair_pdf_configured?'PDF extraction environment configured.':'Workbook writer included. Full PDF/OCR extraction requires separately installed EZ FAIR environment; manual report is available.')}).catch(e=>msg(e.message));render()
}
function openCamWorkspace(){
    if(draft||!mesh.properties?.solids){status('Finish a native solid before opening EZ CAM',true);return}
    const shot=copy(model),original=model,b=mesh.properties.bounds,unit=displayUnit(),u=unit==='in'?25.4:1,show=n=>String(Number((n/u).toFixed(8)));
    const d=manufacturingDialog('EZ CAM · Facing',
        '<p>Current CAD solid · stock and datum · review-only path and sampled stock preview.</p><div style="display:grid;grid-template-columns:250px minmax(0,1fr);gap:16px"><div id="cam_fields"></div><div><canvas id="cam_canvas" width="780" height="470" style="width:100%;background:#131a1f"></canvas><label>Playback <input id="cam_play" type="range" min="0" max="100" value="100" style="width:70%"></label><p id="cam_stats"></p></div></div>'+
        '<div class="actions"><button id="cam_build" class="primary">Build facing preview</button><button id="cam_save" disabled>Save preview JSON</button></div>');
    const fields=d.querySelector('#cam_fields'),input=(id,label,value)=>'<div class="field"><label for="'+id+'">'+label+'</label><input type="text" id="'+id+'" value="'+value+'"></div>';
    fields.innerHTML=input('cam_w','Stock X ('+unit+')',show(b[0]+6))+input('cam_h','Stock Y ('+unit+')',show(b[1]+6))+input('cam_allowance','Top allowance ('+unit+')',show(1))+select('G54 origin','cam_origin',[['front-left','Front left'],['center','Center']],'front-left')+input('cam_diameter','Cutter diameter ('+unit+')',show(10))+input('cam_stepover','Stepover (%)',60)+input('cam_stepdown','Stepdown ('+unit+')',show(.5))+input('cam_feed','Feed ('+unit+'/min)',show(450))+input('cam_plunge','Plunge ('+unit+'/min)',show(100))+input('cam_clearance','Clearance ('+unit+')',show(5));
    const msg=t=>{d.querySelector('[data-status]').textContent=t},el=id=>d.querySelector('#'+id),num=id=>parseLength(el(id).value,unit);
    let result=null,busy=false;
    function preview(){
        if(!result)return;const canvas=el('cam_canvas'),g=canvas.getContext('2d'),p=result.plan.plan,s=p.setup,stock=result.stock;
        const scale=Math.min((canvas.width-80)/(s.width_mm+p.tool.diameter_mm*2),(canvas.height-80)/(s.height_mm+p.tool.diameter_mm*2)),x=(canvas.width-s.width_mm*scale)/2,y=(canvas.height+s.height_mm*scale)/2;
        g.clearRect(0,0,canvas.width,canvas.height);g.fillStyle='#334951';g.fillRect(x,y-s.height_mm*scale,s.width_mm*scale,s.height_mm*scale);
        for(let j=0;j<stock.rows;j++)for(let i=0;i<stock.columns;i++){const z=stock.heights_mm[j][i];if(z<=-s.facing_allowance_mm+1e-7)continue;g.fillStyle='#71828b';g.fillRect(x+i*stock.cell_mm*scale,y-Math.min((j+1)*stock.cell_mm,s.height_mm)*scale,Math.min(stock.cell_mm,s.width_mm-i*stock.cell_mm)*scale,Math.min(stock.cell_mm,s.height_mm-j*stock.cell_mm)*scale)}
        const count=Math.max(1,Math.floor(p.moves.length*Number(el('cam_play').value)/100));
        for(let i=1;i<count;i++){const a=p.moves[i-1],b=p.moves[i];g.strokeStyle=b.mode==='rapid'?'#71848d':'#b8ee71';g.setLineDash(b.mode==='rapid'?[4,4]:[]);g.beginPath();g.moveTo(x+a.x*scale,y-a.y*scale);g.lineTo(x+b.x*scale,y-b.y*scale);g.stroke()}
        const last=p.moves[count-1];g.setLineDash([]);g.strokeStyle='#fff';g.beginPath();g.arc(x+last.x*scale,y-last.y*scale,p.tool.diameter_mm*scale/2,0,Math.PI*2);g.stroke()
    }
    fields.addEventListener('input',()=>{result=null;el('cam_save').disabled=true;el('cam_stats').textContent='Settings changed; rebuild preview';el('cam_canvas').getContext('2d').clearRect(0,0,780,470)});
    el('cam_play').oninput=preview;
    el('cam_build').onclick=async()=>{
        if(busy)return;busy=true;el('cam_build').disabled=true;el('cam_save').disabled=true;result=null;
        const inputs=[...fields.querySelectorAll('input,select')];inputs.forEach(x=>x.disabled=true);
        try{if(model!==original)throw Error('CAD document changed; reopen EZ CAM');
            msg('Planning and sampling stock…');
            result=await manufacturingCall({operation:'cam_face',model:shot,setup:{width_mm:num('cam_w'),height_mm:num('cam_h'),facing_allowance_mm:num('cam_allowance'),origin:el('cam_origin').value},tool:{diameter_mm:num('cam_diameter'),stepover_ratio:Number(el('cam_stepover').value)/100,stepdown_mm:num('cam_stepdown'),feed_mm_min:num('cam_feed'),plunge_mm_min:num('cam_plunge'),clearance_mm:num('cam_clearance')}});
            if(!d.open)return;el('cam_stats').textContent='Sampled coverage '+(100*result.stock.target_coverage).toFixed(1)+'% · '+result.plan.plan.moves.length+' moves';preview();el('cam_save').disabled=false;msg('Review-only facing preview. No machine-verified postprocessor.')
        }catch(e){msg(e.message)}finally{busy=false;el('cam_build').disabled=false;inputs.forEach(x=>x.disabled=false)}
    };
    el('cam_save').onclick=()=>{if(result&&model===original)download(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}),'EZ-CAM-facing-preview.json')};
}
