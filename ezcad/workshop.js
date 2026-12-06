// Extended workspaces. No network or external assets.
const workshopTypes=['hole','linear_pattern','circular_pattern','mirror','sheet_metal','component'];
const labels={hole:'Hole',linear_pattern:'Linear pattern',circular_pattern:'Circular pattern',mirror:'Mirror',sheet_metal:'Sheet metal',component:'Component'};
const axisOptions=[['X','X'],['Y','Y'],['Z','Z']];
const oldStartFeature=startFeature,oldRenderForm=renderForm,oldFormValues=formValues,oldDrawSketch=drawSketch,oldDraw=draw;
const bar=document.createElement('div');bar.className='ribbon';bar.style.minHeight='76px';bar.innerHTML='<div class="group"><button class="tool" data-work="hole"><span class="glyph">◎</span>Hole</button><button class="tool" data-work="linear_pattern"><span class="glyph">▦</span>Linear pattern</button><button class="tool" data-work="circular_pattern"><span class="glyph">◉</span>Circular pattern</button><button class="tool" data-work="mirror"><span class="glyph">◧</span>Mirror</button><small>Feature tools</small></div><div class="group"><button class="tool" data-work="sheet_metal"><span class="glyph">∟</span>Sheet metal</button><button class="tool" id="add_component"><span class="glyph">⬡</span>Insert part</button><button class="tool" id="assembly_mates">Constraints</button><small>Fabrication / assembly</small></div><div class="group"><button class="tool" id="sheet_export"><span class="glyph">▤</span>A3 drawing</button><button class="tool" id="flat_export"><span class="glyph">▱</span>Flat DXF</button><small>Documentation</small></div><input id="component_file" type="file" accept=".ezcad,.json" hidden>';
document.querySelector('.main').before(bar);bar.querySelectorAll('[data-work]').forEach(b=>b.onclick=()=>startFeature(b.dataset.work));$('sheet_export').onclick=()=>output('SHEET_SVG');$('flat_export').onclick=()=>output('FLAT_DXF');$('add_component').onclick=()=>{if(model.features.some(f=>f.type!=='component'&&!f.suppressed)){status('Start a new document for assembly components',true);return}$('component_file').click()};$('component_file').onchange=async()=>{try{const file=$('component_file').files[0];if(!file)return;const doc=JSON.parse(await file.text());draft={id:uid(),name:file.name,type:'component',document:doc,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0};mode='model';renderForm();draw()}catch(e){status(e.message,true)}finally{$('component_file').value=''}};
startFeature=function(type){if(!workshopTypes.includes(type))return oldStartFeature(type);const source=model.features.filter(f=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(f.type)&&!f.suppressed);if(['linear_pattern','circular_pattern','mirror'].includes(type)&&!source.length){status('Create a feature to pattern or mirror first',true);return}if(type==='hole'&&!mesh.properties){status('Create a solid before drilling',true);return}draft={id:uid(),type,name:labels[type]+' '+(model.features.filter(f=>f.type===type).length+1),source:source.find(f=>f.id===selected)?.id||source.at(-1)?.id,axis:type==='circular_pattern'?'Z':'X',count:3,spacing:15,angle:360,offset:0,x:0,y:0,plane:'XY',diameter:6,depth:10,hole_kind:'plain',head_diameter:10,head_depth:3,included_angle:90,pitch:1,major_diameter:8,thickness:2,radius:3,width:40,base:50,flange:20,k_factor:.4};if(type==='hole'){draft.offset=mesh.hybrid?.cad_bounds?.[1][2]??mesh.vertices.reduce((z,p)=>Math.max(z,p[2]),-Infinity);draft.start='surface';draft.extent='distance'}mode='model';renderForm();draw()};
formValues=function(){oldFormValues();if(!draft)return;for(const k of ['diameter','depth','head_diameter','head_depth','included_angle','pitch','major_diameter','count','spacing','thickness','radius','width','base','flange','k_factor','tx','ty','tz','rx','ry','rz'])if($('f_'+k))draft[k]=readNumeric('f_'+k);for(const k of ['source','axis','hole_kind','start','extent'])if($('f_'+k))draft[k]=$('f_'+k).value;if($('f_constraints'))try{draft.constraints=JSON.parse($('f_constraints').value)}catch{draft.constraints=null}};
function numberFields(f,fields){return fields.map(([key,label])=>field(label,'f_'+key,f[key])).join('')}
function appendField(html){const a=$('form').querySelector('.actions');a.insertAdjacentHTML('beforebegin',html)}
renderForm=function(){if(!draft||!workshopTypes.includes(draft.type)){oldRenderForm();if(!draft)return;const f=draft;if(f.type==='sketch'&&f.kind==='polygon'){appendField(field('Constraints JSON · vertex index i','f_constraints',JSON.stringify(f.constraints||[]),'text')+'<p>Types: fixed (x,y), horizontal, vertical, length (value), parallel, perpendicular, equal (j). Edge i joins vertex i to i+1.</p>');$('f_constraints').oninput=formValues;const applyHandler=$('apply').onclick;$('apply').onclick=()=>{formValues();if(!Array.isArray(draft.constraints)){status('Constraints must be a valid JSON array',true);return}applyHandler()}}if(['fillet','chamfer','shell'].includes(f.type)){appendField('<p id="selection_hint">'+(f.type==='shell'?'Click a visible face to select opening.':'Click visible edges to select or deselect.')+'</p><button id="clear_refs">Clear picked geometry</button>');$('clear_refs').onclick=()=>{delete f.edge_refs;delete f.face_ref;renderForm();draw()};if(model.features.some(x=>x.id===f.id)){appendField('<button id="reselect_input">Reselect on input body</button><p id="reselect_note">View geometry immediately before this feature to replace its selection.</p>');$('reselect_input').onclick=()=>loadSelectionInput(f)}updateSelectionHint()}if(f.type==='path'){appendField('<button id="draw_path">Draw XZ path</button><p>First point at origin, second on local Z. Remaining clicks set XZ coordinates. Finish with Apply.</p>');$('draw_path').onclick=()=>{f.path=[[0,0,0]];mode='sketch';fit();renderForm();draw()}}return}const f=draft;let h='<h3>'+escape(f.name)+'</h3><p>Exact model parameters · '+lengthUnit()+'</p>';if(f.type==='hole'){h+=select('Hole type','f_hole_kind',[['plain','Drilled'],['counterbore','Counterbore'],['countersink','Countersink'],['tapped','Tapped (nominal drill)']],f.hole_kind)+select('Start','f_start',[['surface','Part surface'],['plane','Entry plane offset']],f.start||'plane')+select('Termination','f_extent',[['through_all','Through All'],['distance','Blind depth']],f.extent||'distance')+select('Entry plane','f_plane',[['XY','XY'],['XZ','XZ'],['YZ','YZ']],f.plane)+numberFields(f,[['x','Center X'],['y','Center Y'],['offset','Entry plane offset'],['diameter','Drill diameter'],['depth','Depth'],['head_diameter','Head diameter'],['head_depth','Counterbore depth'],['included_angle','Countersink included angle'],['major_diameter','Thread major diameter'],['pitch','Thread pitch']])+'<p>Drill points along negative plane normal. Part surface and Through All follow thickness changes. Tapped mode stores thread dimensions; no physical helix.</p>'}else if(['linear_pattern','circular_pattern','mirror'].includes(f.type)){h+=select('Source feature','f_source',model.features.filter(x=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(x.type)&&!x.suppressed&&x.id!==f.id).map(x=>[x.id,x.name]),f.source)+select('Global axis / mirror normal','f_axis',axisOptions,f.axis)+numberFields(f,f.type==='mirror'?[['offset','Mirror plane offset']]:[['count','Total instances'],[f.type==='linear_pattern'?'spacing':'angle',f.type==='linear_pattern'?'Spacing':'Total angle (degrees)']])+'<p>Repeats the source feature and its original join or cut operation.</p>'}else if(f.type==='sheet_metal'){h+=numberFields(f,[['thickness','Thickness'],['radius','Inside bend radius'],['width','Width'],['base','Base tangent length'],['flange','Flange tangent length'],['k_factor','K factor']])+'<p>Single 90° bend. Flat DXF uses bend allowance, not outer dimensions.</p>'}else{h+=numberFields(f,[['tx','Translate X'],['ty','Translate Y'],['tz','Translate Z'],['rx','Rotate X (°)'],['ry','Rotate Y (°)'],['rz','Rotate Z (°)']])+'<p>Fixed component placement. Imported part history is embedded in the document.</p>'}$('form').innerHTML=h+'<div class="actions"><button class="primary" id="apply">Apply feature</button><button id="cancel">Cancel</button></div>';$('form').querySelectorAll('input,select').forEach(el=>el.oninput=formValues);$('apply').onclick=()=>{formValues();apply(copy(draft))};$('cancel').onclick=cancel};
function updateSelectionHint(){if($('selection_hint')&&draft){if(draft.edge_refs?.length)$('selection_hint').textContent=draft.edge_refs.length+' edge(s) selected';else if(draft.face_ref)$('selection_hint').textContent='One face selected'}}
function bary(a,b,c,x,y){const den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(den)<1e-9)return -Infinity;const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/den,v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/den,w=1-u-v;return Math.min(u,v,w)>=-1e-6?u*a[2]+v*b[2]+w*c[2]:-Infinity}
function frontFace(x,y,data=selectionGeometry()){let z=-Infinity,hit=null;for(const f of data.face_meshes||[]){const vs=f.vertices.map(v=>project(v));for(const t of f.triangles){const d=bary(...t.map(i=>vs[i]),x,y);if(d>z){z=d;hit=f}}}return {z,hit}}
function same(a,b){
    if(!a||!b)return false;
    if(JSON.stringify(a)===JSON.stringify(b))return true;
    const x=a.topology,y=b.topology;
    if(!x&&!y)return false;
    if(!x||!y||a.kind!==b.kind||x.scheme!==y.scheme||!['rect-extrusion-v1','circle-extrusion-v1'].includes(x.scheme))return false;
    if(!x.source||!y.source||!Array.isArray(x.role)||!Array.isArray(y.role)||x.role.length!==y.role.length)return false;
    const fields=['sketch','extrusion','plane','direction'];
    return fields.every(k=>Object.hasOwn(x.source,k)&&Object.hasOwn(y.source,k)&&x.source[k]===y.source[k])
        && (x.source.extent||'one_side')===(y.source.extent||'one_side')
        && x.role.every((v,i)=>v===y.role[i]);
}
let selectionInput=null,selectionLoadSerial=0;
let committedSelection={model,data:mesh};
function committedGeometry(){
    // commit() installs the new model and mesh before rendering any controls.
    if(committedSelection.model!==model)committedSelection={model,data:mesh};
    return committedSelection.data;
}
function hasSelectionInput(){
    return !!draft&&selectionInput?.draft===draft&&selectionInput?.model===model;
}
function selectionGeometry(){
    return hasSelectionInput()?selectionInput.data:committedGeometry();
}
function featureDisplayGeometry(displayMesh){
    // The preview renderer temporarily swaps mesh. That explicit display
    // choice must win, while native picks continue using the input body.
    return hasSelectionInput()&&displayMesh===committedGeometry()?selectionInput.data:displayMesh;
}
const selectionShowMesh=showMesh;
showMesh=function(data,doFit=false){
    committedSelection={model,data};
    return selectionShowMesh(data,doFit);
};
async function loadSelectionInput(f,options={}){
    const base=model, revision=requestId, serial=++selectionLoadSerial;
    const history=options.history===true;
    const current=()=>draft===f&&model===base&&requestId===revision&&selectionLoadSerial===serial;
    const button=options.button||$('reselect_input')||$('extent_pick_face');if(button)button.disabled=true;
    try{
        status('Loading feature input geometry…');
        const response=await fetch('/api/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:base,[history?'history_before':'before_feature']:f.id})});
        const data=await response.json();
        if(!current())return false;
        if(!response.ok)throw Error(data.error||'Cannot rebuild feature input');
        if(data.hybrid||(!history&&(!data.properties||!data.edge_refs?.length)))throw Error('No native solid input available');
        if(history&&(!Array.isArray(data.vertices)||!Array.isArray(data.datums)||!Array.isArray(data.construction)))throw Error('Invalid history preview receipt');
        selectionInput={draft:f,model:base,data};
        // The shared preview controller can invalidate its previous receipt
        // before the input body is displayed. This is not a document edit.
        document.dispatchEvent(new CustomEvent('ezcad:feature-input-ready',{detail:{featureId:f.id}}));
        draw();status('Feature input displayed; select edges or face');
        if($('reselect_note'))$('reselect_note').textContent='Picking from the input body. Feature changes may display a live preview.';
        return true;
        return true;
    }catch(e){if(current())status(e.message,true);return false}
    finally{if(current()&&button)button.disabled=false}
}
// Edge treatment picks are handled by the command-local select-through controller below.

draw=function(){
    const displayMesh=mesh,source=selectionGeometry();
    // A transient preview may set mesh for the duration of draw(). Preserve
    // that render while using the committed/input body for selection overlays.
    mesh=featureDisplayGeometry(displayMesh);
    try{
        oldDraw();
        if(!draft||mode!=='model')return;
        for(const [i,r] of (source.edge_refs||[]).entries())if(draft.edge_refs?.some(s=>same(s,r))){
            const p=source.edges[i].map(v=>project(v));
            for(let j=1;j<p.length;j++)line(p[j-1],p[j],'#bcf36b',3);
        }
        const faces=[draft.face_ref,...(draft.face_refs||[])].filter(Boolean);
        ctx.save();try{
            ctx.fillStyle='#bcf36b55';
            for(const f of source.face_meshes||[])if(faces.some(r=>same(r,f.ref)))for(const t of f.triangles){
                ctx.beginPath();t.forEach((i,j)=>{const p=project(f.vertices[i]);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.fill();
            }
        }finally{ctx.restore()}
    }finally{mesh=displayMesh}
};
drawSketch=function(){if(draft?.type!=='path')return oldDrawSketch();const f=draft;draft=null;oldDrawSketch();draft=f;const ps=(f.path||[]).map(v=>sketchProject([v[0],v[2]]));for(let i=1;i<ps.length;i++)line(ps[i-1],ps[i],'#bcf36b',2);for(const p of ps){ctx.fillStyle='#bcf36b';ctx.beginPath();ctx.arc(p[0],p[1],3,0,2*Math.PI);ctx.fill()}};
c.addEventListener('pointerdown',e=>{if(e.button!==0||keyMode||mode!=='sketch'||draft?.type!=='path')return;e.stopImmediatePropagation();c.focus();const p=sketchUnproject(...loc(e));draft.path.push([draft.path.length===1?0:p[0],0,p[1]]);renderForm();draw()},true);
output=async function(fmt,v='iso'){try{status('Exporting '+fmt+'…');const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model,format:fmt,sketch:selectedSketch()?.id,view:v})});if(!r.ok)throw Error((await r.json()).error);download(await r.blob(),fmt==='FLAT_DXF'?'flat-pattern.dxf':fmt==='SHEET_SVG'?'drawing-a3.svg':'part.'+fmt.toLowerCase());status(fmt+' exported')}catch(e){status(e.message,true)}};
renderForm();draw();

// Explicit sketch session and soft inference. Inferred geometry never adds permanent constraints.
const sketchGroup=document.createElement('div');sketchGroup.className='group';sketchGroup.innerHTML='<button class="tool" id="new_sketch" title="Start 2D Sketch (S)"><span class="glyph">▧</span>Start 2D Sketch</button><button class="tool" id="finish_sketch" disabled><span class="glyph">✓</span>Finish Sketch</button><button class="tool" id="cancel_sketch" disabled><span class="glyph">×</span>Cancel</button><small>Sketch session</small>';document.querySelector('.ribbon').prepend(sketchGroup);
const dimensionCommand=document.createElement('button');dimensionCommand.id='ribbon_sketch_dimension';dimensionCommand.className='tool';dimensionCommand.textContent='Dimension';sketchGroup.append(dimensionCommand);dimensionCommand.onclick=()=>{if(draft?.type!=='sketch'||!draft.kind){status('Start a sketch and draw geometry first',true);return}if(draft.region_entities&&!$('entity_dimension'))$('multi_entity_start')?.click();if($('entity_dimension'))$('entity_dimension').click();else if(!window.ezcadStartPrimitiveDimension?.())status('Select supported sketch geometry',true)};
const sketchCSS=document.createElement('style');sketchCSS.textContent='#new_sketch{min-width:105px;color:var(--accent);background:#263429;border:1px solid #4c6740;font-weight:650}#finish_sketch:not(:disabled){background:var(--accent);color:#182113;border-color:var(--accent);font-weight:650}#finish_sketch:not(:disabled) .glyph{color:#182113}.plane-choice{display:flex;flex-direction:column;gap:7px;margin:12px 0}.plane-choice button{text-align:left;padding:12px 10px}.plane-choice button b{color:var(--accent);display:inline-block;min-width:30px}.sketch-tool-grid{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:12px 0}';document.head.append(sketchCSS);
const sessionRender=renderForm,sessionStart=startSketch,sessionFeature=startFeature,sessionDraw=drawSketch,sessionEdit=edit,sessionUnproject=sketchUnproject;
let inferSketch=true,editDrag=null,snapHint='',isEditingProfile=false;
const sketchActive=()=>draft?.type==='sketch'||draft?.type==='sketch_setup';
function newSketchCommand(){if(draft){status('Finish or cancel the active command first',true);return}isEditingProfile=false;draft={id:uid(),name:'Sketch '+(model.features.filter(f=>f.type==='sketch').length+1),type:'sketch_setup',plane:'XY',offset:0};mode='model';points=[];renderForm();setView('iso');fitSketchTargets();status('Click a plane or planar face in the viewport')}
function fitSketchTargets(){
  const pts=[[0,0,0],...(mesh.datums||[]).map(d=>d.origin).filter(Boolean),...(mesh.vertices||[])];
  if(pts.length===1){fit();return}
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const p of pts)for(let i=0;i<3;i++){lo[i]=Math.min(lo[i],p[i]);hi[i]=Math.max(hi[i],p[i])}
  view.center=lo.map((v,i)=>(v+hi[i])/2);view.px=view.py=0;
  const b=basis(),bounds=[0,0];
  for(const p of pts){const q=sub(p,view.center);for(let i=0;i<2;i++)bounds[i]=Math.max(bounds[i],Math.abs(dot(q,b[i])))}
  view.zoom=Math.max(.02,Math.min(500,.30*W()/Math.max(1,bounds[0]),.30*H()/Math.max(1,bounds[1])));draw();
}
function chooseSketchPlane(plane){const o=readNumeric('new_plane_offset');if(!Number.isFinite(o)||Math.abs(o)>1e6){status('Invalid plane offset',true);return}draft={...draft,type:'sketch',kind:null,plane,offset:o,x:0,y:0,w:60,h:40,r:15,rotation:0,points:[]};mode='sketch';points=[];cursor=null;fit();renderForm();draw();status('Select a sketch tool')}
startSketch=function(kind){const placementMode=kind==='center_rectangle'?'center':'corner';if(kind==='center_rectangle')kind='rectangle';if(draft?.type==='sketch_setup'){status('Select a plane first',true);return}if(draft?.type==='sketch'&&draft.kind===kind){if(kind==='rectangle'&&placementState(draft).mode!==placementMode){const p=placementState(draft);if(p.phase==='anchored'){status('Press Escape to end the current placement first',true);return}if(p.phase==='placed'){status('Finish the current rectangle first',true);return}resetPrimitivePlacement(draft,placementMode);renderForm();draw()}else if(primitivePlacement.get(draft)?.phase==='inactive'){resetPrimitivePlacement(draft,placementMode);renderForm();draw()}return;}if(draft?.type==='sketch'&&draft.kind&&!confirm('Replace the current sketch profile?'))return;if(draft&&draft.type!=='sketch'){status('Finish or cancel the active command first',true);return}const existing=draft?.type==='sketch'?{id:draft.id,name:draft.name,plane:draft.plane,offset:draft.offset,reference:draft.reference,datum_ref:draft.datum_ref,face_source:draft.face_source,sketch_face:draft.sketch_face}:null;isEditingProfile=false;sessionStart(kind);if(['rectangle','circle','ellipse','slot'].includes(kind))resetPrimitivePlacement(draft,placementMode);if(existing)Object.assign(draft,existing);renderForm();draw()};
startFeature=function(type){if(sketchActive()){status('Finish Sketch before creating a feature',true);return}return sessionFeature(type)};
edit=function(f){isEditingProfile=f.type==='sketch';sessionEdit(f);renderForm();draw()};
renderForm=function(){const active=sketchActive();$('new_sketch').classList.toggle('active',active);$('finish_sketch').disabled=!(draft?.type==='sketch'&&draft.kind);$('cancel_sketch').disabled=!active;
if(draft?.type==='sketch_setup'){$('vlabel').textContent='SELECT SKETCH PLANE';$('hint').textContent='Click an origin plane or planar face in the viewport';$('form').innerHTML='<h3>Start 2D Sketch</h3><p>Click a translucent plane in the viewport, or use these alternate controls. Offset creates a parallel construction plane.</p>'+field('Plane offset (mm)','new_plane_offset',draft.offset)+'<div class="plane-choice"><button data-plane="XY"><b>XY</b> Top</button><button data-plane="XZ"><b>XZ</b> Front</button><button data-plane="YZ"><b>YZ</b> Right</button></div><button id="cancel">Cancel</button>';$('form').querySelectorAll('[data-plane]').forEach(b=>b.onclick=()=>chooseSketchPlane(b.dataset.plane));$('cancel').onclick=cancel;return}
if(draft?.type==='sketch'&&!draft.kind){$('vlabel').textContent='SKETCH SPACE · '+draft.plane;$('hint').textContent='Choose a profile tool from the ribbon or Properties';$('form').innerHTML='<h3>'+escape(draft.name)+'</h3><p>'+escape(draft.plane)+' plane · offset '+fmt(draft.offset)+' mm. Choose the geometry to create.</p><div class="sketch-tool-grid">'+[['rectangle','Corner Rectangle'],['center_rectangle','Center Rectangle'],['circle','Circle'],['polygon','Polyline'],['ellipse','Ellipse'],['slot','Slot'],['open_line','Open line (Rib)']].map(([k,l])=>'<button data-profile="'+k+'">'+l+'</button>').join('')+'</div><button id="cancel">Cancel Sketch</button>';$('form').querySelectorAll('[data-profile]').forEach(b=>b.onclick=()=>startSketch(b.dataset.profile));$('cancel').onclick=cancel;return}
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
renderForm=function(){closeMotion();motionBaseRender();if(draft?.type!=='component')return;const f=draft,j=f.joint||{kind:'fixed',axis:[0,0,1],pivot:[0,0,0],min:-180,max:180,value:0};const ix=model.features.findIndex(x=>x.id===f.id);const earlier=model.features.slice(0,ix<0?model.features.length:ix).filter(x=>x.type==='component'&&!x.suppressed);const html='<h3 style="margin-top:18px">Assembly joint</h3>'+select('Parent component','joint_parent',[['','World / grounded'],...earlier.map(x=>[x.id,x.name])],f.parent||'')+select('Joint type','joint_kind',[['fixed','Rigid'],['revolute','Revolute (deg)'],['slider','Slider (mm)']],j.kind)+field('Parent-local axis XYZ','joint_axis',JSON.stringify(j.axis),'text')+field('Parent-local pivot XYZ (mm)','joint_pivot',JSON.stringify(j.pivot),'text')+field('Minimum','joint_min',j.min)+field('Maximum','joint_max',j.max)+field('Driven position','joint_value',j.value)+'<p>Component placement is its zero pose relative to the parent. A moving joint requires a parent.</p>';const a=$('form').querySelector('.actions');a.insertAdjacentHTML('beforebegin',html);const previous=$('apply').onclick;$('apply').onclick=()=>{try{const kind=$('joint_kind').value;f.parent=$('joint_parent').value||null;f.joint={kind,axis:JSON.parse($('joint_axis').value),pivot:JSON.parse($('joint_pivot').value),min:Number($('joint_min').value),max:Number($('joint_max').value),value:kind==='fixed'?0:Number($('joint_value').value)};previous()}catch(e){status(e.message,true)}}};
const driveButton=document.createElement('button');driveButton.className='tool';driveButton.id='drive_joint';driveButton.innerHTML='<span class="glyph">⏵</span>Drive joint';$('add_component').after(driveButton);driveButton.onclick=openMotion;
function openMotion(){if(draft){status('Finish or cancel the current feature first',true);return}closeMotion();const parts=model.features.filter(f=>f.type==='component'&&!f.suppressed&&['revolute','slider'].includes(f.joint?.kind)&&!f.joint.coupling);if(!parts.length){status('Define a revolute or slider joint on a component first',true);return}const m={original:model,originalMesh:mesh,driver:parts.find(f=>f.id===selected)||parts[0],serial:0,play:false};motionSession=m;renderMotionPanel(m,parts)}
function renderMotionPanel(m,parts){const j=m.driver.joint,unit=j.kind==='revolute'?'°':' mm';$('form').innerHTML='<h3>Drive assembly joint</h3><p>Rigid-body motion · transient preview</p>'+select('Moving component','motion_driver',parts.map(f=>[f.id,f.name]),m.driver.id)+field('Range start','motion_start',j.min)+field('Range end','motion_end',j.max)+field('Scan samples','motion_samples',21)+'<label for="motion_value">Position <b id="motion_label">'+fmt(j.value)+unit+'</b></label><input id="motion_value" type="range" min="'+j.min+'" max="'+j.max+'" step="any" value="'+j.value+'" style="width:100%;margin:10px 0;accent-color:var(--accent)"><div class="actions"><button id="motion_play">Play</button><button id="motion_scan">Check range</button></div><div class="actions"><button class="primary" id="motion_apply">Apply pose</button><button id="motion_close">Close</button></div><p id="motion_result">No range scan yet.</p><p>Range scans detect positive-volume intersections at discrete samples, not continuous collision-free travel.</p>';
$('motion_driver').onchange=()=>{m.play=false;m.serial++;m.driver=parts.find(f=>f.id===$('motion_driver').value);showMesh(m.originalMesh);renderMotionPanel(m,parts)};$('motion_value').oninput=()=>{m.play=false;$('motion_play').textContent='Play';previewMotion(m,Number($('motion_value').value))};$('motion_play').onclick=async()=>{if(m.play){m.play=false;$('motion_play').textContent='Play';return}const a=Number($('motion_start').value),b=Number($('motion_end').value);if(!Number.isFinite(a)||!Number.isFinite(b)||Math.min(a,b)<j.min||Math.max(a,b)>j.max){status('Motion range must be within joint limits',true);return}m.play=true;$('motion_play').textContent='Stop';for(let i=0;i<=30&&m.play&&motionSession===m;i++){const q=a+(b-a)*i/30;$('motion_value').value=q;if(!await previewMotion(m,q))break;await new Promise(r=>setTimeout(r,35))}m.play=false;if(motionSession===m)$('motion_play').textContent='Play'};
$('motion_scan').onclick=async()=>{m.play=false;$('motion_play').textContent='Play';const serial=++m.serial;const out=$('motion_result');out.textContent='Checking exact intersections…';try{const r=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:'motion_scan',model:m.original,driver:m.driver.id,start:Number($('motion_start').value),end:Number($('motion_end').value),samples:Number($('motion_samples').value)})});const data=await r.json();if(motionSession!==m||m.serial!==serial)return;if(!r.ok)throw Error(data.error);const bad=data.frames.filter(f=>f.interferences.length);out.textContent=bad.length?bad.length+' / '+data.frames.length+' sampled poses interfere. First at '+fmt(bad[0].value)+unit+'.':'No overlap detected at '+data.frames.length+' sampled poses.';out.style.color=bad.length?'#ff9d90':'var(--accent)'}catch(e){if(motionSession===m&&m.serial===serial)out.textContent=e.message}};
$('motion_apply').onclick=()=>{const next=motionDocument(m,Number($('motion_value').value)),id=m.driver.id;closeMotion();commit(next,id)};$('motion_close').onclick=()=>{closeMotion();renderForm();status('Motion preview closed')};}
function motionDocument(m,q){const next=copy(m.original);next.features.find(f=>f.id===m.driver.id).joint.value=q;return next}
async function previewMotion(m,q){const serial=++m.serial;if(motionSession!==m||model!==m.original)return false;$('motion_label').textContent=fmt(q)+(m.driver.joint.kind==='revolute'?'°':' mm');try{const data=await build(motionDocument(m,q));if(motionSession!==m||m.serial!==serial||model!==m.original)return false;showMesh(data);status('Motion preview · pose not saved');return true}catch(e){if(motionSession===m&&m.serial===serial)status(e.message,true);return false}}
renderForm();draw();

// Simple parametric spur gear command.
const gearRender=renderForm;
const gearButton=document.createElement('button');gearButton.className='tool';gearButton.id='gear_generator';gearButton.innerHTML='<span class="glyph">⚙</span>Gear Generator';document.querySelector('[data-work="hole"]').before(gearButton);
gearButton.onclick=()=>{if(draft){status('Finish or cancel the active command first',true);return}if(model.features.some(f=>f.type==='component'&&!f.suppressed)){status('Generate a gear in its own part document first',true);return}draft={id:uid(),type:'gear',name:'Gear '+(model.features.filter(f=>f.type==='gear').length+1),teeth:24,pitch_system:lengthUnit()==='in'?'dp':'module',pitch_size:lengthUnit()==='in'?12:2,pressure_angle:20,width:8,bore:10,backlash:0};mode='model';renderForm();draw()};
renderForm=function(){gearRender();if(draft?.type!=='gear')return;const f=draft;$('form').innerHTML='<h3>⚙ Spur Gear Generator</h3><p>Choose a standard pitch and tooth count. Lengths in '+lengthUnit()+'; module remains metric and diametral pitch remains teeth/in.</p>'+field('Number of teeth','g_teeth',f.teeth)+select('Pitch system','g_pitch_system',[['module','Metric module (mm)'],['dp','Diametral pitch (teeth/in)']],f.pitch_system)+field('Module / DP','g_pitch_size',f.pitch_size)+field('Face width (mm)','g_width',f.width)+field('Bore diameter (mm)','g_bore',f.bore)+'<details><summary>Advanced tooth settings</summary>'+field('Pressure angle (°)','g_pressure_angle',f.pressure_angle)+field('Tooth thickness reduction (mm)','g_backlash',f.backlash)+'</details><p id="gear_dims"></p><div class="actions"><button class="primary" id="apply">Generate gear</button><button id="cancel">Cancel</button></div><details><summary>Gear pair calculator</summary>'+field('Mating gear teeth','g_mate',48)+'<button id="gear_pair">Calculate pair</button><p id="gear_pair_result"></p></details><p>Spline-interpolated involute flanks; radial root transitions. Not cutter-generated root geometry.</p>';
function readGear(){for(const k of ['teeth','pitch_size','width','bore','pressure_angle','backlash'])f[k]=readNumeric('g_'+k);f.pitch_system=$('g_pitch_system').value;const m=f.pitch_system==='dp'?25.4/f.pitch_size:f.pitch_size;const z=f.teeth;const risk=z<2/Math.sin(f.pressure_angle*Math.PI/180)**2;$('gear_dims').textContent=Number.isFinite(m)&&m>0?'Pitch Ø '+fmt(displayLength(m*z))+' '+lengthUnit()+' · Outside Ø '+fmt(displayLength(m*(z+2)))+' '+lengthUnit()+(risk?' · Undercut risk':''): 'Enter valid pitch'}
$('form').querySelectorAll('input,select').forEach(e=>e.oninput=readGear);$('apply').onclick=()=>{readGear();apply(copy(f))};$('cancel').onclick=cancel;$('gear_pair').onclick=async()=>{readGear();try{const r=await fetch('/api/gear',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gear:f,mate:{...f,teeth:Number($('g_mate').value),bore:0}})});const d=await r.json();if(!r.ok)throw Error(d.error);if(draft!==f)return;$('gear_pair_result').textContent='Center distance '+fmt(d.center_distance_mm)+' mm · driven / driver '+fmt(d.driven_deg_per_driver_deg)}catch(e){if(draft===f)$('gear_pair_result').textContent=e.message}};readGear()};
renderForm();draw();

// Joint couplings and analytical mechanism workbench.
const mechanismRender=renderForm;
renderForm=function(){mechanismRender();if(draft?.type!=='component')return;const f=draft,c=f.joint?.coupling||{},ix=model.features.findIndex(x=>x.id===f.id),sources=model.features.slice(0,ix<0?model.features.length:ix).filter(x=>x.type==='component'&&!x.suppressed&&x.joint?.kind==='revolute');const html='<h3 style="margin-top:15px">Mechanical coupling</h3>'+select('Coupling','c_kind',[['','Independent'],['gear','Gear pair'],['ratio','Rotary ratio'],['rack','Rack and pinion'],['screw','Lead screw']],c.kind||'')+select('Driver','c_source',[['','Select driver'],...sources.map(x=>[x.id,x.name])],c.source||'')+field('Driver teeth','c_driver_teeth',c.driver_teeth||24)+field('Driven teeth','c_driven_teeth',c.driven_teeth||48)+field('Pitch radius (mm)','c_pitch_radius',c.pitch_radius||10)+field('Lead (mm/rev)','c_lead',c.lead||4)+field('Rotary ratio','c_ratio',c.ratio??1)+select('Direction','c_sign',[['1','Normal'],['-1','Reverse']],String(c.sign??1))+field('Driven offset','c_offset',c.offset||0);$('form').querySelector('.actions').insertAdjacentHTML('beforebegin',html);function showCoupling(){const kind=$('c_kind').value;for(const [k,types] of Object.entries({source:['gear','ratio','rack','screw'],driver_teeth:['gear'],driven_teeth:['gear'],pitch_radius:['rack'],lead:['screw'],ratio:['ratio'],sign:['gear','ratio','rack','screw'],offset:['gear','ratio','rack','screw']}))$('c_'+k).closest('.field').hidden=!types.includes(kind)}$('c_kind').onchange=showCoupling;showCoupling();$('apply').onclick=()=>{try{formValues();const kind=$('joint_kind').value;f.parent=$('joint_parent').value||null;f.joint={kind,axis:JSON.parse($('joint_axis').value),pivot:JSON.parse($('joint_pivot').value),min:Number($('joint_min').value),max:Number($('joint_max').value),value:kind==='fixed'?0:Number($('joint_value').value)};if($('c_kind').value){const c={kind:$('c_kind').value,source:$('c_source').value};for(const k of ['driver_teeth','driven_teeth','pitch_radius','lead','ratio','sign','offset'])c[k]=readNumeric('c_'+k);f.joint.coupling=c}apply(copy(f))}catch(e){status(e.message,true)}}};
const mechButton=document.createElement('button');mechButton.className='tool';mechButton.id='mechanism_tools';mechButton.innerHTML='<span class="glyph">⌘</span>Mechanisms';$('drive_joint').after(mechButton);
const motionSequenceButton=document.createElement('button');motionSequenceButton.className='tool';motionSequenceButton.id='motion_sequence_editor';motionSequenceButton.textContent='Motion sequence';mechButton.after(motionSequenceButton);
mechButton.onclick=()=>{if(draft){status('Finish the current command first',true);return}closeMotion();const host=$('form');const movable=model.features.filter(f=>f.type==='component'&&!f.suppressed&&['slider','revolute','cylindrical'].includes(f.joint?.kind)&&!f.joint.coupling&&!model.loop_closure?.passive_joints.includes(f.id));const id=movable[0]?.id||'joint-id',initial=copy(movable[0]?.joint.value??0);const targetValue=typeof initial==='object'?{...initial,translation_mm:initial.translation_mm+1}:initial+1;const limits=typeof initial==='object'?{translation_mm:5,rotation_deg:30}:5;const presets={timed_trajectory:{waypoints:[{[id]:initial},{[id]:targetValue}],velocity_limits:{[id]:limits},acceleration_limits:{[id]:limits},resolution:{[id]:typeof initial==='object'?{translation_mm:1,rotation_deg:5}:1},max_dt_s:.1},trajectory_plan:{goal:{[id]:targetValue},resolution:{[id]:typeof initial==='object'?{translation_mm:2,rotation_deg:5}:movable[0]?.joint.kind==='revolute'?5:2},max_checks:1200},closed_loop_scan:{driver:id,start:0,end:90,samples:11},fourbar:{ground:40,crank:10,coupler:40,rocker:10,angle:60,branch:1},inverse_kinematics:{tip:id,point:[0,0,0],target:[0,20,0],joints:[id],tolerance:.01},cartesian_path:{tip:id,point:[0,0,0],joints:[id],waypoints:[{time:1,position_mm:[0,20,0]}],samples_per_segment:5,tolerance:.01},motion_sequence:{keyframes:[{time:0,joints:{[id]:initial}},{time:1,joints:{[id]:targetValue}}],samples_per_segment:5},swept_envelope:{component:id,poses:[{[id]:initial},{[id]:targetValue}],obstacles:[]}};host.innerHTML='<h3>Mechanism analysis</h3><p>Four-bar closure, position/orientation IK, Cartesian path following, synchronized keyframes and sampled swept volume. For pose IK add orientation_deg [X,Y,Z] in world coordinates; Cartesian waypoints may each include orientation_deg. Length values are mm in this analysis JSON. Trajectory planning uses bounded joint-space search and sampled solid interference checks; supply goal and coordinate resolution for each selected joint. Timed trajectories use rest-to-rest quintic segments; supply positive velocity and acceleration limits for every coordinate.</p>'+select('Analysis','mech_op',[['fourbar','Four-bar linkage'],['closed_loop_scan','Native closed-loop scan'],['inverse_kinematics','Position / orientation IK'],['cartesian_path','Cartesian path following'],['trajectory_plan','Obstacle-avoiding trajectory'],['timed_trajectory','Velocity / acceleration limited trajectory'],['motion_sequence','Motion sequence'],['swept_envelope','Swept envelope']],'fourbar')+'<label for="mech_params">Parameters · JSON</label><textarea id="mech_params" rows="10" style="width:100%;background:#101719;color:inherit;border:1px solid #394849;font:11px monospace"></textarea><div class="actions"><button class="primary" id="mech_run">Analyze</button><button id="mech_close">Close</button></div><pre id="mech_result" style="white-space:pre-wrap;overflow-wrap:anywhere;font:11px monospace"></pre>';function preset(){$('mech_params').value=JSON.stringify(presets[$('mech_op').value],null,2);$('mech_result').textContent=''}$('mech_op').onchange=preset;preset();$('mech_close').onclick=renderForm;$('mech_run').onclick=async()=>{const out=$('mech_result');try{out.textContent='Calculating…';const r=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:$('mech_op').value,model,parameters:JSON.parse($('mech_params').value)})});const d=await r.json();if(!r.ok)throw Error(d.error);out.textContent=JSON.stringify(d,null,2)}catch(e){out.textContent=e.message}}};
renderForm();draw();

// Assembly hardware and explicit optional library management.
function hardwarePanel(libraryOnly=false){
    if(draft){status('Finish or cancel the active command first',true);return}
    closeMotion();
    const base=model,host=$('form');
    const parts=base.features.filter(f=>f.type==='component'&&!f.suppressed);
    let reviewed=null, serial=0;
    let panel;
    const same=()=>model===base&&panel&&$('hw_panel')===panel&&panel.parentElement===host;
    const request=async(path,body)=>{const r=await fetch(path,body===undefined?undefined:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||'Request failed');return d};
    host.innerHTML='<div id="hw_panel"><h3>'+ (libraryOnly?'Component Library':'Place Hardware') +'</h3><p>Native editable geometry. Starter hardware is built in; optional packs download only on request.</p><div id="hw_packs"></div><div id="hw_catalog"></div><div id="hw_options"></div><p id="hw_result" role="status"></p><button id="hw_close">Close</button></div>';
    panel=$('hw_panel');
    $('hw_close').onclick=()=>{serial++;renderForm()};
    if(!libraryOnly&&(base.hardware_mates||[]).length){
        const box=document.createElement('div');
        const heading=document.createElement('h3');heading.textContent='Associative stacks';box.append(heading);
        for(const mate of base.hardware_mates){
            const line=document.createElement('div'),label=document.createElement('span');
            label.textContent=(mate.catalog?.thread_label||'Hardware')+' · '+mate.component_id+' ';
            line.append(label);
            for(const remove of [false,true]){
                const b=document.createElement('button');b.textContent=remove?'Remove stack':'Detach';
                b.onclick=async()=>{if(!same())return;invalidate();const current=serial;
                    try{const d=await request('/api/hardware',{version:1,operation:'hardware_mate_detach',model:base,parameters:{prefix:mate.prefix,remove}});
                        if(same()&&current===serial)await commit(d.model,null)
                    }catch(e){if(same()&&current===serial)report(e.message)}};
                line.append(b)
            }
            box.append(line)
        }
        panel.insertBefore(box,$('hw_close'))
    }
    const report=t=>{if(same())$('hw_result').textContent=t};
    function invalidate(){reviewed=null;serial++;if($('hw_apply'))$('hw_apply').disabled=true;report('Review required before placement.')}
    function options(data){
        if(libraryOnly||!parts.length){$('hw_options').textContent=libraryOnly?'Installed hardware is available in Place Hardware.':'Insert two components with matching through holes first.';return}
        const out=$('hw_options');
        out.innerHTML=select('Entry component','hw_component',parts.map(f=>[f.id,f.name||f.id]),parts.find(f=>f.id===selected)?.id||parts[0].id)+
            '<div class="field"><label for="hw_hole">Entry hole</label><select id="hw_hole"></select></div>'+
            select('Standard','hw_system',[['inch','Imperial'],['metric','Metric']],base.units==='mm'?'metric':'inch')+
            '<div class="field"><label for="hw_size">Fastener size</label><select id="hw_size"></select></div>'+
            '<label><input id="hw_head" type="checkbox" checked> Head washer</label><label><input id="hw_nut" type="checkbox" checked> Nut washer</label>'+
            '<div class="field"><label for="hw_pitches">Minimum protrusion (thread pitches)</label><input id="hw_pitches" type="number" value="2" min="0" max="10" step="1"></div>'+
            '<div class="actions"><button id="hw_review">Review stack</button><button id="hw_apply" class="primary" disabled>Place hardware</button></div>';
        function fill(el,items){el.replaceChildren();for(const [v,t] of items){const o=document.createElement('option');o.value=v;o.textContent=t;el.append(o)}}
        function holes(){const part=parts.find(f=>f.id===$('hw_component').value);const fs=part?.document?.features||[];
            const hs=fs.filter(f=>f.type==='hole'&&!f.suppressed&&(f.hole_kind||'plain')==='plain');
            const ids=hs.map(f=>[f.id,f.name||f.id]);
            for(const p of fs.filter(f=>['linear_pattern','circular_pattern'].includes(f.type)&&!f.suppressed&&hs.some(h=>h.id===f.source))){
                const n=Number(p.count);if(Number.isInteger(n)&&n>=2&&n<=100){ids.push(['pattern:'+p.id,'Entire pattern · '+(p.name||p.id)]);for(let i=1;i<n;i++)ids.push([p.id+'@'+i,(p.name||p.id)+' · '+(i+1)])}
            }
            fill($('hw_hole'),ids.length?ids:[['','No eligible hole feature']]);invalidate()}
        function sizes(){fill($('hw_size'),[['','Automatic (unique match)'],...data.catalog.entries.filter(e=>e.system===$('hw_system').value).map(e=>[e.designation,e.thread_label])]);invalidate()}
        $('hw_component').onchange=holes;$('hw_system').onchange=sizes;
        for(const id of ['hw_hole','hw_size','hw_head','hw_nut','hw_pitches'])$(id).onchange=invalidate;
        holes();sizes();
        function args(){if(!$('hw_hole').value)throw Error('Select an entry hole');const pick=$('hw_hole').value,source=pick.startsWith('pattern:')?{pattern_id:pick.slice(8)}:{feature_id:pick};return {component_id:$('hw_component').value,...source,system:$('hw_system').value,fastener:$('hw_size').value||null,head_washer:$('hw_head').checked,nut_washer:$('hw_nut').checked,protrusion_pitches:Number($('hw_pitches').value)}}
        $('hw_review').onclick=async()=>{invalidate();const token=++serial;try{const parameters=args();report('Checking hole stack…');const d=await request('/api/hardware',{version:1,operation:parameters.pattern_id?'hardware_pattern_plan':'hardware_stack_plan',model:base,parameters});if(!same()||token!==serial)return;reviewed=parameters;$('hw_apply').disabled=false;if(d.stack_count){report(d.stack_count+' stacks · '+d.hardware.thread_label+' · bolt lengths '+fmt(displayLength(d.min_length_mm))+' to '+fmt(displayLength(d.max_length_mm))+' '+lengthUnit());return}report(d.hardware.thread_label+' · grip '+fmt(displayLength(d.grip_mm))+' '+lengthUnit()+' · bolt '+fmt(displayLength(d.length_mm))+' '+lengthUnit()+' · protrusion '+fmt(displayLength(d.protrusion_mm))+' '+lengthUnit())}catch(e){if(same()&&token===serial)report(e.message)}};
        $('hw_apply').onclick=async()=>{if(!reviewed||!same())return;if(JSON.stringify(args())!==JSON.stringify(reviewed)){invalidate();return}const parameters={...reviewed,hardware_prefix:uid()},token=++serial;$('hw_apply').disabled=true;report('Generating and checking hardware…');try{const d=await request('/api/hardware',{version:1,operation:parameters.pattern_id?'hardware_pattern_place':'hardware_stack_place',model:base,parameters});if(!same()||token!==serial)return;await commit(d.model,d.hardware_ids.bolt)}catch(e){if(same()&&token===serial){report(e.message);$('hw_apply').disabled=false}}};
    }
    function render(data){if(!same())return;const list=$('hw_packs');list.replaceChildren();const starter=document.createElement('p');starter.textContent='Starter Hardware · 4 sizes · built in';list.append(starter);
        for(const pack of data.packs){const line=document.createElement('div'),label=document.createElement('span'),button=document.createElement('button');label.textContent=pack.name+' · '+pack.state+' ';button.textContent=pack.state==='installed'?'Remove':'Download';line.append(label,button);list.append(line);
            button.onclick=async()=>{invalidate();const token=++serial;for(const b of list.querySelectorAll('button'))b.disabled=true;report('Updating library…');try{const d=await request('/api/component-library',{operation:pack.state==='installed'?'remove':'install',pack_id:pack.id});if(same()&&token===serial){render(d);report('Library updated. Existing assemblies retain embedded hardware.')}}catch(e){if(same()&&token===serial){report(e.message);for(const b of list.querySelectorAll('button'))b.disabled=false}}};
        }
        $('hw_catalog').textContent=data.catalog.entries.map(e=>e.thread_label).join(' · ');options(data)
    }
    request('/api/component-library').then(render).catch(e=>report(e.message))
}


// Assembly picks use the same depth convention as rasterSolid/frontFace.
function matePickPoint(x,y,data){
    const hit=frontFace(x,y,data);
    if(!hit.hit)return null;
    const b=basis(),u=(x-W()/2-view.px)/view.zoom,v=(H()/2+view.py-y)/view.zoom;
    return {face:hit.hit,point:view.center.map((c,i)=>c+u*b[0][i]+v*b[1][i]+hit.z*b[2][i])};
}
let mateViewportSession=null;
c.addEventListener('click',e=>{
    const s=mateViewportSession;
    if(!s||!s.active()||!s.role||e.button!==0||keyMode||draft||mode!=='model')return;
    e.stopImmediatePropagation();
    s.pick(...loc(e))
},true);
const matePreviousDraw=draw;
draw=function(){
    matePreviousDraw();
    const s=mateViewportSession;
    if(!s||!s.active()||mode!=='model'||draft)return;
    for(const [role,mark] of Object.entries(s.marks)){
        const p=project(mark.point),front=frontFace(p[0],p[1],s.data);
        if(front.z>p[2]+Math.max(.15,1/view.zoom))continue;
        ctx.save();ctx.strokeStyle=role==='moving'?'#bcf36b':'#7fc8e6';
        ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=2;
        ctx.beginPath();ctx.arc(p[0],p[1],7,0,2*Math.PI);ctx.stroke();
        ctx.font='bold 12px sans-serif';ctx.fillText(role==='moving'?'M':'R',p[0]+10,p[1]-8);ctx.restore()
    }
};
function assemblyMatePanel(simultaneous=false){
    if(simultaneous&&model.closed_loop?.grounded_ids?.length>1){status('This panel edits one grounded component; use the headless interface for multiple grounds',true);return}
    if(draft){status('Finish or cancel the active command first',true);return}
    closeMotion();
    const base=model,parts=base.features.filter(f=>f.type==='component'&&!f.suppressed);
    if(parts.length<2){status('Insert at least two components first',true);return}
    const host=$('form');
    host.innerHTML='<div id="am_panel"><h3>Assembly Constraints</h3><p>Select two component-local faces. Add constraints, review all saved mates, then apply atomically.</p><div id="am_select"></div><div id="am_queue"></div><label><input type="checkbox" id="am_free"> Accept remaining degrees of freedom</label><div class="actions"><button id="am_review">Review</button><button id="am_apply" disabled class="primary">Apply mates</button><button id="am_remove">Remove saved mates</button><button id="am_close">Close</button></div><p id="am_status" role="status"></p></div>';
    const panel=$('am_panel');
    let serial=0,faceCache={},queue=simultaneous?copy(base.closed_loop?.mates||[]):[],candidate=null;
    const active=()=>model===base&&$('am_panel')===panel;
    const say=s=>{if(active())$('am_status').textContent=s};
    const request=async(op,parameters)=>{const r=await fetch('/api/hardware',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:op,model:base,parameters})});const d=await r.json();if(!r.ok)throw Error(d.error||'Mate request failed');return d};
    const options=(el,rows)=>{el.replaceChildren();for(const [v,label] of rows){const o=document.createElement('option');o.value=v;o.textContent=label;el.append(o)}};
    const invalidate=()=>{serial++;candidate=null;$('am_apply').disabled=true};
    const choices=parts.map(f=>[f.id,f.name||f.id]);
    $('am_select').innerHTML=select('Moving component','am_moving',choices,parts.find(f=>f.id===selected)?.id||parts[1].id)+select('Reference component','am_fixed',choices,parts[0].id)+
        '<div class="field"><label for="am_mface">Moving face (local coordinates)</label><select id="am_mface"></select><button id="am_pick_moving" type="button">Pick moving face on model</button></div><div class="field"><label for="am_fface">Reference face (local coordinates)</label><select id="am_fface"></select><button id="am_pick_fixed" type="button">Pick reference face on model</button></div><div class="field"><label for="am_kind">Suggested constraint</label><select id="am_kind"></select></div>'+
        '<label><input type="checkbox" id="am_opposed"> Opposite axis direction</label><div class="field" id="am_offset_row"><label for="am_offset">Offset ('+lengthUnit()+')</label><input type="number" id="am_offset" value="0" step="any"></div><div class="field" id="am_angle_row"><label for="am_angle">Angle (degrees)</label><input type="number" id="am_angle" value="90" min="0" max="180" step="any"></div><button id="am_add" disabled>Add constraint</button>';
    if(simultaneous){
        panel.querySelector('h3').textContent='Closed-loop Constraints';
        const ground=document.createElement('div');
        ground.innerHTML=select('Grounded component','am_ground',choices,base.closed_loop?.grounded_ids?.[0]||parts[0].id);
        panel.insertBefore(ground,$('am_select'));$('am_ground').onchange=invalidate;
        $('am_remove').textContent='Remove loop graph';
    }
    const session={active,data:null,role:null,marks:{},pick:null};
    mateViewportSession=session;
    const clearPicks=()=>{session.role=null;session.marks={};draw()};
    async function arm(role){
        if(!active())return;
        session.role=role;
        say('Loading selectable faces…');
        try{
            if(!session.data)session.data=await request('mate_pick_geometry',{});
            if(!active()||session.role!==role)return;
            say('Click the visible '+role+' face on the selected component.');
        }catch(e){if(active()){session.role=null;say(e.message)}}
    }
    session.pick=(x,y)=>{
        if(!session.data){say('Face geometry is still loading.');return}
        const role=session.role,hit=matePickPoint(x,y,session.data);
        if(!hit){say('No visible face at that point.');return}
        const id=$(role==='moving'?'am_moving':'am_fixed').value;
        if(hit.face.component_id!==id){say('Clicked another component. Select it in the component list first.');return}
        if(!hit.face.ref){say('This surface does not support assembly mates.');return}
        const ix=(faceCache[id]||[]).findIndex(r=>same(r.reference,hit.face.ref));
        if(ix<0){say('Face reference changed or is unavailable. Reload constraints.');return}
        $(role==='moving'?'am_mface':'am_fface').value=String(ix);
        session.marks[role]={point:hit.point};session.role=null;
        draw();suggestions()
    };
    $('am_pick_moving').onclick=()=>arm('moving');$('am_pick_fixed').onclick=()=>arm('fixed');
    const label=r=>r.geometry.kind+' · center '+r.geometry.point.map(x=>fmt(displayLength(x))).join(', ')+' · axis '+r.geometry.axis.map(x=>fmt(x)).join(', ')+(r.geometry.radius?' · R '+fmt(displayLength(r.geometry.radius)):'');
    async function getFaces(id){if(!faceCache[id])faceCache[id]=(await request('mate_faces',{component_id:id})).faces;return faceCache[id]}
    function drawQueue(){const list=$('am_queue');list.replaceChildren();for(let i=0;i<queue.length;i++){const row=document.createElement('div'),text=document.createElement('span'),b=document.createElement('button');text.textContent=(simultaneous?queue[i].moving_id+' / ':'')+queue[i].kind+' · '+(parts.find(f=>f.id===queue[i].fixed_id)?.name||queue[i].fixed_id)+' ';b.textContent='Remove';b.onclick=()=>{queue.splice(i,1);invalidate();drawQueue()};row.append(text,b);list.append(row)}$('am_review').disabled=!queue.length;$('am_remove').disabled=simultaneous?!base.closed_loop:!(base.assembly_mates||[]).some(r=>r.moving_id===$('am_moving').value)}
    function picked(){const m=$('am_moving').value,f=$('am_fixed').value;return {moving_id:m,moving_ref:faceCache[m]?.[Number($('am_mface').value)]?.reference,fixed_id:f,fixed_ref:faceCache[f]?.[Number($('am_fface').value)]?.reference}}
    function kindFields(){const k=$('am_kind').value;$('am_offset_row').hidden=k!=='offset';$('am_angle_row').hidden=k!=='angle';$('am_opposed').checked=k==='coincident';$('am_opposed').disabled=['perpendicular','angle','tangent'].includes(k)}
    async function suggestions(){invalidate();const token=serial;$('am_add').disabled=true;options($('am_kind'),[]);try{const p=picked();if(!p.moving_ref||!p.fixed_ref||p.moving_id===p.fixed_id)return;const d=await request('mate_suggest',p);if(!active()||token!==serial)return;options($('am_kind'),d.suggestions.map(k=>[k,k]));kindFields();$('am_add').disabled=!d.suggestions.length;say('Select a compatible constraint.')}catch(e){if(active()&&token===serial)say(e.message)}}
    async function loadFaces(){clearPicks();invalidate();const token=serial;$('am_add').disabled=true;const m=$('am_moving').value,f=$('am_fixed').value;options($('am_mface'),[]);options($('am_fface'),[]);try{const a=await getFaces(m),b=await getFaces(f);if(!active()||token!==serial)return;options($('am_mface'),a.map((r,i)=>[String(i),label(r)]));options($('am_fface'),b.map((r,i)=>[String(i),label(r)]));await suggestions()}catch(e){if(active()&&token===serial)say(e.message)}}
    function loadSaved(){const id=$('am_moving').value,r=(base.assembly_mates||[]).find(x=>x.moving_id===id);if(!simultaneous){queue=copy(r?.mates||[]);$('am_free').checked=!!r?.accept_underconstrained;}else if(!queue.length)$('am_free').checked=!!base.closed_loop?.accept_underconstrained;const fixed=choices.filter(x=>x[0]!==id);options($('am_fixed'),fixed);drawQueue();loadFaces()}
    $('am_moving').onchange=loadSaved;$('am_fixed').onchange=loadFaces;$('am_mface').onchange=()=>{delete session.marks.moving;draw();suggestions()};$('am_fface').onchange=()=>{delete session.marks.fixed;draw();suggestions()};$('am_kind').onchange=kindFields;$('am_free').onchange=invalidate;
    $('am_add').onclick=()=>{const p=picked(),k=$('am_kind').value;if(!p.moving_ref||!p.fixed_ref||!k)return;if(!simultaneous)delete p.moving_id;const spec={...p,kind:k};if(!['perpendicular','angle','tangent'].includes(k))spec.opposed=$('am_opposed').checked;if(k==='offset')spec.offset_mm=Number($('am_offset').value)*lengthScale();if(k==='angle')spec.angle_deg=Number($('am_angle').value);if(queue.length>=(simultaneous?32:12)){say('Constraint limit reached');return}queue.push(spec);invalidate();drawQueue();say('Constraint added. Review before applying.')};
    $('am_review').onclick=async()=>{invalidate();const token=serial;try{say('Solving saved constraint graph…');const args={mates:copy(queue),accept_underconstrained:$('am_free').checked};
        const d=await request(simultaneous?'loop_save':'mate_save',simultaneous?{...args,grounded_ids:[$('am_ground').value]}:{...args,moving_id:$('am_moving').value});if(!active()||token!==serial)return;
        if(!d.model){say('Loop not accepted: '+(d.interferences?.length?'interference':d.requires_underconstrained_acceptance?'accept remaining freedom':('closure residual '+d.max_residual_mm_equivalent)));return}
        candidate=d.model;$('am_apply').disabled=false;const r=simultaneous?d:d.diagnostics.find(x=>x.moving_id===$('am_moving').value);say('Reviewed: '+r.remaining_dof+' remaining DOF · no interference')}catch(e){if(active()&&token===serial)say(e.message)}};
    $('am_apply').onclick=async()=>{if(!active()||!candidate)return;const next=candidate;invalidate();await commit(next,$('am_moving').value)};
    $('am_remove').onclick=async()=>{invalidate();const token=serial;try{const d=await request(simultaneous?'loop_remove':'mate_remove',simultaneous?{}:{moving_id:$('am_moving').value});if(active()&&token===serial)await commit(d.model,$('am_moving').value)}catch(e){if(active()&&token===serial)say(e.message)}};
    $('am_close').onclick=()=>{invalidate();mateViewportSession=null;renderForm();draw()};if(simultaneous)$('am_free').checked=!!base.closed_loop?.accept_underconstrained;loadSaved();
}


/* Constrained drag: map screen movement to the inferred rigid freedom.
   Only commit a re-solved, collision-checked endpoint on pointer release. */
let constrainedDragSession=null;
function dragProjection(info,mode,point,projectPoint){
    const axis=info.axis,pivot=info.pivot_mm;
    let direction=axis;
    if(mode==='rotate'){
        const r=point.map((x,i)=>x-pivot[i]);
        direction=cross(axis,r).map(x=>x*Math.PI/180);
    }
    const p=projectPoint(point),q=projectPoint(point.map((x,i)=>x+direction[i]));
    const dx=q[0]-p[0],dy=q[1]-p[1],den=dx*dx+dy*dy;
    if(den<1e-6)return null;
    return (x,y)=>(x*dx+y*dy)/den;
}
c.addEventListener('pointerdown',e=>{
    const s=constrainedDragSession;
    if(!s?.active()||!s.armed||!s.data||e.button!==0||keyMode||draft||mode!=='model')return;
    e.stopImmediatePropagation();e.preventDefault();c.focus();
    const [x,y]=loc(e),hit=matePickPoint(x,y,s.data);
    if(!hit||hit.face.component_id!==s.info.moving_id){s.say('Click a visible face on the selected constrained component.');return}
    const motion=$('cm_mode').value,delta=dragProjection(s.info,motion,hit.point,project);
    if(!delta){s.say('Orbit the model or pick farther from the joint axis.');return}
    s.drag={x,y,delta,motion,pointer:e.pointerId};s.armed=false;c.setPointerCapture(e.pointerId);
    s.say('Drag along the allowed freedom; release to verify and apply.')
},true);
c.addEventListener('pointermove',e=>{
    const s=constrainedDragSession,d=s?.drag;
    if(!s?.active()||!d||d.pointer!==e.pointerId)return;
    e.stopImmediatePropagation();
    const [x,y]=loc(e),limit=s.limits?.[d.motion]??(d.motion==='rotate'?360:1000);
    d.amount=Math.max(-limit,Math.min(limit,d.delta(x-d.x,y-d.y)));
    $('cm_amount').value=Number((d.motion==='rotate'?d.amount:d.amount/lengthScale()).toFixed(5));
    s.say('Requested motion: '+$('cm_amount').value+' '+(d.motion==='rotate'?'degrees':lengthUnit())+' · release to solve')
},true);
c.addEventListener('pointerup',e=>{
    const s=constrainedDragSession,d=s?.drag;
    if(!s?.active()||!d||d.pointer!==e.pointerId)return;
    e.stopImmediatePropagation();s.drag=null;
    if(c.hasPointerCapture(e.pointerId))c.releasePointerCapture(e.pointerId);
    if(Math.abs(d.amount||0)>1e-8)s.apply(d.motion,d.amount);else s.say('No movement requested.')
},true);
c.addEventListener('pointercancel',e=>{
    const s=constrainedDragSession;
    if(s?.drag?.pointer===e.pointerId){s.drag=null;s.armed=false;s.say('Drag canceled.')}
},true);
function constrainedMotionPanel(){
    if(model.closed_loop)return loopMotionPanel();
    if(draft){status('Finish or cancel the active command first',true);return}
    closeMotion();
    const base=model,rows=base.assembly_mates||[],host=$('form');
    if(!rows.length){status('Save assembly constraints before using constrained motion',true);return}
    host.innerHTML='<div id="cm_panel"><h3>Constrained Motion</h3><p>Joint suggestions are inferred from saved mates. Drag or enter a signed increment. Release validates the endpoint; this is not a continuous collision sweep.</p>'+
        select('Component','cm_component',rows.map(r=>[r.moving_id,base.features.find(f=>f.id===r.moving_id)?.name||r.moving_id]),rows.find(r=>r.moving_id===selected)?.moving_id||rows[0].moving_id)+
        '<p id="cm_joint"></p><div class="field"><label for="cm_mode">Motion</label><select id="cm_mode"></select></div><div class="field"><label id="cm_amount_label" for="cm_amount">Increment</label><input id="cm_amount" type="number" step="any" value="0"></div><div class="actions"><button id="cm_apply" disabled>Apply increment</button><button id="cm_drag" disabled>Drag in viewport</button><button id="cm_close">Close</button></div><p id="cm_status" role="status"></p></div>';
    const panel=$('cm_panel'),active=()=>model===base&&$('cm_panel')===panel&&!draft;
    let serial=0;
    const say=text=>{if(active())$('cm_status').textContent=text};
    const call=async(operation,parameters)=>{const r=await fetch('/api/hardware',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation,model:base,parameters})});const d=await r.json();if(!r.ok)throw Error(d.error||'Constrained motion failed');return d};
    const s={active,say,armed:false,drag:null,info:null,data:null,apply:null};
    constrainedDragSession=s;
    function enable(ok){$('cm_apply').disabled=!ok;$('cm_drag').disabled=!ok}
    function modeLabel(){$('cm_amount_label').textContent='Increment ('+($('cm_mode').value==='rotate'?'degrees':lengthUnit())+')'}
    async function load(){
        const token=++serial;s.armed=false;s.drag=null;s.info=null;enable(false);$('cm_mode').replaceChildren();say('Analyzing saved mates…');
        try{const info=await call('mate_motion_info',{moving_id:$('cm_component').value});if(!active()||token!==serial)return;s.info=info;
            $('cm_joint').textContent=info.joint_kind+' · '+info.remaining_dof+' remaining DOF';
            for(const m of info.modes){const o=document.createElement('option');o.value=m;o.textContent=m==='rotate'?'Rotate':'Slide';$('cm_mode').append(o)}
            modeLabel();enable(info.modes.length>0);say(info.modes.length?'Suggested motion verified against finite mate-equation probes.':'No simple supported joint motion inferred.')
        }catch(e){if(active()&&token===serial)say(e.message)}
    }
    s.apply=async(motion,amount)=>{
        if(!active()||!s.info?.modes.includes(motion))return;
        const token=++serial;s.armed=false;enable(false);say('Solving and checking interference…');
        try{const d=await call('mate_motion_move',{moving_id:s.info.moving_id,mode:motion,amount});if(!active()||token!==serial)return;
            if(!await commit(d.model,s.info.moving_id)&&active())enable(true)
        }catch(e){if(active()&&token===serial){say(e.message);enable(true)}}
    };
    $('cm_component').onchange=load;$('cm_mode').onchange=()=>{s.armed=false;modeLabel()};
    $('cm_apply').onclick=()=>{const m=$('cm_mode').value,n=Number($('cm_amount').value);s.apply(m,m==='rotate'?n:n*lengthScale())};
    $('cm_drag').onclick=async()=>{
        const token=++serial;s.armed=false;say('Preparing viewport picking…');
        try{if(!s.data)s.data=await call('mate_pick_geometry',{});if(active()&&token===serial){s.armed=true;say('Grab a visible face of the selected component and drag.')}}
        catch(e){if(active()&&token===serial)say(e.message)}
    };
    $('cm_close').onclick=()=>{serial++;s.armed=false;s.drag=null;constrainedDragSession=null;renderForm();draw()};load()
}


function loopMotionPanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    closeMotion();
    const base=model,host=$('form');
    host.innerHTML='<div id="cm_panel"><h3>Drive Closed Loop</h3><p>Select a grounded coaxial input. Drag or enter an increment; all other links solve at sampled positions. No continuous collision guarantee.</p><div class="field"><label for="cm_component">Driver</label><select id="cm_component"></select></div><div class="field"><label for="cm_mode">Motion</label><select id="cm_mode"><option value="rotate">Rotate</option><option value="slide">Slide</option></select></div><div class="field"><label id="cm_amount_label" for="cm_amount">Increment (degrees)</label><input id="cm_amount" type="number" step="any" value="15"></div><div class="actions"><button id="cm_apply" disabled>Drive increment</button><button id="cm_drag" disabled>Drag input</button><button id="cm_close">Close</button></div><p id="cm_status" role="status"></p></div>';
    const panel=$('cm_panel'),active=()=>model===base&&$('cm_panel')===panel&&!draft;
    let serial=0,drivers=[];
    const say=text=>{if(active())$('cm_status').textContent=text};
    const call=async(operation,parameters)=>{const r=await fetch('/api/hardware',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation,model:base,parameters})});const d=await r.json();if(!r.ok)throw Error(d.error||'Loop motion failed');return d};
    const s={active,say,armed:false,drag:null,info:null,data:null,apply:null,limits:{rotate:90,slide:40}};
    constrainedDragSession=s;
    function enable(ok){$('cm_apply').disabled=!ok;$('cm_drag').disabled=!ok;$('cm_component').disabled=!ok;$('cm_mode').disabled=!ok}
    function choose(){s.armed=false;s.drag=null;s.info=drivers.find(d=>String(d.mate_index)===$('cm_component').value);enable(!!s.info)}
    s.apply=async(motion,amount)=>{
        if(!active()||!s.info)return;
        const token=++serial;s.armed=false;enable(false);say('Solving sampled mechanism motion…');
        try{const d=await call('loop_drive',{mate_index:s.info.mate_index,mode:motion,amount});
            if(!active()||token!==serial)return;
            if(!d.model){say(d.reason+' at sample '+d.blocked_sample);enable(true);return}
            if(!await commit(d.model,s.info.moving_id)&&active())enable(true)
        }catch(e){if(active()&&token===serial){say(e.message);enable(true)}}
    };
    $('cm_component').onchange=choose;
    $('cm_mode').onchange=()=>{s.armed=false;$('cm_amount_label').textContent='Increment ('+($('cm_mode').value==='rotate'?'degrees':lengthUnit())+')'};
    $('cm_apply').onclick=()=>{const m=$('cm_mode').value,n=Number($('cm_amount').value);s.apply(m,m==='rotate'?n:n*lengthScale())};
    $('cm_drag').onclick=async()=>{
        const token=++serial;s.armed=false;say('Preparing input geometry…');
        try{if(!s.data)s.data=await call('mate_pick_geometry',{});if(active()&&token===serial){s.armed=true;say('Grab a visible face of the selected input and drag. Limit 90 degrees or 40 mm per increment.')}}catch(e){if(active()&&token===serial)say(e.message)}
    };
    $('cm_close').onclick=()=>{serial++;s.armed=false;s.drag=null;constrainedDragSession=null;renderForm();draw()};
    enable(false);
    call('loop_drive_info',{}).then(d=>{if(!active())return;drivers=d.drivers;for(const row of drivers){const o=document.createElement('option');o.value=row.mate_index;o.textContent=row.moving_id+' / '+row.ground_id;$('cm_component').append(o)}choose();say(drivers.length?'Choose motion and drive; all samples must close.':'No grounded coaxial input available.')}).catch(e=>say(e.message))
}

// Task-oriented ribbon. Move existing buttons, preserving their original handlers and IDs.
(()=>{
const genGroup=document.createElement('div');genGroup.className='group';genGroup.innerHTML='<button class="tool" id="mesh_import">Import Mesh</button><button class="tool" id="mesh_base">Add Base</button><button class="tool" id="mesh_combine">Combine Mesh</button><button class="tool" id="insert_image">Insert Image</button><button class="tool" id="auto_sketch">Auto Sketch</button><button class="tool" id="pdf_to_cad">PDF to CAD</button><button class="tool" id="image_to_mesh">Image to Mesh</button><button class="tool" id="human_reconstruction">Human Reconstruction</button><button class="tool" id="multi_view">Multi-View Reconstruction</button><button class="tool" id="text_to_cad">Text to CAD</button>';document.querySelector('.ribbon').append(genGroup);$('mesh_import').onclick=importMeshPanel;$('mesh_base').onclick=addMeshBase;$('mesh_combine').onclick=combineMeshPanel;$('insert_image').onclick=insertSketchImage;$('auto_sketch').onclick=()=>generationPanel('trace');$('pdf_to_cad').onclick=()=>generationPanel('pdf');$('image_to_mesh').onclick=()=>generationPanel('photo');$('human_reconstruction').onclick=humanGeneratePanel;$('multi_view').onclick=multiViewPanel;$('text_to_cad').onclick=textGenerationPanel;
const smGroup=document.createElement('div');smGroup.className='group';smGroup.innerHTML='<button class="tool" id="sm_face">Face</button><button class="tool" id="sm_flange">Flange</button><button class="tool" id="sm_tab">Tab</button><button class="tool" id="sm_slot">Slot</button><button class="tool" id="sm_hole">Hole</button><button class="tool" id="sm_cut">Cut</button><button class="tool" id="sm_unfold">Unfold</button><button class="tool" id="sm_refold">Refold</button><button class="tool" id="sm_flat">Flat Pattern</button>';document.querySelector('.ribbon').append(smGroup);for(const key of ['face','flange','tab','slot','hole','cut'])$('sm_'+key).onclick=()=>startSheetFeature(key);$('sm_unfold').onclick=()=>sheetView(true);$('sm_refold').onclick=()=>sheetView(false);$('sm_flat').onclick=sheetPatternPanel;
const stepConvert=document.createElement('button');stepConvert.id='sm_step_convert';stepConvert.className='tool';stepConvert.textContent='Convert to Sheet Metal';smGroup.append(stepConvert);stepConvert.onclick=()=>window.EZSheetWorkspace.open();
const wbGroup=document.createElement('div');wbGroup.className='group';wbGroup.innerHTML='<button class="tool" id="wb_fair">FAI Report</button><button class="tool" id="wb_cam">Facing Preview</button><button class="tool" id="wb_fea">Structural Analysis</button><button class="tool" id="wb_parameters">Parameters</button>';document.querySelector('.ribbon').append(wbGroup);$('wb_fair').onclick=()=>window.EZWorkbenches?.fair();$('wb_cam').onclick=()=>window.EZWorkbenches?.cam();$('wb_fea').onclick=()=>window.EZWorkbenches?.fea();$('wb_parameters').onclick=()=>window.EZWorkbenches?.parameters();
const surfaceCommands=[['surface_patch','Patch'],['surface_extrude','Surface Extrude'],['surface_revolve','Surface Revolve'],['surface_sweep','Surface Sweep'],['surface_loft','Surface Loft'],['surface_trim','Trim'],['surface_extend','Extend'],['surface_stitch','Stitch'],['surface_thicken','Thicken']];
for(const [id,label] of surfaceCommands){const b=document.createElement('button');b.id=id+'_cmd';b.className='tool';b.textContent=label;wbGroup.append(b);b.onclick=()=>startNativeSurface(id,label)}
const inspectCommand=document.createElement('button');inspectCommand.id='inspect_native_cmd';inspectCommand.className='tool';inspectCommand.textContent='Inspect Geometry';wbGroup.append(inspectCommand);inspectCommand.onclick=()=>inspectNativeGeometry();
const datumButton=document.createElement('button');datumButton.className='tool';datumButton.id='offset_datum';datumButton.textContent='Offset Plane';wbGroup.append(datumButton);datumButton.onclick=()=>startOffsetDatum();
const projectCommand=document.createElement('button');projectCommand.className='tool';projectCommand.id='ribbon_project_geometry';projectCommand.textContent='Project Geometry';wbGroup.append(projectCommand);projectCommand.onclick=()=>{if(draft?.type!=='sketch'){status('Start a sketch and choose a plane first',true);return}if(!draft.kind)startSketch('polygon');$('project_geometry')?.click()};
for(const [id,label,kind] of [['datum_point_cmd','Construction Point','datum_point'],['datum_axis_cmd','Construction Axis','datum_axis'],['body_boolean_cmd','Combine Bodies','body_boolean']]){
    const button=document.createElement('button');button.id=id;button.className='tool';button.textContent=label;wbGroup.append(button);button.onclick=()=>startConstruction(kind);
}
for(const [id,label,type] of [['split_body_cmd','Split Body','split_body'],['press_pull_cmd','Press Pull','press_pull'],['offset_face_cmd','Offset Face','offset_face']]){
    const button=document.createElement('button');button.id=id;button.className='tool';button.textContent=label;wbGroup.append(button);button.onclick=()=>startNativeFaceOperation(type);
}
for(const [id,label,kind] of [['native_rib','Rib','rib'],['native_web','Web','web'],['native_emboss','Emboss','emboss'],['native_boundary_fill','Boundary Fill','boundary_fill']]){
    const button=document.createElement('button');button.id=id;button.className='tool';button.textContent=label;wbGroup.append(button);button.onclick=()=>startReinforce(kind);
}
const moveCommand=document.createElement('button');moveCommand.className='tool';moveCommand.id='native_move_copy';moveCommand.textContent='Move / Copy';wbGroup.append(moveCommand);moveCommand.onclick=()=>startNativeMoveCopy();
const hardwareGroup=document.createElement('div');hardwareGroup.className='group';hardwareGroup.innerHTML='<button class="tool" id="hardware_place">Place Hardware</button><button class="tool" id="component_library">Component Library</button><button class="tool" id="assembly_constraints">Assembly Constraints</button><button class="tool" id="loop_constraints">Closed-loop Constraints</button><button class="tool" id="constrained_motion">Constrained Motion</button>';document.querySelector('.ribbon').append(hardwareGroup);$('hardware_place').onclick=()=>hardwarePanel(false);$('component_library').onclick=()=>hardwarePanel(true);$('assembly_constraints').onclick=()=>assemblyMatePanel(false);$('loop_constraints').onclick=()=>assemblyMatePanel(true);$('constrained_motion').onclick=constrainedMotionPanel;
const specs=[
['#new_sketch','Start 2D Sketch','Choose a plane','sketch','Sketch Session','Start a 2D sketch on the top, front or right plane.','sketch'],
['#finish_sketch','Finish Sketch','Keep your profile','sketch','Sketch Session','Save the closed sketch so it can become a solid.','check'],
['#cancel_sketch','Cancel Sketch','Discard changes','sketch','Sketch Session','Exit the current sketch without applying the changes.','cross'],

['#loop_constraints','Closed-loop Constraints','Simultaneous mates','assembly','Assemble','Build a simultaneous constraint graph with a grounded component.','loopconstraints'],
['#constrained_motion','Constrained Motion','Drag / joint suggestions','assembly','Assemble','Move a saved underconstrained component within an inferred slider or rotary freedom.','constrainedmotion'],
['#assembly_constraints','Constraints','Assembly mates','assembly','Assemble','Save geometry-driven constraints and review remaining freedom.','constraints'],
['#hardware_place','Place Hardware','Bolt nut washer stack','assembly','Assemble','Review a native through-hole stack and place compatible hardware.','hardware'],
['#component_library','Component Library','Optional downloads','assembly','Assemble','Manage built-in and downloadable hardware catalogs.','library'],
['#native_move_copy','Move / Copy','Translate rotate rigid placement duplicate','solid','Modify','Move the current native solid result, or create a separated copy of one solid.','movecopy'],
['#native_rib','Rib','Straight finite reinforcement','solid','Create','Create a connected finite-width straight rib.','rib'],
['#native_web','Web','Multiple straight reinforcing segments','solid','Create','Create a connected network of finite-width reinforcing segments.','web'],
['#native_emboss','Emboss','Planar raise or recess','solid','Create','Raise or recess a closed sketch linked to a planar face.','emboss'],
['#native_boundary_fill','Boundary Fill','Select bounded solid cell','solid','Modify','Select one exact bounded cell formed by two independent solids.','boundaryfill'],
['#split_body_cmd','Split Body','Plane split separate solids','solid','Modify','Split one native solid with an origin or construction plane.','splitbody'],
['#press_pull_cmd','Press Pull','Move planar face by signed distance','solid','Modify','Push or pull a prismatic planar face.','presspull'],
['#offset_face_cmd','Offset Face','Offset planar face','solid','Modify','Apply an exact signed planar face offset to a prismatic solid.','offsetface'],
['#datum_point_cmd','Construction Point','Reference point XYZ','solid','Construct','Create an exact construction point.','datumpoint'],
['#datum_axis_cmd','Construction Axis','Reference axis between points','solid','Construct','Create an axis from two points.','datumaxis'],
['#body_boolean_cmd','Combine Bodies','Boolean union cut intersect','solid','Modify','Combine independently created native bodies.','combinebody'],
['#ribbon_project_geometry','Project Geometry','Include solid edges, associative sketch reference','sketch','Create','Project existing native edges onto the active sketch plane.','projectgeometry'],
['#ribbon_sketch_dimension','Dimension','D · Length, diameter, distance, angle','sketch','Create','Select geometry and place a driving dimension in the viewport. Double-click a dimension to edit.','dimension'],
['#offset_datum','Offset Plane','Associative construction plane','solid','Construct','Create a signed offset from an origin or previous construction plane.','offsetplane'],
...surfaceCommands.map(([id,label])=>['#'+id+'_cmd',label,'Native B-rep surface','surface', ['surface_trim','surface_extend','surface_stitch','surface_thicken'].includes(id)?'Modify':'Create',label+' using exact native B-rep geometry.',id]),
['#inspect_native_cmd','Inspect Geometry','Measure distance area volume interference','solid','Inspect','Read exact edge lengths, face areas, solid bounds and body interference.','inspect'],
['#wb_parameters','Parameters','Named dimension equations','solid','Design','Edit dimensions and equations with automatic regeneration.','parameters'],
['#wb_fair','FAI Report','Inspection balloons and workbook','fair','Inspection','Extract, review and export first article characteristics.','fair'],
['#wb_cam','Facing Preview','Experimental machining workbench','cam','Machining','Plan a facing operation from the active solid.','cam'],
['#wb_fea','Structural Analysis','Experimental EZ FEA','fea','Analysis','Send one native solid to the separate local EZ FEA solver.','fea'],
['#sm_step_convert','Convert to Sheet Metal','Formed STEP flatten reverse development','fabricate','Convert','Open the integrated sheet metal workspace for formed STEP, K-factor, flat patterns and DXF.','convertmetal'],
['#sm_face','Face','Sheet metal base','fabricate','Create','Create a base panel with stock thickness, width and K factor.','sheetface'],
['#sm_flange','Flange','Straight bend','fabricate','Create','Append a straight flange to the end of the sheet with angle and inside radius.','bend'],
['#sm_tab','Tab','Panel edge tab','fabricate','Modify','Add a rectangular tab on a free panel edge.','sheettab'],
['#sm_slot','Slot','Rounded slot','fabricate','Modify','Cut a rounded slot through a selected planar panel.','slot'],
['#sm_hole','Hole','Sheet metal hole','fabricate','Modify','Cut a circular hole through a selected planar panel.','hole'],
['#sm_cut','Cut','Rectangular cutout','fabricate','Modify','Cut a rectangular opening in a selected planar panel.','sheetcut'],
['#sm_unfold','Unfold','Developed blank','fabricate','Flat Pattern','Display the neutral-axis flat blank with tabs and cutouts.','sheetunfold'],
['#sm_refold','Refold','Folded geometry','fabricate','Flat Pattern','Restore the formed solid without changing the feature tree.','refold'],
['#sm_flat','Flat Pattern','Bend allowance and DXF','fabricate','Flat Pattern','Inspect developed dimensions and bend table; export cut-only DXF or optional bend lines.','flatpattern'],
['#mesh_import','Import Mesh','GLB or STL','generation','Mesh','Import a mesh body into a parametric part.','meshbody'],
['#mesh_base','Add Base','Parametric solid','generation','Mesh','Create an editable circular or rectangular base below the mesh.','meshbase'],
['#mesh_combine','Combine Mesh','Mesh Boolean','generation','Mesh','Join or subtract the CAD solid and imported mesh.','meshcombine'],
['#insert_image','Insert Image','Image reference','sketch','Insert','Place an unmodified image on a sketch plane for manual tracing or Auto Sketch.','image'],
['#auto_sketch','Auto Sketch','Contour trace','generation','Generation','Place an image on a sketch plane and trace closed contours.','autosketch'],
['#pdf_to_cad','PDF to CAD','Vector drawing','generation','Generation','Generate editable sketches and extrusion from selected PDF vector profiles.','pdfcad'],
['#text_to_cad','Text to CAD','Offline dimensional prompt','generation','Generation','Review a native sketch and extrusion from explicit dimensions.','textcad'],
['#human_reconstruction','Human Reconstruction','3–48 photos','generation','Generation','Create a geometry-only head or subject model using local landmarks, neutral silhouettes and supported stereo detail.','human'],
['#multi_view','Multi-View Reconstruction','Photo set or video','generation','Generation','Reconstruct a shared 3D surface from overlapping photos or frames of a static subject.','multiview'],
['#image_to_mesh','Image to Mesh','Local reconstruction','generation','Generation','Export an exact photo reference or reconstruct an estimated mesh locally.','imagemesh'],
['[data-tool="rectangle"]','Corner Rectangle','Two opposite corners','sketch','Draw','Click the fixed first corner, then the opposite corner.','rect'],
['[data-tool="center_rectangle"]','Center Rectangle','Center and corner','sketch','Draw','Click the fixed center, then an outside corner.','centerrect'],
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
['[data-work="hole"]','Hole','Hole wizard','solid','Modify','Cut a plain, counterbored, countersunk or nominal tapped hole.','hole'],
['[data-feature="fillet"]','Fillet','Fillet','solid','Modify','Round selected edges using a specified radius.','fillet'],
['[data-feature="chamfer"]','Chamfer','Chamfer','solid','Modify','Cut a straight bevel along selected edges.','chamfer'],
['[data-feature="scale"]','Scale','Uniform scale','solid','Modify','Resize the current solid about its origin or center of mass.','scale'],
['[data-feature="shell"]','Shell','Shell','solid','Modify','Remove a face and leave walls of a chosen thickness.','shell'],
['[data-work="linear_pattern"]','Rectangular Pattern','Linear pattern','solid','Modify','Pattern a previous additive or cutting feature along one axis.','linear'],
['[data-work="circular_pattern"]','Circular Pattern','Circular pattern','solid','Modify','Copy a feature around an axis at angular intervals.','radial'],
['[data-work="mirror"]','Mirror','Reflect across plane','solid','Modify','Create a reflected copy of an additive or cutting feature.','mirror'],
['[data-work="sheet_metal"]','Contour Flange (Legacy)','Sheet metal','fabricate','Legacy','Create the original single 90-degree flange model. Use Face and Flange for new sheet metal documents.','bend'],
['#flat_export','Export Flat Pattern','Flat DXF','fabricate','Fabricate','Export the developed sheet metal blank with tabs and cutouts.','flatdxf'],
['#add_component','Place Component','Build an assembly','assembly','Assemble','Insert a saved native part into an empty or existing assembly.','placecomponent'],
['#assembly_mates','Constraint','Native face mates','assembly','Assemble','Pick visible component faces, solve and preview assembly constraints.','mate'],
['#drive_joint','Drive Joint','Drive motion','assembly','Assemble','Move an independent joint through its travel and check sampled interference.','drivejoint'],
['#motion_sequence_editor','Motion Sequence','Synchronized keyframes','assembly','Assemble','Edit, check and play synchronized native joint keyframes.','sequence'],
['#mechanism_tools','Mechanisms','Mechanisms','assembly','Assemble','Calculate linkages, inverse kinematics, sequences and sampled swept envelopes.','mechanism'],
['#drawing','Drawing View','2D drawing SVG','output','Drawings & files','Export a selected orthographic or isometric projection.','drawing'],
['#sheet_export','Drawing Sheet','A3 drawing','output','Drawings & files','Generate an A3 reference sheet with four views and overall dimensions.','drawsheet'],
['#export','Export','STEP / STL / DXF','output','Drawings & files','Choose a supported format to share a part or sketch.','export'],
['#undo','Undo','Previous change','view','View & history','Restore the previous successful document state.','undo'],
['#redo','Redo','Restore change','view','View & history','Restore the last undone document state.','redo'],
['#fit','Zoom All','Show entire part','view','View & history','Fit the entire model or current sketch into the viewport.','fit']
];
const icons={dimension:'M4 4v19 M20 4v19 M4 9h16 M7 7 4 9l3 2 M17 7l3 2-3 2 M9 5h6',projectgeometry:'M2 8l12-5 8 5-12 5z M2 18l12-5 8 5-12 5z M6 10v7m5-5v6m7-9v7',movecopy:'M2 3h8v8H2z M14 14h8v8h-8z M12 4l8 8m-4-1 4 1-1-4',rib:'M2 21h20v-4H6V3H2z M6 6l13 11H6z',web:'M3 4h18v16H3z M3 4l18 16M3 20 21 4M12 4v16',emboss:'M2 9l10-6 10 6-10 6z M2 9v7l10 6 10-6V9 M8 9l4-3 4 3-4 3z M8 9V6l4-3 4 3v3',boundaryfill:'M2 5h14v14H2z M8 1h14v14H8z M8 5h8v10H8z M9 6l6 8m0-8-6 8',splitbody:'M2 6l9-4v20l-9-4z M13 2l9 4v12l-9 4z M12 1v22',presspull:'M3 10l9-4 9 4-9 4z M3 10v9l9 4 9-4v-9 M12 14v9 M12 9V1m-3 3 3-3 3 3',offsetface:'M2 10l10-5 10 5-10 5z M2 16l10-5 10 5-10 5z M12 8v-7m-3 3 3-3 3 3',datumpoint:'M12 2v20M2 12h20 M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',datumaxis:'M2 21 22 3 M5 18l3-3M11 12l2-2M16 7l3-3 M3 19v4h4 M17 1h4v4',combinebody:'M2 4h13v13H2z M9 10h13v12H9z M9 10h6v7H9z M15 4v6h7v12H9v-5H2',offsetplane:'M2 8l12-5 8 5-12 5z M2 18l12-5 8 5-12 5z M12 9v9m-2-2 2 2 2-2',inspect:'M3 4h18v6H3z M6 4v3m4-3v4m4-4v3m4-3v4 M3 10v10h4v-7m14-3v10h-4v-7',parameters:'M3 3h18v18H3z M3 8h18M3 14h18M9 8v13 M12 11h6m-5 6h4m-2-2v4',fair:'M4 2h16v20H4z M7 7h7m-7 5h7m-7 5h7 M15 6l2 2 4-4m-6 7 2 2 4-4m-6 7 2 2 4-4',cam:'M10 2h4v7l-2 4-2-4z M3 16h18v6H3z M6 13h12m-3-2 3 2-3 2',fea:'M2 4h20v16H2z M2 4l10 8 10-8M2 20l10-8 10 8M12 4v16M2 12h20',convertmetal:'M3 4v11l7 4h11v-5H11L7 12V4z M3 22h18 M12 2v8m-3-3 3 3 3-3',refold:'M3 17h18v5H3z M3 17V4h5v10l13 3 M12 3a8 8 0 0 1 8 8m-4-2 4 2 1-4',flatpattern:'M2 5h20v14H2z M8 5v3m0 2v3m0 2v4 M16 5v3m0 2v3m0 2v4',flatdxf:'M2 3h20v14H2z M9 3v14m6-14v14 M12 15v8m-4-4 4 4 4-4',loopconstraints:'M4 4h5v5H4z M15 4h5v5h-5z M15 15h5v5h-5z M4 15h5v5H4z M9 6h6m3 3v6m-3 3H9m-3-3V9',constraints:'M2 5h8v6H2z M14 13h8v6h-8z M6 11v6h8 M10 5h10v8',mate:'M2 3h8v18H2z M14 3h8v18h-8z M7 12h10m-3-3 3 3-3 3',constrainedmotion:'M2 9h20v6H2z M9 6h6v12H9z M3 3h18m-3-2 3 2-3 2M6 1 3 3l3 2',hardware:'M8 2h8l3 4-3 4H8L5 6z M10 10h4v12h-4z M10 12l4 2m-4 1 4 2m-4 1 4 2',library:'M2 5h20v16H2z M2 10h20 M5 7h5m4 0h5 M5 13h6v5H5z M14 13h5v5h-5z',placecomponent:'M2 3h9v9H2z M13 12h9v10h-9z M17 3v7m-3-3 3 3 3-3',drivejoint:'M4 17a8 8 0 1 1 16-5m-4-3 4 3 3-4 M12 7v5l4 3 M4 17l1-5 4 2',sequence:'M2 4h20v16H2z M5 8h14M5 12h14M5 16h14 M8 6v4m8 0v4m-5 0v4',autosketch:'M3 3h18v18H3z M6 17l4-8 5 5 3-7 M6 6h4m-2-2v4 M16 17h4m-2-2v4',pdfcad:'M4 2h10l6 6v14H4z M14 2v6h6 M7 18v-7l9 7z M7 8h3',textcad:'M3 3h18v10H3z M6 6h12m-6 0v5 M6 16l6-3 6 3-6 3z M6 16v4l6 3 6-3v-4',human:'M12 2c5 0 7 4 7 9s-3 11-7 11-7-6-7-11 2-9 7-9z M8 10h2m4 0h2 M12 10l-1 5h2 M9 18h6',imagemesh:'M2 3h12v10H2z M4 10l4-4 4 4 M10 16l6-4 6 4-6 7z M10 16h12 M16 12v11',drawsheet:'M2 3h20v18H2z M5 6h6v5H5z M14 6h5v5h-5z M5 14h6v4H5z M13 16h6m-6 2h6',surface_patch:'M3 7Q12 1 21 7L19 19Q12 23 5 19z M4 13Q12 8 20 13M12 3v19',surface_extrude:'M3 5Q10 1 21 5V19Q10 15 3 19z M3 5v14M12 3v14M21 5v14',surface_revolve:'M12 2v20 M4 5Q18 2 20 10T4 19 M4 5v14 M8 8a4 3 0 1 0 8 0',surface_sweep:'M2 18Q2 5 13 5h9v6h-9q-5 0-5 7z M5 18Q5 8 13 8h9',surface_loft:'M3 19Q12 22 21 19 M7 4Q12 1 17 4 M3 19 7 4m14 15-4-15M12 2v19',surface_trim:'M3 3h18v18H3z M3 17 17 3 M9 21 21 9 M4 12l8 8',surface_extend:'M2 6h11v12H2z M13 6h9v12h-9 M16 12h5m-3-3 3 3-3 3',surface_stitch:'M2 4h9v16H2z M13 4h9v16h-9z M9 6l6 3-6 3 6 3-6 3',surface_thicken:'M2 7l10-5 10 5-10 5z M2 7v7l10 5 10-5V7 M12 12v7 M12 21v-4',sketch:'M3 4h13v15H3z M8 15l9-9 3 3-9 9-4 1z',check:'M4 12l5 5L20 6',cross:'M6 6l12 12M18 6L6 18',rect:'M3 5h18v14H3z M1 3h4M3 1v4',centerrect:'M3 5h18v14H3z M9 12h6M12 9v6',circle:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M11 12h2',poly:'M3 18V8l8-5 10 7-4 9H3z M3 6v4M1 8h4',ellipse:'M12 5a10 7 0 1 0 0 14 10 7 0 0 0 0-14z',slot:'M7 6h10a6 6 0 0 1 0 12H7A6 6 0 0 1 7 6z',path:'M3 19C5 3 13 22 21 5M3 17v4M1 19h4',extrude:'M3 8l12-5 6 5-12 5z M3 8v10l6 3 12-5V8 M9 13v8',revolve:'M12 3v18 M12 7c-12 0-12 10 0 10s12-10 0-10 M17 5l3 3-4 1',sweep:'M3 18C3 7 12 5 20 5 M3 18l5 2 2-5-5-2z M17 2l4 3-4 3',loft:'M3 18l5-8 8 0 5 8z M8 10l2-7h4l2 7 M3 18l7-15M21 18L14 3',gear:'M10 2h4l1 3 3 1 3-1 2 4-2 2v2l2 2-2 4-3-1-3 1-1 3h-4l-1-3-3-1-3 1-2-4 2-2v-2L1 9l2-4 3 1 3-1z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',hole:'M3 7l12-4 6 4-12 5z M3 7v11l6 3 12-4V7 M9 12v9 M12 6a3 1.5 0 1 0 0 3 3 1.5 0 0 0 0-3z',fillet:'M3 3h10a8 8 0 0 1 8 8v10H3z M13 3v8h8',chamfer:'M3 3h11l7 7v11H3z M14 3v7h7',shell:'M3 7l9-4 9 4v12l-9 3-9-3z M3 7l9 4 9-4 M7 8l5-2 5 2-5 2z M12 11v11',linear:'M2 7h5v10H2z M10 7h5v10h-5z M18 7h5v10h-5z',radial:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 3v4M21 12h-4M12 21v-4M3 12h4',mirror:'M12 2v20 M3 5l6 7-6 7z M21 5l-6 7 6 7z',bend:'M3 5v12q0 4 4 4h14v-4H8q-1 0-1-1V5z',flat:'M3 5h18v14H3z M12 5v3m0 2v3m0 2v4',assembly:'M2 4h9v9H2z M13 11h9v9h-9z M11 8h6v3',motion:'M5 18l7-6 7-7 M5 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M19 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',mechanism:'M3 19L7 4l12 2 2 13z M7 4h1M19 6h1 M3 19h18',drawing:'M5 2h14v20H5z M8 6h8v6H8z M8 15h8M8 18h8',sheet:'M2 3h20v18H2z M5 6h6v5H5z M13 6h6v5h-6z M5 13h6v5H5z M13 14h6m-6 3h6',export:'M4 13v8h16v-8 M12 3v13 M7 11l5 5 5-5',undo:'M9 4L3 10l6 6 M3 10h10a7 7 0 0 1 7 7v3',redo:'M15 4l6 6-6 6 M21 10H11a7 7 0 0 0-7 7v3',fit:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6 M8 8h8v8H8z',scale:'M3 13h8v8H3z M3 3h18v18 M13 11l6-6 M14 5h5v5'};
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
const original=[...document.querySelectorAll('.ribbon')];const nav=document.createElement('nav');nav.className='cad-nav';nav.setAttribute('aria-label','CAD tool categories');const tabs=[['solid','3D Model'],['sketch','Sketch'],['surface','Surface'],['fabricate','Sheet Metal'],['assembly','Assembly & Motion'],['output','Drawings & Export'],['generation','Model Generation'],['fair','EZ FAIR'],['cam','EZ CAM'],['fea','EZ FEA'],['all','All Tools']];nav.innerHTML=tabs.map(([k,l])=>'<button data-cad-tab="'+k+'" aria-selected="false">'+l+'</button>').join('')+'<input id="cad_search" type="search" placeholder="Search commands" aria-label="Find a CAD tool"><button class="cad-help" id="cad_help">Help</button>';
const ribbon=document.createElement('div');ribbon.className='cad-ribbon';const guide=document.createElement('div');guide.className='cad-guidance';guide.innerHTML='<strong id="cad_step"></strong><span id="cad_tip" role="status"></span><button id="cad_next"></button>';document.querySelector('.main').before(nav,ribbon,guide);const groups={};const commands=[];
for(const spec of specs){const [sel,title,sub,cat,group,description,icon]=spec,b=document.querySelector(sel);if(!b)continue;const g=groups[group]||(()=>{const g=document.createElement('div');g.className='group';const label=document.createElement('small');label.textContent=group;g.append(label);ribbon.append(g);groups[group]=g;return g})();b.innerHTML='<svg viewBox="0 0 40 40" aria-hidden="true">'+(engineeringIcons[icon]||'<g transform="translate(3 3) scale(1.4)"><path d="'+(icons[icon]||icons.sketch)+'"/></g>')+'</svg><span class="cad-title">'+title+'</span>';b.title=title+' · '+description;b.setAttribute('aria-label',title);g.insertBefore(b,g.lastElementChild);commands.push({b,sel,title,sub,cat,description,g});}
// Workflow order is explicit, not inherited from feature registration order.
// Every original command button remains the single source of its behavior.
const familySpecs=[
 ['rectangle','Rectangle',[ '[data-tool="rectangle"]','[data-tool="center_rectangle"]' ]],
 ['circle','Circle',[ '[data-tool="circle"]','[data-tool="ellipse"]' ]],
 ['sketch-insert','Insert',[ '#insert_image','#auto_sketch' ]],
 ['reinforcement','Reinforcement',[ '#native_rib','#native_web','#native_emboss','#gear_generator' ]],
 ['edge-finish','Edge finish',[ '[data-feature="fillet"]','[data-feature="chamfer"]' ]],
 ['body-edit','Body modification',[ '#native_move_copy','#body_boolean_cmd','#split_body_cmd','#native_boundary_fill','#press_pull_cmd','#offset_face_cmd','[data-feature="scale"]' ]],
 ['pattern','Pattern',[ '[data-work="linear_pattern"]','[data-work="circular_pattern"]','[data-work="mirror"]' ]],
 ['work-feature','Work features',[ '#offset_datum','#datum_axis_cmd','#datum_point_cmd' ]],
 ['inspection','Inspect / Parameters',[ '#inspect_native_cmd','#wb_parameters' ]],
 ['surface-create','Surface creation',[ '#surface_extrude_cmd','#surface_revolve_cmd','#surface_sweep_cmd','#surface_loft_cmd','#surface_patch_cmd' ]],
 ['surface-edit','Surface modification',[ '#surface_trim_cmd','#surface_extend_cmd','#surface_stitch_cmd','#surface_thicken_cmd' ]],
 ['sheet-flange','Flange',[ '#sm_flange','[data-work="sheet_metal"]' ]],
 ['sheet-cut','Cut',[ '#sm_cut','#sm_hole','#sm_slot' ]],
 ['sheet-flat','Flat pattern',[ '#sm_flat','#sm_unfold','#sm_refold','#flat_export' ]],
 ['assembly-constraint','Assembly constraint',[ '#assembly_mates','#assembly_constraints','#loop_constraints' ]],
 ['assembly-motion','Assembly motion',[ '#drive_joint','#constrained_motion','#motion_sequence_editor','#mechanism_tools' ]],
 ['assembly-hardware','Hardware',[ '#hardware_place','#component_library' ]],
 ['mesh-edit','Mesh edit',[ '#mesh_base','#mesh_combine' ]],
 ['reconstruction','Reconstruction',[ '#human_reconstruction','#multi_view','#image_to_mesh' ]],
 ['generate','Model generation',[ '#text_to_cad','#pdf_to_cad' ]]
];
const order=[
 ['Sketch Session',['#new_sketch','#finish_sketch','#cancel_sketch']],
 ['Create',['[data-feature="extrude"]','[data-feature="revolve"]','[data-feature="sweep"]','[data-feature="loft"]','[data-work="hole"]','#native_rib','#native_web','#native_emboss','#gear_generator','#surface_extrude_cmd','#surface_revolve_cmd','#surface_sweep_cmd','#surface_loft_cmd','#surface_patch_cmd','#sm_face','#sm_flange','[data-work="sheet_metal"]']],
 ['Draw',['[data-tool="polygon"]','[data-tool="rectangle"]','[data-tool="center_rectangle"]','[data-tool="circle"]','[data-tool="ellipse"]','[data-tool="slot"]','[data-feature="path"]']],
 ['Constrain',['#ribbon_sketch_dimension']],
 ['Reference',['#ribbon_project_geometry']],
 ['Modify',['[data-feature="fillet"]','[data-feature="chamfer"]','[data-feature="shell"]','#native_move_copy','#body_boolean_cmd','#split_body_cmd','#native_boundary_fill','#press_pull_cmd','#offset_face_cmd','[data-feature="scale"]','#sm_tab','#sm_cut','#sm_hole','#sm_slot','#surface_trim_cmd','#surface_extend_cmd','#surface_stitch_cmd','#surface_thicken_cmd']],
 ['Pattern',['[data-work="linear_pattern"]','[data-work="circular_pattern"]','[data-work="mirror"]']],
 ['Construct',['#offset_datum','#datum_axis_cmd','#datum_point_cmd']],
 ['Inspect',['#inspect_native_cmd','#wb_parameters']],
 ['Assemble',['#add_component','#assembly_mates','#assembly_constraints','#loop_constraints','#hardware_place','#component_library','#drive_joint','#constrained_motion','#motion_sequence_editor','#mechanism_tools']],
 ['Flat Pattern',['#sm_flat','#sm_unfold','#sm_refold','#flat_export']],
 ['Insert',['#insert_image','#auto_sketch']],
 ['View & history',['#undo','#redo','#fit']]
];
function ensureGroup(name){if(groups[name])return groups[name];const g=document.createElement('div');g.className='group';const small=document.createElement('small');small.textContent=name;g.append(small);groups[name]=g;ribbon.append(g);return g}
const bySel=new Map(commands.map(c=>[c.sel,c]));
for(const [name,selectors] of order){const g=ensureGroup(name);for(const sel of selectors){const c=bySel.get(sel);if(c){c.g=g;g.insertBefore(c.b,g.lastElementChild)}}ribbon.append(g)}
// Creation precedes modification in 3D Model; the sketch session always leads.
const groupOrder=['Sketch Session','Create','Draw','Constrain','Reference','Modify','Pattern','Construct','Inspect','Convert','Assemble','Flat Pattern','Insert','Mesh','Generation','Drawings & files','Inspection','Machining','Analysis','View & history'];
for(const name of groupOrder)if(groups[name])ribbon.append(groups[name]);
const families=[],menu=document.createElement('div');menu.id='ez_ribbon_choices';menu.className='cad-split-menu';menu.setAttribute('role','menu');menu.hidden=true;document.body.append(menu);
let openFamily=null;
function closeMenu(restore=false){if(!openFamily)return;const old=openFamily;openFamily=null;menu.hidden=true;menu.replaceChildren();old.toggle.setAttribute('aria-expanded','false');if(restore)old.toggle.focus()}
function positionMenu(){if(!openFamily)return;const r=openFamily.toggle.getBoundingClientRect(),w=menu.offsetWidth,h=menu.offsetHeight;menu.style.left=Math.max(4,Math.min(r.left,window.innerWidth-w-4))+'px';menu.style.top=Math.max(4,Math.min(r.bottom+3,window.innerHeight-h-4))+'px'}
function selectFamily(f,c){f.selected=c;closeMenu();refresh()}
window.ezcadSelectRectangleRibbon=kind=>{const f=families.find(f=>f.key==='rectangle'),cmd=f?.members.find(x=>x.b.dataset.tool===kind);if(cmd){f.selected=cmd;refresh()}};
function showMenu(f){if(openFamily===f){closeMenu(true);return}closeMenu();openFamily=f;menu.replaceChildren();
 for(const c of f.members){if(!allowedCommand(c))continue;const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitemradio');b.setAttribute('aria-checked',String(c===f.selected));b.dataset.ribbonOption=c.sel;b.innerHTML=c.b.querySelector('svg').outerHTML+'<span></span>';b.lastElementChild.textContent=c.title;b.title=c.b.title;b.disabled=c.b.disabled||!!prerequisite(c,getState());b.onclick=()=>{selectFamily(f,c);c.b.click();refresh();if(c.cat==='sketch')document.getElementById('canvas').focus({preventScroll:true});else if(!c.b.hidden)c.b.focus({preventScroll:true})};menu.append(b)}
 f.toggle.setAttribute('aria-expanded','true');menu.hidden=false;positionMenu();(menu.querySelector('button:not(:disabled)')||f.toggle).focus({preventScroll:true})}
for(const [key,label,selectors] of familySpecs){const members=selectors.map(sel=>bySel.get(sel)).filter(Boolean);if(members.length<2)continue;
 const root=members[0].g,wrap=document.createElement('div');wrap.className='cad-split';wrap.dataset.ribbonFamily=key;root.insertBefore(wrap,members[0].b);
 const toggle=document.createElement('button');toggle.type='button';toggle.className='cad-split-toggle';toggle.setAttribute('aria-label',label+' alternatives');toggle.setAttribute('aria-haspopup','menu');toggle.setAttribute('aria-expanded','false');toggle.title=label+' alternatives';toggle.textContent='▾';toggle.setAttribute('aria-controls','ez_ribbon_choices');
 const f={key,label,members,selected:members[0],wrap,toggle,g:root};families.push(f);for(const c of members){c.family=f;c.g=root;wrap.append(c.b)}wrap.append(toggle);toggle.onclick=()=>showMenu(f);
}
const splitCSS=document.createElement('style');splitCSS.textContent=`
.cad-ribbon .cad-split{display:flex;flex:none;align-items:stretch;gap:0;height:43px;border:1px solid transparent;border-radius:5px}
.cad-ribbon .cad-split:hover,.cad-ribbon .cad-split:focus-within{border-color:#485b57;background:#23312b}
.cad-ribbon .cad-split .tool{height:41px;min-width:50px;padding:2px 4px}
.cad-ribbon .cad-split-toggle{flex:none;width:17px;align-self:stretch;padding:0;border:0;border-left:1px solid #35434b;border-radius:0 4px 4px 0;background:transparent;color:#b6c6cc;font-size:12px}
.cad-ribbon .cad-split-toggle:hover,.cad-ribbon .cad-split-toggle[aria-expanded=true]{color:var(--accent);background:#304039}
.cad-ribbon .cad-split[hidden],.cad-split-menu[hidden],.cad-ribbon .cad-split-toggle[hidden]{display:none!important}
.cad-ribbon .cad-split.expanded{height:auto;border:0;background:transparent;gap:2px}
.cad-ribbon .cad-split.expanded .tool{height:43px}
.cad-split-menu{position:fixed;z-index:20000;min-width:190px;max-width:320px;max-height:min(65vh,420px);overflow:auto;padding:4px;background:#20292e;border:1px solid #43534d;border-radius:5px;box-shadow:0 8px 24px #0008}
.cad-split-menu button{width:100%;display:flex;align-items:center;text-align:left;gap:8px;padding:5px 8px;border:1px solid transparent;background:transparent;font-size:12px}
.cad-split-menu button svg{width:24px;height:24px;flex:none;stroke:#a6bac4;fill:none;stroke-width:1.3;stroke-linejoin:round;stroke-linecap:round}
.cad-split-menu button[aria-checked=true]{background:#293729;color:var(--accent)}
.cad-split-menu button:not(:disabled):hover,.cad-split-menu button:focus-visible{background:#304039;border-color:#567449;outline:0;color:var(--accent)}
`;document.head.append(splitCSS);
document.addEventListener('pointerdown',e=>{if(openFamily&&!menu.contains(e.target)&&!openFamily.wrap.contains(e.target))closeMenu()},true);
window.addEventListener('resize',()=>closeMenu());ribbon.addEventListener('scroll',()=>{if(openFamily)positionMenu()});
window.addEventListener('keydown',e=>{if(!openFamily)return;if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();closeMenu(true);return}
 if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();const opts=[...menu.querySelectorAll('button:not(:disabled)')];if(!opts.length)return;let i=opts.indexOf(document.activeElement);i=e.key==='Home'?0:e.key==='End'?opts.length-1:(i+(e.key==='ArrowDown'?1:-1)+opts.length)%opts.length;opts[i].focus()}
 else if(e.key==='Tab')closeMenu();
},true);
for(const el of original){for(const file of el.querySelectorAll('input[type=file]'))document.body.append(file);el.remove()}
const no=document.createElement('div');no.className='cad-noresults';no.textContent='No matching tools. Try a term such as hole, bevel, extrude, or gear.';ribbon.append(no);
let category='solid', lastMode='', focusCommand=null;const search=$('cad_search');
function choose(cat){closeMenu();category=cat;search.value='';refresh()}
function getState(){const fs=model.features.filter(f=>!f.suppressed);return {fs,solid:!!mesh?.properties,sketches:fs.filter(f=>f.type==='sketch'),assembly:fs.some(f=>f.type==='component'),moving:fs.some(f=>f.type==='component'&&['revolute','slider'].includes(f.joint?.kind)&&!f.joint?.coupling)}}
function prerequisite(c,s){if(c.sel==='#ribbon_sketch_dimension')return draft?.type==='sketch'&&draft.kind?'':'Start a sketch and draw geometry first.';if(c.sel==='#native_move_copy')return s.solid&&!s.assembly?'':'Create a native part solid first.';if(c.sel==='#ribbon_project_geometry')return draft?.type==='sketch'&&s.solid?'':'Start a sketch on a plane with an existing solid.';if(c.sel==='#finish_sketch')return draft?.type==='sketch'&&draft.kind?'':'Start a sketch and draw a profile first.';if(c.sel==='#cancel_sketch')return ['sketch','sketch_setup'].includes(draft?.type)?'':'No sketch is being edited.';if(c.sel==='#new_sketch'&&draft)return 'Finish or cancel the current command first.';if(c.sel==='[data-feature="loft"]'&&(s.sketches.length===0||(s.sketches.length<2&&!s.fs.some(f=>f.type==='datum_point'&&!f.suppressed))))return 'Create two closed sketches, or a closed sketch and a construction point.';if(['[data-feature="extrude"]','[data-feature="revolve"]','[data-feature="sweep"]'].includes(c.sel)&&!s.sketches.length)return 'Create and finish a closed sketch first.';if(['[data-work="hole"]','[data-feature="fillet"]','[data-feature="chamfer"]','[data-feature="shell"]','[data-feature="scale"]','#sheet_export'].includes(c.sel)&&!s.solid)return 'Create a solid part first.';if(c.sel==='#drive_joint'&&!s.moving)return 'Insert parts and define an independent moving joint first.';if(c.sel==='#add_component'&&s.fs.length&&!s.assembly)return 'Start a new empty assembly document first.';if(c.sel==='#flat_export'&&!s.fs.some(f=>['sheet_face','sheet_metal'].includes(f.type)))return 'Create a sheet metal part first.';if(c.sel==='#sm_face'&&s.fs.length)return 'Start an empty document for a sheet metal Face.';if(['#sm_flange','#sm_tab','#sm_slot','#sm_hole','#sm_cut'].includes(c.sel)&&!s.fs.some(f=>f.type==='sheet_face'))return 'Create a native sheet metal Face first.';if(['#sm_unfold','#sm_refold','#sm_flat'].includes(c.sel)&&!s.fs.some(f=>['sheet_face','sheet_metal'].includes(f.type)))return 'Create a sheet metal part first.';if(['[data-work="linear_pattern"]','[data-work="circular_pattern"]','[data-work="mirror"]'].includes(c.sel)&&!s.fs.some(f=>['extrude','revolve','sweep','loft','hole','sheet_metal'].includes(f.type)))return 'Create a repeatable solid or cut feature first.';return ''}
function context(s){if(draft?.type==='sketch_setup')return ['1 · Choose a plane','Click a highlighted Top, Front, Right, construction plane or planar face in the viewport.','Focus viewport',()=>c.focus()];if(draft?.type==='sketch'&&!draft.kind)return ['2 · Draw a shape','Choose a sketch tool, Insert Image, or Auto Sketch.','Show sketch tools',()=>choose('sketch')];if(draft?.type==='sketch')return ['3 · Finish your sketch','Press D or use Dimension; double-click displayed dimensions to edit. A closed sketch need not be fully constrained.','Finish Sketch',()=>$('finish_sketch').click()];if(draft)return ['Editing a feature','Set the dimensions in Properties, then apply or cancel the command.','Show properties',()=>$('form').scrollIntoView({block:'nearest'})];if(s.assembly)return ['Assembly','Insert another part, edit a component to add a joint, or drive an existing joint.','Assembly tools',()=>choose('assembly')];if(s.sketches.length&&!s.solid)return ['4 · Make it 3D','Choose Extrude, Revolve, Sweep or Loft.','Extrude',()=>{choose('solid');document.querySelector('[data-feature="extrude"]').click()}];if(s.solid)return ['Refine your part','Add holes, round or bevel edges, repeat features, or export your design.','Modify tools',()=>choose('solid')];return ['1 · Start your first part','Create a 2D sketch, draw a closed profile, then use Extrude.','Start 2D Sketch',()=>{choose('sketch');$('new_sketch').click()}]}
function allowedCommand(c){return category==='all'||category===c.cat||c.cat==='view'||(category==='solid'&&c.sel==='#new_sketch')||(category==='sketch'&&c.sel==='#auto_sketch')||(category==='generation'&&c.sel==='#insert_image')}
function refresh(){const state=getState();const q=search.value.trim().toLowerCase().split(/\s+/).filter(Boolean),expanded=category==='all'||!!q.length;let count=0;
if(openFamily&&expanded)closeMenu();
for(const f of families){const allowed=f.members.filter(allowedCommand);if(!expanded&&!allowed.includes(f.selected)&&allowed.length)f.selected=allowed[0];f.wrap.classList.toggle('expanded',expanded);f.toggle.hidden=expanded||allowed.length<2;}
for(const c of commands){const allowed=allowedCommand(c);const hay=[c.title,c.sub,c.description,c.cat].join(' ').toLowerCase();const visible=q.length?q.every(v=>hay.includes(v)):allowed&&(expanded||!c.family||c.family.selected===c);c.b.hidden=!visible;if(visible)count++;const reason=prerequisite(c,state);if(reason)c.b.setAttribute('aria-disabled','true');else c.b.removeAttribute('aria-disabled');c.b.title=c.title+' · '+c.description+(reason?' '+reason:'')}
for(const f of families)f.wrap.hidden=!f.members.some(c=>!c.b.hidden);for(const g of Object.values(groups))g.hidden=!commands.some(c=>c.g===g&&!c.b.hidden);no.hidden=count!==0;nav.querySelectorAll('[data-cad-tab]').forEach(b=>b.setAttribute('aria-selected',String(!q.length&&b.dataset.cadTab===category)));const [step,tip,label,action]=context(state);$('cad_step').textContent=focusCommand?focusCommand.title:step;$('cad_tip').textContent=focusCommand?(prerequisite(focusCommand,state)||focusCommand.description):tip;$('cad_next').textContent=label;$('cad_next').onclick=action;}
for(const c of commands){c.b.addEventListener('mouseenter',()=>{focusCommand=c;refresh()});c.b.addEventListener('mouseleave',()=>{focusCommand=null;refresh()});c.b.addEventListener('focus',()=>{focusCommand=c;refresh()});c.b.addEventListener('blur',()=>{focusCommand=null;refresh()});c.b.addEventListener('click',e=>{const reason=prerequisite(c,getState());if(reason&&!c.b.disabled){e.stopImmediatePropagation();status(reason,true);$('cad_tip').textContent=reason;return}if(c.family&&!c.b.disabled&&!reason){c.family.selected=c;closeMenu()}},true)}
nav.querySelectorAll('[data-cad-tab]').forEach(b=>b.onclick=()=>choose(b.dataset.cadTab));search.oninput=refresh;$('cad_help').onclick=()=>{focusCommand=null;refresh();$('cad_tip').textContent='Scroll to zoom. Middle mouse pans. Shift + middle mouse orbits. Double-click a feature in the left browser to edit it. Search finds tools by everyday words or CAD names.'};
const observer=new MutationObserver(()=>{const current=draft?.type==='sketch'||draft?.type==='sketch_setup'?'sketch':'model';if(category!=='all'&&!search.value&&current!==lastMode){if(current==='sketch')category='sketch';else if(lastMode==='sketch')category='solid'}if(current!==lastMode)closeMenu();lastMode=current;focusCommand=null;refresh()});observer.observe($('form'),{childList:true});observer.observe($('tree'),{childList:true});lastMode='model';refresh();
})();

// Local model generation and Auto Sketch.

/* Text plan review is session-only; never replace an occupied document implicitly. */
function textGenerationPanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,p=$('form'),editing=base.features.length>0;
    const targets=base.features.filter(f=>!f.suppressed&&(['extrude','hole','fillet','chamfer'].includes(f.type)||(f.type==='sketch'&&['rectangle','circle'].includes(f.kind))));
    if(editing&&!targets.length){status('No supported native dimension target in this document',true);return}
    p.innerHTML='<h3>Text to CAD</h3><p>'+(editing?'Choose a feature to change dimensions, or use Add a 3/8 in through-hole at center; Add a boss 1 x 0.5 in at center; Add a rectangular cutout 1 x 0.5 in at 1, 0 in.':'Create a plate 6 x 4 x 0.25 in, cylinder 30 x 50 mm, or flange 80 x 50 x 24 x 8 x 30 mm (flange OD, neck OD, bore ID, flange thickness, overall height). Optional: with 6 holes diameter 6 mm on 65 mm bolt circle.')+' Inches are the default. No prompt history is saved.</p>'+
        (editing?'<label for="text_gen_target">Native feature to edit</label><select id="text_gen_target"></select>':'')+
        '<label for="text_gen_prompt">Modeling request</label><textarea id="text_gen_prompt" rows="3" maxlength="512" autocomplete="off" style="width:100%;background:#101719;color:inherit;border:1px solid var(--border)"></textarea>'+
        '<div class="actions"><button class="primary" id="text_gen_review">Review Model</button><button id="text_gen_apply" disabled>Apply to Document</button><button id="text_gen_close">Cancel</button></div>'+
        '<div id="text_gen_preview"></div><p id="text_gen_status" role="status"></p>';
    const input=$('text_gen_prompt'), marker=$('text_gen_status'), preview=$('text_gen_preview'), review=$('text_gen_review'), applyButton=$('text_gen_apply'), close=$('text_gen_close');
    const target=$('text_gen_target');
    if(target){for(const f of targets){const opt=document.createElement('option');opt.value=f.id;opt.textContent=f.name||f.type;target.append(opt)}if(targets.some(f=>f.id===selected))target.value=selected}
    let serial=0, candidate=null, candidateId=null, applying=false;
    const active=()=>model===base&&!draft&&$('text_gen_status')===marker;
    function clear(){serial++;candidate=null;candidateId=null;preview.replaceChildren();applyButton.disabled=true;review.disabled=false;marker.textContent=''}
    input.oninput=clear;if(target)target.onchange=clear;
    close.onclick=()=>{if(applying)return;clear();input.value='';renderForm();draw()};
    review.onclick=async()=>{
        if(!active()||applying)return;
        clear();const token=serial;review.disabled=true;marker.textContent='Validating native geometry locally…';
        try{
            const result=await generationCall(editing?{operation:'text_edit_plan',prompt:input.value,model:copy(base),feature_id:target.value}:{operation:'text_plan',prompt:input.value});
            if(!active()||token!==serial)return;
            const next=editing?copy(result.model):{...copy(base),features:copy(result.model.features)};
            const data=await build(next);
            if(!active()||token!==serial)return;
            const paths=(data.edges||[]).filter(e=>Array.isArray(e)&&e.length>1).map(e=>e.map(v=>[(v[0]-v[1])*.866,(v[0]+v[1])*.5-v[2]]));
            if(!paths.length||paths.some(e=>e.some(v=>!v.every(Number.isFinite))))throw Error('Native preview returned no valid edges');
            const pts=paths.flat(),xs=pts.map(v=>v[0]),ys=pts.map(v=>v[1]);
            const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
            const pad=Math.max(maxX-minX,maxY-minY)*.08||1;
            const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
            svg.setAttribute('viewBox',[minX-pad,minY-pad,maxX-minX+2*pad,maxY-minY+2*pad].join(' '));
            svg.setAttribute('width','100%');svg.setAttribute('height','180');svg.setAttribute('role','img');svg.setAttribute('aria-label','Native CAD isometric wireframe preview');
            for(const path of paths){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',path.map(v=>v.join(',')).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','#bcf36b');line.setAttribute('vector-effect','non-scaling-stroke');line.setAttribute('stroke-width','1.5');svg.append(line)}
            const info=document.createElement('p');
            info.textContent='Dimensions: '+result.dimensions_mm.map(v=>Number((v/25.4).toFixed(6))).join(' × ')+' in ('+result.dimensions_mm.map(v=>Number(v.toFixed(6))).join(' × ')+' mm). Volume: '+Number(result.volume_mm3.toFixed(3))+' mm³. '+result.assumptions.join('. ')+'.';
            if(result.change)info.textContent='Selected '+result.change.dimension+': '+Number((result.change.before_mm/25.4).toFixed(6))+' to '+Number((result.change.after_mm/25.4).toFixed(6))+' in. Volume: '+Number(result.previous_volume_mm3.toFixed(3))+' to '+Number(result.volume_mm3.toFixed(3))+' mm³. '+result.assumptions.join('. ')+'.';
            if(result.method==='deterministic_text_hole') {const hole=next.features.find(f=>f.id===result.feature_id);if(!hole)throw Error('Missing native hole feature');info.textContent+=' Center X/Y: '+[hole.x,hole.y].map(v=>Number((v/25.4).toFixed(6))).join(', ')+' in. Removed volume: '+Number((result.previous_volume_mm3-result.volume_mm3).toFixed(3))+' mm³.';}
            if(result.placement_mm)info.textContent+=' Placement X/Y/Z: '+result.placement_mm.map(v=>Number((v/25.4).toFixed(6))).join(', ')+' in. Volume change: '+Number((result.volume_mm3-result.previous_volume_mm3).toFixed(3))+' mm³.';
            preview.replaceChildren(svg,info);
            candidate=next;candidateId=result.feature_id||result.change?.feature_id||next.features.at(-1).id;applyButton.disabled=false;marker.textContent='Native solid validated. Review dimensions and apply, or cancel.';
        }catch(e){if(active()&&token===serial)marker.textContent=e.message}
        finally{if(active()&&token===serial)review.disabled=false}
    };
    applyButton.onclick=async()=>{
        if(!active()||!candidate||applying)return;
        applying=true;applyButton.disabled=true;review.disabled=true;input.disabled=true;close.disabled=true;if(target)target.disabled=true;
        const next=candidate;candidate=null;
        try{
            const ok=await commit(next,candidateId);
            if(ok){input.value='';status((editing?'Native model modification applied.':'Text-generated native sketch and extrusion applied.')+' Save explicitly to retain the document.')}
            else if(active())marker.textContent='Model was not applied; review again.';
        }catch(e){if(active())marker.textContent=e.message}
        finally{applying=false;if(active()){review.disabled=false;input.disabled=false;close.disabled=false;if(target)target.disabled=false}}
    };
}

const generationRefs=new Map(),generationImages=new Map();
async function generationCall(body){const r=await fetch('/api/generation',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||'Generation failed');return d}
function sourceBase64(file){return new Promise((resolve,reject)=>{if(!file||file.size>10000000){reject(Error('Choose a source file under 10 MB'));return}const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('Cannot read source'));r.readAsDataURL(file)})}
function downloadGLB(d){const a=document.createElement('a'),url=URL.createObjectURL(new Blob([Uint8Array.from(atob(d.glb),x=>x.charCodeAt(0))],{type:'model/gltf-binary'}));a.href=url;a.download=d.estimated?'estimated-mesh.glb':'photo-reference.glb';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
// Isolated, bounded review renderer: no changes to the active model or main viewport.
function drawGenerationPreview(canvas,data,yawDegrees=35,pitchDegrees=25){
    const w=canvas.width,h=canvas.height,ctx=canvas.getContext('2d'),vs=data.vertices,faces=data.triangles;
    if(!Array.isArray(vs)||!Array.isArray(faces)||!vs.length||!faces.length||faces.length>250000)throw Error('Invalid reconstruction preview geometry');
    const yaw=yawDegrees*Math.PI/180,pitch=pitchDegrees*Math.PI/180,cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
    let loX=Infinity,hiX=-Infinity,loY=Infinity,hiY=-Infinity;
    const projected=vs.map(v=>{
        if(!Array.isArray(v)||v.length!==3||!v.every(Number.isFinite))throw Error('Invalid reconstruction preview vertex');
        const x=cy*v[0]-sy*v[1],depth=sy*v[0]+cy*v[1],y=cp*v[2]-sp*depth,z=sp*v[2]+cp*depth;
        loX=Math.min(loX,x);hiX=Math.max(hiX,x);loY=Math.min(loY,y);hiY=Math.max(hiY,y);return [x,y,z];
    });
    const scale=.88*Math.min(w/Math.max(hiX-loX,1e-9),h/Math.max(hiY-loY,1e-9));
    const points=projected.map(([x,y,z])=>[w/2+(x-(loX+hiX)/2)*scale,h/2-(y-(loY+hiY)/2)*scale,z]);
    const image=ctx.createImageData(w,h),pix=image.data,depths=new Float32Array(w*h);depths.fill(-Infinity);
    for(let ti=0;ti<faces.length;ti++){
        const t=faces[ti];if(!Array.isArray(t)||t.length!==3||t.some(i=>!Number.isInteger(i)||i<0||i>=vs.length))throw Error('Invalid reconstruction preview face');
        const [a,b,c]=t.map(i=>points[i]),[p,q,r]=t.map(i=>projected[i]),u=q.map((v,i)=>v-p[i]),v=r.map((v,i)=>v-p[i]);
        const n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],tone=.5+.5*Math.abs((n[0]*.25+n[1]*.35+n[2]*.9)/(Math.hypot(...n)||1));
        const rgb=data.face_colors?.[ti]||[154,179,188];
        const den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(den)<1e-10)continue;
        const x0=Math.max(0,Math.floor(Math.min(a[0],b[0],c[0]))),x1=Math.min(w-1,Math.ceil(Math.max(a[0],b[0],c[0]))),y0=Math.max(0,Math.floor(Math.min(a[1],b[1],c[1]))),y1=Math.min(h-1,Math.ceil(Math.max(a[1],b[1],c[1])));
        for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){
            const i=y*w+x,l=((b[1]-c[1])*(x+.5-c[0])+(c[0]-b[0])*(y+.5-c[1]))/den,m=((c[1]-a[1])*(x+.5-c[0])+(a[0]-c[0])*(y+.5-c[1]))/den,k=1-l-m;
            if(l<0||m<0||k<0)continue;const z=l*a[2]+m*b[2]+k*c[2];
            if(z>depths[i]){depths[i]=z;pix[4*i]=rgb[0]*tone;pix[4*i+1]=rgb[1]*tone;pix[4*i+2]=rgb[2]*tone;pix[4*i+3]=255}
        }
    }
    ctx.putImageData(image,0,0);
}
function generationPanel(kind){if(draft&&!(kind==='trace'&&draft.type==='sketch'&&!draft.kind)){status('Finish or cancel the active command first',true);return}const baseModel=model,setup=draft?.type==='sketch'?copy(draft):null;const panel=$('form');const title={trace:'Auto Sketch',pdf:'PDF to CAD',photo:'Image to Mesh'}[kind];const common='<h3>'+title+'</h3><p>Source files are processed locally.</p><div class="field"><label for="gen_file">'+(kind==='pdf'?'PDF drawing':'PNG / JPEG image')+'</label><input type="file" id="gen_file" accept="'+(kind==='pdf'?'.pdf':'image/png,image/jpeg')+'"></div>';
panel.innerHTML=common+(kind==='trace'?select('Sketch plane','gen_plane',[['XY','XY · Top'],['XZ','XZ · Front'],['YZ','YZ · Right']],setup?.plane||'XY')+field('Plane offset (mm)','gen_offset',setup?.offset||0)+field('Full image width (mm)','gen_width',setup?.reference?.width_mm||100)+select('Foreground','gen_foreground',[['dark','Dark on light'],['light','Light on dark'],['alpha','Opaque on transparent']],'dark')+field('Threshold (0–255)','gen_threshold',128)+field('Fit tolerance (pixels)','gen_simplify',1)+'<label><input type="checkbox" id="gen_smooth" checked> Fit native curves automatically</label>'+field('Minimum area (pixels²)','gen_area',16):kind==='pdf'?field('PDF page (1-based)','gen_page',1)+field('Outer profile width (mm)','gen_width',100)+field('Extrusion thickness (mm)','gen_depth',5):field('Reference width (mm)','gen_width',100)+select('Mesh resolution','gen_resolution',[['128','128 · CAD editing'],['192','192 · Detail'],['256','256 · High detail'],['384','384 · Maximum geometry detail (slower)']],'256')+select('Compute device','gen_device',[['auto','Automatic'],['cpu','CPU'],['cuda:0','CUDA GPU']],'auto')+select('Foreground framing','gen_framing',[['0.85','85% · Standard'],['0.70','70% · Extra clearance'],['0.60','60% · Maximum clearance']],'0.85')+'<p>Exact reference: original image on a textured plane. 3D reconstruction estimates unseen geometry and may differ from the source. No exact likeness guarantee.</p>')+'<div class="actions"><button class="primary" id="gen_scan">'+(kind==='photo'?'Export Photo Reference':'Detect Profiles')+'</button><button id="gen_close">Close</button></div>'+(kind==='photo'?'<label><input type="checkbox" id="gen_geometry_only" checked> Geometry only (skip neural color sampling)</label><label><input type="checkbox" id="gen_remove_bg" checked> Remove background locally (original unchanged)</label><label><input type="checkbox" id="gen_estimate"> Allow estimated 3D geometry (not exact likeness)</label><button id="gen_mesh" style="margin-top:10px">Reconstruct 3D Mesh</button><div id="gen_mesh_actions" hidden class="actions"><button id="gen_mesh_insert">Insert Mesh Body</button><button id="gen_mesh_save">Export GLB</button></div><p id="gen_engine"></p><div id="gen_quality" hidden></div>':'<div id="gen_choices"></div>')+'<p id="gen_result" role="status"></p>';
const generationMarker=$('gen_result');const active=()=>model===baseModel&&$('gen_result')===generationMarker;let source=kind==='trace'?(setup?.reference?.source||generationRefs.get(setup?.reference?.source_sha256)||null):null,serial=0;const report=m=>{if(active())$('gen_result').textContent=m};$('gen_close').onclick=()=>{serial++;renderForm();draw()};$('gen_file').onchange=()=>{serial++;source=null;if($('gen_mesh_actions'))$('gen_mesh_actions').hidden=true;if($('gen_quality')){$('gen_quality').hidden=true;$('gen_quality').replaceChildren()}if($('gen_choices'))$('gen_choices').replaceChildren();report('')};async function read(){return source||(source=await sourceBase64($('gen_file').files[0]))}if(source)report('Using the image already inserted on the sketch plane. Choose another file to replace it.');
if(kind==='photo'){
    let configured=false, busy=false, reviewed=null;
    const run=$('gen_mesh'),quality=$('gen_quality'),actions=$('gen_mesh_actions');
    function invalidate(){serial++;reviewed=null;actions.hidden=true;quality.hidden=true;quality.replaceChildren();report('')}
    function buttons(){if(active())run.disabled=busy||!configured}
    const oldChange=$('gen_file').onchange;
    $('gen_file').onchange=()=>{oldChange();invalidate()};
    for(const id of ['gen_resolution','gen_device','gen_estimate','gen_remove_bg','gen_framing','gen_geometry_only'])$(id).onchange=invalidate;
    run.disabled=true;
    generationCall({operation:'status'}).then(d=>{if(active()){configured=d.photo_engine_configured;$('gen_engine').textContent=configured?'Local runtime and weight files detected; inference is verified only after a successful reconstruction.':'Optional local TripoSR runtime is not configured.';buttons()}}).catch(e=>{if(active())report(e.message)});
    run.onclick=async()=>{
        if(busy||!configured||!active())return;
        invalidate();const request=serial;
        try{
            if(!$('gen_estimate').checked)throw Error('Enable estimated geometry first');
            busy=true;buttons();
            const file=$('gen_file').files[0],resolution=Number($('gen_resolution').value),device=$('gen_device').value,remove_background=$('gen_remove_bg').checked,foreground_ratio=Number($('gen_framing').value),geometry_only=$('gen_geometry_only').checked;
            report('Reconstructing locally…');
            const raw=await sourceBase64(file);
            if(!active()||request!==serial)return;
            const d=await generationCall({operation:'photo_mesh',source:raw,allow_estimate:true,resolution,device,remove_background,foreground_ratio,geometry_only});
            if(!active()||request!==serial)return;
            const q=d.quality;
            if(!q||!Array.isArray(q.normalized_bounds_mm)||q.normalized_bounds_mm.length!==3||!q.normalized_bounds_mm.every(v=>Number.isFinite(v)&&v>0)||q.source_sha256!==d.artifact_sha256||!Number.isFinite(q.normalization_mm)||q.normalization_mm<=0)throw Error('Missing or invalid reconstruction quality receipt');
            report('Preparing shaded geometry preview…');
            const geometry=await build({version:1,units:'in',features:[{id:'generation-preview',type:'mesh_body',name:'Transient reconstruction preview',source:d.glb,format:'glb',source_sha256:d.artifact_sha256,size_mm:100,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0,mesh_operation:'separate'}]});
            if(!active()||serial!==request)return;
            if(geometry.hybrid?.source_sha256!==d.artifact_sha256)throw Error('Preview geometry does not match generated artifact');
            const preview=document.createElement('canvas');preview.width=320;preview.height=240;preview.style.cssText='display:block;width:100%;max-width:320px;background:#101719;border:1px solid var(--border)';preview.setAttribute('role','img');preview.setAttribute('aria-label','Shaded preview of actual reconstructed geometry');
            drawGenerationPreview(preview,geometry);
            const viewLabel=document.createElement('label');viewLabel.textContent='Preview rotation';
            const rotate=document.createElement('input');rotate.type='range';rotate.min='0';rotate.max='360';rotate.step='5';rotate.value='35';rotate.setAttribute('aria-label','Preview rotation in degrees');
            rotate.oninput=()=>{if(active()&&serial===request)drawGenerationPreview(preview,geometry,Number(rotate.value))};
            const original=document.createElement('img');original.src='data:'+(file.type==='image/jpeg'?'image/jpeg':'image/png')+';base64,'+raw;original.alt='Unmodified source image';original.style.cssText='display:block;width:100%;max-height:180px;object-fit:contain';
            reviewed=d;
            const heading=document.createElement('h3');heading.textContent='Reconstruction review';
            const details=document.createElement('p');
            details.textContent=q.triangles.toLocaleString()+' triangles · '+q.vertices.toLocaleString()+' vertices · '+q.components+' connected component(s) · '+(q.watertight?'closed surface':'open surface')+' · '+(q.winding_consistent?'consistent winding':'inconsistent winding')+' · '+q.degenerate_faces+' degenerate faces. '+(d.input_preparation?.extraction?.grid_resolution||resolution)+'³ density grid.';
            const warnings=document.createElement('p');warnings.textContent='Estimated geometry. Physical dimensions and unseen surfaces are not independently verified.'+(q.watertight&&q.winding_consistent&&q.degenerate_faces===0?'':' Repair may be required before solid operations.');
            const prep=document.createElement('p');prep.textContent=({automatic_local_background_removal:'Background removed locally.',supplied_alpha_on_gray:'Original transparency used as foreground mask.',original_rgb:'Original image used without background removal.',aspect_preserved_rgb:'Image padded without stretching; no background removal.',exif_oriented_rgb:'Camera orientation applied to temporary inference copy.'})[d.input_preparation?.method]||'Input preparation not reported.';
            quality.replaceChildren(heading,original,preview,viewLabel,rotate,details,warnings,prep);
            const label=document.createElement('label');label.htmlFor='gen_calibration';label.textContent='Measured longest dimension (inches)';
            const size=document.createElement('input');size.id='gen_calibration';size.type='number';size.min='0.0001';size.step='any';size.value=String(Number((q.normalization_mm/25.4).toFixed(6)));
            const dims=document.createElement('p');
            const insert=$('gen_mesh_insert');
            function calibrated(){const mm=Number(size.value)*25.4;return Number.isFinite(mm)&&mm>0&&mm<=1e6?mm:null}
            function update(){const mm=calibrated();insert.disabled=mm===null;dims.textContent=mm===null?'Enter a positive physical dimension.':'Scaled XYZ extents: '+q.normalized_bounds_mm.map(v=>Number((v*mm/q.normalization_mm/25.4).toFixed(6))).join(' × ')+' in'+(Number.isFinite(q.volume_mm3)?' · enclosed volume '+Number((q.volume_mm3*(mm/q.normalization_mm)**3/25.4**3).toFixed(6))+' in³':' · enclosed volume unavailable')+'. GLB export retains original reconstruction scale.'}
            quality.append(label,size,dims);size.oninput=update;update();
            quality.hidden=false;actions.hidden=false;
            insert.onclick=async()=>{if(!active()||serial!==request||reviewed!==d)return;const mm=calibrated();if(mm===null)return;await insertMeshData(d.glb,'glb','Generated Mesh',d.artifact_sha256,d.source_sha256);if(model===baseModel&&draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){draft.size_mm=mm;renderForm();draw();status('Review calibrated size and orientation, then Apply')}};
            $('gen_mesh_save').onclick=()=>{if(active()&&request===serial&&reviewed===d)downloadGLB(d)};
            report('Estimated mesh generated. Review topology and calibrate before insertion.');
        }catch(e){if(active()&&serial===request)report(e.message)}
        finally{busy=false;buttons()}
    };
}
$('gen_scan').onclick=async()=>{const request=++serial;try{report(kind==='photo'?'Preparing reference…':'Detecting contours…');const raw=await read();const num=id=>Number($(id).value);if(kind==='photo'){const d=await generationCall({operation:'photo_reference',source:raw,width_mm:num('gen_width')});if(active()&&serial===request){downloadGLB(d);report('Original photo embedded unchanged in GLB')}return}const args=kind==='trace'?{operation:'auto_sketch',source:raw,parameters:{width_mm:num('gen_width'),plane:$('gen_plane').value,offset:num('gen_offset'),foreground:$('gen_foreground').value,threshold:num('gen_threshold'),simplify_px:num('gen_simplify'),minimum_area:num('gen_area'),smooth:$('gen_smooth').checked}}:{operation:'pdf_inspect',source:raw,page:num('gen_page')-1};const d=await generationCall(args);if(!active()||serial!==request)return;const choices=$('gen_choices');choices.replaceChildren();if(!d.profiles.length){report('No vector profiles detected. Render/crop a drawing as an image and use Auto Sketch.');return}const wrap=document.createElement('div');wrap.style.cssText='position:relative;width:100%;background:#fff;line-height:0;margin:10px 0';const im=document.createElement('img');im.style.cssText='width:100%;display:block';im.src=kind==='pdf'?'data:image/png;base64,'+d.preview_png:'data:'+d.reference.mime+';base64,'+raw;wrap.append(im);const overlay=document.createElementNS('http://www.w3.org/2000/svg','svg');overlay.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';const size=kind==='pdf'?d.page_size_pt:[d.reference.width_mm,d.reference.height_mm];overlay.setAttribute('viewBox','0 0 '+size.join(' '));function shape(tag,attrs){const el=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);overlay.append(el);return el}d.profiles.forEach((p,i)=>{const color=i===0?'#19a253':'#d78316';if(kind==='trace'){for(const [i,loop] of [p.points,...p.holes].map((v,i)=>[i,p.curve_loops?.[i]?.preview||v]))shape('polygon',{points:loop.map(([x,y])=>[x+size[0]/2,size[1]/2-y].join(',')).join(' '),fill:'none',stroke:color,'stroke-width':size[0]/220});const [x,y]=p.points[0];shape('text',{x:x+size[0]/2,y:size[1]/2-y,fill:color,'font-size':size[0]/18}).textContent=i+1}else{const [x,y,x1,y1]=p.bounds_pt;if(p.kind==='circle')shape('ellipse',{cx:(x+x1)/2,cy:(y+y1)/2,rx:(x1-x)/2,ry:(y1-y)/2,fill:'none',stroke:color,'stroke-width':size[0]/300});else if(p.kind==='polygon')shape('polygon',{points:p.points_pt.map(q=>q.join(',')).join(' '),fill:'none',stroke:color,'stroke-width':size[0]/300});else shape('rect',{x,y,width:x1-x,height:y1-y,fill:'none',stroke:color,'stroke-width':size[0]/300});shape('text',{x,y,fill:color,'font-size':size[0]/35}).textContent=p.id+1}});wrap.append(overlay);choices.append(wrap);choices.insertAdjacentHTML('beforeend',select(kind==='trace'?'Closed profile':'Outer profile','gen_profile',d.profiles.map((p,i)=>[String(i),kind==='trace'?'Profile '+(i+1)+' · '+p.holes.length+' inner loop(s)':(p.id+1)+' · '+p.kind]),'0')+(kind==='pdf'?'<div id="gen_holes"></div>':'')+'<button class="primary" id="gen_apply">'+(kind==='trace'?'Create Sketch':'Generate CAD')+'</button>');if(kind==='pdf'){for(const p of d.profiles){const label=document.createElement('label');label.style.cssText='display:block;margin:6px 0';const check=document.createElement('input');check.type='checkbox';check.value=p.id;label.append(check,document.createTextNode(' Cutout '+(p.id+1)+' · '+p.kind));$('gen_holes').append(label)}}report(d.profiles.length+' detected profile(s). Review the numbered outlines.');$('gen_apply').onclick=async()=>{try{if(!active()||serial!==request||model!==baseModel)throw Error('Source or document changed; detect again');const p=d.profiles[Number($('gen_profile').value)];if(kind==='trace'){const previous=setup?.reference;const same=previous?.source_sha256===d.reference.source_sha256;const ref={...d.reference,opacity:same?(previous.opacity??.48):.48,rotation:same?(previous.rotation??0):0,center_x:same?(previous.center_x??0):0,center_y:same?(previous.center_y??0):0};transformTraceProfile(p,ref);generationRefs.set(ref.source_sha256,raw);draft={id:setup?.id||uid(),name:'Auto Sketch '+(model.features.filter(f=>f.type==='sketch').length+1),type:'sketch',kind:'polygon',plane:d.plane,offset:d.offset,x:0,y:0,points:p.points,holes:p.holes,curve_loops:p.curve_loops,reference:ref};mode='sketch';points=[];cursor=null;isEditingProfile=true;view.zoom=Math.min(W()/ref.width_mm,H()/ref.height_mm)*.82;view.px=-(ref.center_x||0)*view.zoom;view.py=(ref.center_y||0)*view.zoom;renderForm();draw();status('Review traced geometry, then Finish Sketch')}else{if(model.features.length&&!confirm('Replace the current document with the generated part?'))return;const result=await generationCall({operation:'pdf_model',source:raw,page:d.page,outer_id:p.id,holes:[...$('gen_holes').querySelectorAll('input:checked')].map(e=>Number(e.value)),reference_width_mm:num('gen_width'),thickness_mm:num('gen_depth')});if(active()&&serial===request){const ok=await commit(result.model,result.model.features.at(-1).id);if(ok)status('Generated CAD · verify against drawing')}}}catch(e){report(e.message)}}}catch(e){if(serial===request)report(e.message)}};
}
const generationDraw=drawSketch;drawSketch=function(){const ref=draft?.reference;if(ref){const bytes=ref.source||generationRefs.get(ref.source_sha256);if(bytes){let im=generationImages.get(ref.source_sha256);if(!im){im=new Image();generationImages.set(ref.source_sha256,im);im.onload=()=>draw();im.src='data:'+ref.mime+';base64,'+bytes}if(im.complete&&im.naturalWidth){const [x,y]=sketchProject([ref.center_x??0,ref.center_y??0]);ctx.save();ctx.translate(x,y);ctx.rotate(-(ref.rotation??0)*Math.PI/180);ctx.globalAlpha=Math.max(0,Math.min(1,ref.opacity??.48));ctx.drawImage(im,-ref.width_mm*view.zoom/2,-ref.height_mm*view.zoom/2,ref.width_mm*view.zoom,ref.height_mm*view.zoom);ctx.restore()}}}generationDraw();if(draft?.kind==='polygon')for(const h of draft.holes||[]){ctx.beginPath();h.forEach((p,i)=>{const q=sketchProject(p);i?ctx.lineTo(...q):ctx.moveTo(...q)});ctx.closePath();ctx.strokeStyle='#bcf36b';ctx.lineWidth=1.7;ctx.stroke()}};
const generationRender=renderForm;renderForm=function(){generationRender();if(draft?.kind!=='polygon'||!draft.reference)return;const f=draft,a=$('form').querySelector('.actions');if(!a)return;a.insertAdjacentHTML('beforebegin',field('Inner contours [[vertices],…]','f_holes',JSON.stringify(f.holes||[]),'text')+'<p>Original image reference · '+(f.reference.source?'embedded':'session only')+'. Trace is editable geometry, not a modified image.</p>');$('f_holes').oninput=()=>{try{const h=JSON.parse($('f_holes').value);if(Array.isArray(h)){if(JSON.stringify(h)!==JSON.stringify(f.holes))delete f.curve_loops;f.holes=h;draw()}}catch{}}};

// Preserve exact fitted curves in the sketch preview; anchor edits deliberately invalidate
// the affected fit instead of retaining stale geometry.
const fittedDraw=drawSketch;
drawSketch=function(){const f=draft;if(!f?.curve_loops?.some(Boolean))return fittedDraw();const old=f.points,holes=f.holes,editing=isEditingProfile;try{f.points=f.curve_loops[0]?.preview||old;f.holes=(holes||[]).map((h,i)=>f.curve_loops[i+1]?.preview||h);isEditingProfile=false;fittedDraw()}finally{f.points=old;f.holes=holes;isEditingProfile=editing}if(editing){for(const h of profileHandles()){const p=sketchProject(h.p);ctx.fillStyle='#bcf36b';ctx.fillRect(p[0]-3,p[1]-3,6,6)}}};
const fittedRender=renderForm;
renderForm=function(){fittedRender();if(!draft?.curve_loops?.some(Boolean))return;const f=draft,a=$('form').querySelector('.actions');if(!a)return;const curves=f.curve_loops.filter(Boolean),err=Math.max(...curves.map(c=>c.sampled_deviation_mm));a.insertAdjacentHTML('beforebegin','<p>Native fitted curves: '+curves.flatMap(c=>c.entities.map(e=>e.kind)).join(', ')+'. Sampled deviation '+fmt(err)+' mm. Dragging an anchor clears that loop’s fit; retrace for automatic refitting.</p><button id="clear_curve_fit">Convert fits to line segments</button>');$('clear_curve_fit').onclick=()=>{delete f.curve_loops;renderForm();draw()};/* Fitted outer loops are invalidated by accepted native vertex edits in formValues. */};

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
            const file=$('ref_file').files[0],width=readNumeric('ref_width'),offset=readNumeric('ref_offset'),opacity=Number($('ref_opacity').value)/100,plane=$('ref_plane').value,rotation=Number($('ref_rotation').value),center_x=readNumeric('ref_x'),center_y=readNumeric('ref_y');if([rotation,center_x,center_y].some(v=>!Number.isFinite(v)||Math.abs(v)>1e6))throw Error('Invalid image transform');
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
// Model coordinates stay in mm; all dimensional controls use document units.
for(const id of ['m_size_mm','m_tx','m_ty','m_tz','base_diameter','base_width','base_length','base_depth','base_overlap','base_x','base_y'])lengthFieldIds.add(id);
function activeMeshBody(){
    const bodies=model.features.filter(f=>f.type==='mesh_body'&&!f.suppressed);
    return bodies.find(f=>f.id===selected)||(bodies.length===1?bodies[0]:null);
}
async function insertMeshData(source,format,name='Mesh Body',digest=null,photoHash=null){
    if(draft){status('Finish or cancel the current command first',true);return}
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
    const f=activeMeshBody(),b=mesh.hybrid?.bodies?.find(x=>x.id===f?.id)?.source_bounds;
    if(!f||!b){status('Select an active mesh body in the feature tree first',true);return}
    const x=(b[0][0]+b[1][0])/2,y=(b[0][1]+b[1][1])/2,w=b[1][0]-b[0][0]+10,h=b[1][1]-b[0][1]+10;
    $('form').innerHTML='<h3>Add Base</h3><p>Create an editable base sketch and extrusion at the bottom of the mesh. Combine Mesh can fuse the two bodies afterward.</p>'+
        select('Shape','base_shape',[['circle','Circular'],['rectangle','Rectangular']],'circle')+
        field('Diameter (mm)','base_diameter',Math.hypot(w,h))+field('Width (mm)','base_width',w)+field('Length (mm)','base_length',h)+
        field('Thickness (mm)','base_depth',6)+field('Overlap into mesh (mm)','base_overlap',1)+field('Center X','base_x',x)+field('Center Y','base_y',y)+
        '<div class="actions"><button class="primary" id="base_apply">Create Base</button><button id="base_cancel">Cancel</button></div>';
    const base=model,marker=$('base_apply');
    function update(){const circle=$('base_shape').value==='circle';$('base_diameter').closest('.field').hidden=!circle;$('base_width').closest('.field').hidden=circle;$('base_length').closest('.field').hidden=circle}
    $('base_shape').onchange=update;update();$('base_cancel').onclick=renderForm;
    marker.onclick=()=>{try{if(model!==base)return;const n=k=>readNumeric(k),depth=n('base_depth'),overlap=n('base_overlap'),kind=$('base_shape').value;const values=[depth,overlap,n('base_x'),n('base_y'),n('base_diameter'),n('base_width'),n('base_length')];if(values.some(x=>!Number.isFinite(x))||depth<=0||overlap<0||overlap>=depth||Math.min(...values.slice(4))<=0)throw Error('Positive dimensions required; overlap must be less than thickness');const sid=uid(),eid=uid(),next=copy(model);next.features.push({id:sid,type:'sketch',kind,name:'Base Sketch',plane:'XY',offset:b[0][2]+overlap-depth,x:n('base_x'),y:n('base_y'),r:n('base_diameter')/2,w:n('base_width'),h:n('base_length')},{id:eid,type:'extrude',name:'Base Extrusion',sketch:sid,distance:depth,operation:'join'});commit(next,eid)}catch(e){status(e.message,true)}};
}
function combineMeshPanel(){
    if(draft){status('Finish or cancel the current command first',true);return}
    const f=activeMeshBody();if(!f||!mesh.hybrid?.has_cad){status('Select a mesh body in the tree and create a CAD solid first',true);return}
    const record=mesh.hybrid.bodies?.find(b=>b.id===f.id);
    if(record?.mesh_boolean_available===false&&!record.native_targets?.length){status('Experimental Boolean unavailable; requires an eligible native solid and a closed supported mesh',true);return}
    draft=copy(f);if(draft.mesh_operation==='separate')draft.mesh_operation='union';
    if(record?.native_targets?.length&&!draft.native_target)draft.native_target=record.native_targets[0].id;
    mode='model';renderForm();draw()
}
const meshRender=renderForm;
renderForm=function(){
    if(draft?.type==='mesh_body'){
        const f=draft;
        const record=mesh.hybrid?.bodies?.find(b=>b.id===f.id);
        const targets=record?.native_targets||[];
        const canCombine=record?.mesh_boolean_available===true||targets.length>0;
        $('form').innerHTML='<h3>'+escape(f.name)+'</h3><p>Experimental Mesh Body · scale by longest dimension. Centered on XY and grounded on Z before translation. Source mesh stays unchanged.</p>'+
            field('Longest dimension (mm)','m_size_mm',f.size_mm)+['tx','ty','tz','rx','ry','rz'].map(k=>field((k[0]==='t'?'Translate ':'Rotate ')+k[1].toUpperCase()+(k[0]==='t'?' (mm)':' (°)'),'m_'+k,f[k]||0)).join('')+
            select('Mesh Boolean','m_operation',[['separate','Separate bodies'],['union','Union with CAD solid'],['difference','Subtract CAD solid from mesh'],['intersection','Intersect with CAD solid']].filter(([v])=>canCombine||v==='separate'||v===f.mesh_operation),f.mesh_operation||'separate')+
            (targets.length?select('Native solid target','m_target',targets.map(t=>[t.id,t.name]),targets.some(t=>t.id===f.native_target)?f.native_target:targets[0].id):'')+
            '<p>Boolean requires closed meshes; Manifold3D is preferred, with a limited low-poly fallback. CAD solids remain independently editable. Vertex colors are shown when available. Separate GLB exports retain source materials; Boolean exports are geometry-only.</p>'+
            '<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div><button id="mesh_source">Export Original Mesh</button>';
        const placementKeys=['size_mm','tx','ty','tz','rx','ry','rz'];
        const placementLocked=!!f.mesh_edits?.length;
        if(placementLocked){
            for(const k of placementKeys)$('m_'+k).disabled=true;
            $('form').insertAdjacentHTML('beforeend','<p>Placement is locked after region edits because those edits reference the original CAD coordinates. Boolean targeting and native feature edits remain available. Undo the region edits before changing placement.</p>');
        }
        $('apply').onclick=()=>{
            if(!placementLocked){
                const values=Object.fromEntries(placementKeys.map(k=>[k,readNumeric('m_'+k)]));
                if(Object.values(values).some(v=>!Number.isFinite(v)||Math.abs(v)>1e6)||values.size_mm<=0){status('Enter valid mesh dimensions and rotations; size must be positive',true);return;}
                Object.assign(f,values);
            }
            f.mesh_operation=$('m_operation').value;if(f.mesh_operation==='separate')delete f.native_target;else if($('m_target'))f.native_target=$('m_target').value;apply(copy(f))
        };$('cancel').onclick=cancel;
        $('mesh_source').onclick=()=>download(new Blob([Uint8Array.from(atob(f.source),v=>v.charCodeAt(0))]),'original.'+f.format);return
    }
    meshRender();
    if(!draft&&mesh.hybrid){$('form').insertAdjacentHTML('beforeend','<p>Hybrid mesh · '+fmt(mesh.hybrid.mesh_triangles)+' triangles · '+(mesh.hybrid.mesh_watertight?'closed mesh':'open mesh')+' · '+(mesh.hybrid.combined?'Boolean result':'separate bodies')+'</p>')}
};
const meshShow=showMesh;
showMesh=function(data,doFit=false){meshShow(data,doFit);const tag=document.querySelector('.stats .tag');if(tag)tag.textContent=data.hybrid?'EXPERIMENTAL HYBRID / TESSELLATED GEOMETRY':'GEOMETRY / EXACT B-REP';if(data.properties?.volume===null)$('vol').textContent='Not combined';if(data.properties?.solids===null)$('solids').textContent='—';if(!draft&&data.hybrid)renderForm()};
async function outputMeshBody(bodyId,fmt){
    const snapshot=model;
    try{
        status('Exporting selected body '+fmt+'…');
        const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:snapshot,format:fmt,body_id:bodyId})});
        if(!r.ok)throw Error((await r.json()).error);
        const f=snapshot.features.find(x=>x.id===bodyId);
        const name=String(f?.name||bodyId).replace(/[^a-zA-Z0-9_-]+/g,'_').slice(0,80)||'body';
        download(await r.blob(),name+'.'+fmt.toLowerCase());
        status('Selected body '+fmt+' exported');
    }catch(e){status(e.message,true)}
}
const meshExport=exportPanel;
exportPanel=function(drawing=false){
    if(!model.features.some(f=>f.type==='mesh_body'&&!f.suppressed))return meshExport(drawing);
    if(drawing){status('Native drawing projections are not available for mesh bodies',true);return}
    const multiple=model.features.filter(f=>f.type==='mesh_body'&&!f.suppressed).length>1||mesh.hybrid?.targeted;
    if(multiple||(mesh.hybrid?.has_cad&&!mesh.hybrid?.combined)){
        const prior=selected;
        cancel();$('form').innerHTML='<h3>Export Hybrid Model</h3><p>Export the whole model or a selected mesh body as GLB. Separate GLB bodies retain materials and textures; Boolean results, STL and OBJ are geometry only. Native Save retains editable features and original sources.</p><div class="field"><label for="hybrid_export_body">Mesh body</label><select id="hybrid_export_body"></select></div><div class="actions"><button id="hybrid_body_stl">Body STL</button><button id="hybrid_body_obj">Body OBJ</button><button id="hybrid_body_glb">Body GLB</button><button id="hybrid_multi_glb">Whole GLB</button><button id="hybrid_body_3mf">Body 3MF</button><button id="hybrid_multi_3mf">Whole 3MF</button><button id="back">Back</button></div>';
        const picker=$('hybrid_export_body');
        for(const f of model.features.filter(f=>f.type==='mesh_body'&&!f.suppressed)){
            const opt=document.createElement('option');opt.value=f.id;opt.textContent=f.name||f.id;picker.append(opt);
        }
        if([...picker.options].some(o=>o.value===prior))picker.value=prior;
        $('hybrid_body_stl').onclick=()=>outputMeshBody(picker.value,'STL');
        $('hybrid_body_obj').onclick=()=>outputMeshBody(picker.value,'OBJ');
        $('hybrid_body_glb').onclick=()=>outputMeshBody(picker.value,'GLB');
        $('hybrid_body_3mf').onclick=()=>outputMeshBody(picker.value,'3MF');
        $('hybrid_multi_3mf').onclick=()=>output('3MF');
        $('hybrid_multi_glb').onclick=()=>output('GLB');$('back').onclick=renderForm;return;
    }
    cancel();$('form').innerHTML='<h3>Export Hybrid Model</h3><p>STL and OBJ require a combined result if both bodies exist. GLB can retain separate geometry. Separate GLB preserves materials; fused exports are geometry-only. Save the native document to preserve the original mesh and CAD history.</p><div class="actions"><button data-out="STL">STL</button><button data-out="OBJ">OBJ</button><button data-out="GLB">GLB</button><button data-out="3MF">3MF</button><button id="back">Back</button></div>';$('form').querySelectorAll('[data-out]').forEach(b=>b.onclick=()=>output(b.dataset.out));$('back').onclick=renderForm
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
        f.points=result.points;f.constraints=result.constraints;relationReports.set(f,result.constraint_report);isEditingProfile=true;points=[];renderForm();draw();status('Sketch relations solved');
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
    const list=$('rel_list');
    (f.constraints||[]).forEach((r,i)=>{
        const row=document.createElement('div');
        row.className='actions';
        const label=document.createElement('span');
        label.textContent=r.type+' · '+(r.i+1)+(r.j!==undefined?' / '+(r.j+1):'');
        row.append(label);
        if(r.type==='length'){
            const input=document.createElement('input');
            input.type='text';input.id='rel_value_'+i;
            input.value=String(displayLength(r.value));
            input.setAttribute('aria-label','Edge '+(r.i+1)+' length ('+lengthUnit()+')');
            input.title='Length in '+lengthUnit()+'; accepts fractions and explicit units';
            input.style.minWidth='0';input.style.width='100%';
            const update=document.createElement('button');
            update.id='rel_update_'+i;update.textContent='Update';
            update.onclick=()=>{
                const value=parseLength(input.value);
                if(!Number.isFinite(value)||value<=0||value>1e6){
                    input.setCustomValidity('Enter a positive, finite length');
                    status(input.validationMessage,true);input.reportValidity();return;
                }
                input.setCustomValidity('');
                const next=copy(f.constraints);
                next[i]={...next[i],value};
                solveDraftRelations(f,next);
            };
            input.oninput=()=>input.setCustomValidity('');
            row.append(input,update);
        }
        const del=document.createElement('button');del.textContent='Remove';
        del.onclick=()=>solveDraftRelations(f,(f.constraints||[]).filter((_,j)=>j!==i));
        row.append(del);list.append(row);
    });
    const type=$('rel_type');function toggle(){ $('rel_j').closest('.field').hidden=!['parallel','perpendicular','equal'].includes(type.value);$('rel_length').closest('.field').hidden=type.value!=='length'}type.onchange=toggle;toggle();
    $('rel_add').onclick=()=>{const t=type.value,i=Number($('rel_i').value),r={type:t,i};if(['parallel','perpendicular','equal'].includes(t)){r.j=Number($('rel_j').value);if(i===r.j){status('Select two different edges',true);return}}if(t==='length'){r.value=readNumeric('rel_length');if(!Number.isFinite(r.value)||r.value<=0||r.value>1e6){status('Enter a positive, finite length',true);return}}if(t==='fixed'){r.x=f.points[i][0];r.y=f.points[i][1]}solveDraftRelations(f,[...(f.constraints||[]),r])};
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
    if(typ==='sheet_face')h+='<p>Base rectangular sheet · dimensions in '+lengthUnit()+'.</p>'+numberFields(f,[['length','Panel tangent length'],['width','Sheet width'],['thickness','Stock thickness'],['k_factor','Default K factor']]);
    else if(typ==='sheet_flange')h+='<p>Full-width flange at the end of the preceding panel. Signed bend angle sets bend direction. Length is tangent-to-edge, not an outside dimension.</p>'+numberFields(f,[['length','Flange tangent length'],['angle','Signed bend angle (°)'],['radius','Inside bend radius'],['k_factor','K factor']]);
    else {
        h+=select('Panel','sm_panel',panels.map(p=>[p.id,p.name]),f.panel);
        if(typ==='sheet_tab')h+=select('Free edge','sm_edge',[['start','Start edge'],['end','End edge'],['left','Left side'],['right','Right side']],f.edge)+numberFields(f,[['position','Edge center position (mm)'],['span','Tab width'],['depth','Tab projection']])+'<p>Start/end positions are measured across the width from center. Side positions are measured along the panel from its starting tangent.</p>';
        else h+=numberFields(f,[['x','Center along panel'],['y','Center across width'],['length',typ==='sheet_hole'?'Diameter':'Cut length'],...(typ==='sheet_hole'?[]:[['width','Cut width']])])+'<p>Through cut on the selected planar panel; geometry must stay clear of bends and edges.</p>'
    }
    p.innerHTML=h+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
    $('apply').onclick=()=>{for(const k of ['length','width','thickness','k_factor','angle','radius','position','span','depth','x','y'])if($('f_'+k))f[k]=readNumeric('f_'+k);if($('sm_panel'))f.panel=$('sm_panel').value;if($('sm_edge'))f.edge=$('sm_edge').value;apply(copy(f))};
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
function metricCapturePanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,p=$('form');
    p.innerHTML='<h3>Calibrated Photo Reconstruction</h3><p>Use 3–24 photographs of a fixed 3D marker target and subject, with matching binary subject masks. Match photo and mask filenames before the extension. The calibration JSON supplies camera intrinsics, distortion, marker coordinates and reconstruction bounds in mm. No COLMAP or GPU required. More than 12 views automatically selects a coherent subset.</p>'+
        '<div class="field"><label for="mc_photos">Photographs</label><input id="mc_photos" type="file" accept="image/png,image/jpeg" multiple></div>'+
        '<div class="field"><label for="mc_masks">Matching binary PNG masks</label><input id="mc_masks" type="file" accept="image/png" multiple></div>'+
        '<div class="field"><label for="mc_config">Calibration JSON</label><input id="mc_config" type="file" accept=".json,application/json"></div>'+
        select('Geometry resolution','mc_resolution',[['64','64 · Draft'],['128','128 · Standard'],['192','192 · Detail'],['256','256 · High detail']],'128')+
        '<label><input type="checkbox" id="mc_accept"> Allow estimated geometry; hidden surfaces remain uncertain.</label>'+
        '<div class="actions"><button id="mc_check">Check Calibration</button><button class="primary" id="mc_run">Reconstruct</button><button id="mc_back">Back</button></div><p id="mc_result" role="status"></p><div id="mc_preview"></div><div class="actions" id="mc_actions" hidden><button id="mc_insert">Insert Mesh Body</button><button id="mc_export">Export GLB</button><button id="mc_receipt">Export Receipt</button></div>';
    const marker=$('mc_result');let busy=false,result=null,serial=0;
    const active=()=>model===base&&$('mc_result')===marker&&!draft;
    const controls=['mc_photos','mc_masks','mc_config','mc_resolution','mc_accept','mc_check','mc_run','mc_back'];
    function reset(){serial++;result=null;$('mc_actions').hidden=true;$('mc_preview').replaceChildren();marker.textContent=''}
    for(const id of controls.slice(0,5))$(id).onchange=reset;
    $('mc_back').onclick=()=>{serial++;multiViewPanel()};
    async function request(check){
        if(!active()||busy)return;reset();const id=serial;busy=true;for(const c of controls)$(c).disabled=true;
        try{
            const photos=[...$('mc_photos').files],masks=[...$('mc_masks').files],config=$('mc_config').files[0];
            if(photos.length<3||photos.length>24||photos.length!==masks.length||!config||config.size>128000)throw Error('Choose 3–24 photo/mask pairs and a calibration JSON under 128 KB');
            if(!check&&!$('mc_accept').checked)throw Error('Confirm estimated geometry first');
            const stem=f=>f.name.replace(/\.[^.]+$/,'').toLowerCase();
            const byName=new Map(masks.map(f=>[stem(f),f]));
            if(byName.size!==masks.length||new Set(photos.map(stem)).size!==photos.length||photos.some(f=>!byName.has(stem(f))))throw Error('Photo and mask basenames must match uniquely');
            if([...photos,...masks].some(f=>f.size>10000000)||[...photos,...masks].reduce((a,f)=>a+f.size,0)>48000000)throw Error('Capture exceeds 48 MB total or 10 MB per file');
            const cfg=JSON.parse(await config.text());
            const body={operation:check?'calibrate_markers':'marker_hull',allow_estimate:$('mc_accept').checked,marker_map:cfg.marker_map,intrinsic:cfg.intrinsic,distortion:cfg.distortion,bounds_mm:cfg.bounds_mm,resolution:Number($('mc_resolution').value),images:[],masks:[]};
            if(photos.length>12)body.view_selection={count:12};
            for(const file of photos){body.images.push(await multiRead(file));body.masks.push(await multiRead(byName.get(stem(file))))}
            if(!active()||serial!==id)return;marker.textContent=check?'Recovering camera poses…':'Recovering camera poses and reconstructing metric geometry…';
            const d=await multiCall(body);if(!active()||serial!==id)return;
            if(check){marker.textContent=d.views.length+' calibrated views; maximum RMS '+Math.max(...d.views.map(v=>v.inlier_rms_px)).toFixed(3)+' px. Review target dimensions before reconstructing.';return}
            const bounds=d.calibrated_bounds_mm,size=d.calibrated_longest_extent_mm;
            if(!Array.isArray(bounds)||bounds.length!==2||bounds.some(b=>!Array.isArray(b)||b.length!==3||!b.every(Number.isFinite))||!Number.isFinite(size)||size<=0||!d.quality?.watertight)throw Error('Invalid calibrated reconstruction receipt');
            const placement={size_mm:size,tx:(bounds[0][0]+bounds[1][0])/2,ty:(bounds[0][1]+bounds[1][1])/2,tz:bounds[0][2]};
            const feature={id:'metric-preview',type:'mesh_body',name:'Calibrated preview',source:d.glb,format:'glb',source_sha256:d.artifact_sha256,rx:0,ry:0,rz:0,mesh_operation:'separate',...placement};
            const data=await build({version:1,units:'in',features:[feature]});
            if(!active()||serial!==id)return;
            if(data.hybrid?.source_sha256!==d.artifact_sha256)throw Error('Preview artifact mismatch');
            const canvas=document.createElement('canvas');canvas.width=320;canvas.height=240;canvas.style.cssText='display:block;width:100%;max-width:320px;background:#101719';drawGenerationPreview(canvas,data);
            const rotate=document.createElement('input');rotate.type='range';rotate.min='0';rotate.max='360';rotate.value='35';rotate.setAttribute('aria-label','Preview rotation in degrees');rotate.oninput=()=>{if(active()&&serial===id)drawGenerationPreview(canvas,data,Number(rotate.value))};
            $('mc_preview').append(canvas,rotate);result={d,placement};$('mc_actions').hidden=false;
            const selection=d.view_selection?(' Used '+d.view_selection.selected.length+' of '+d.view_selection.candidates+' views; rejected inconsistent views: '+(d.view_selection.rejected_incoherent.map(v=>v.view+1).join(', ')||'none')+'. '):' ';
            marker.textContent=d.calibration.views.length+' calibrated views; '+d.quality.triangles.toLocaleString()+' triangles.'+selection+'Reconstructed extents: '+bounds[1].map((v,i)=>((v-bounds[0][i])/25.4).toFixed(4)).join(' × ')+' in. Maximum reprojection RMS '+d.calibration.max_rms_px.toFixed(3)+' px. Scale derived from supplied calibration target, not independently verified.';
        }catch(e){if(active()&&serial===id)marker.textContent=e.message}
        finally{busy=false;if(active())for(const c of controls)$(c).disabled=false}
    }
    $('mc_check').onclick=()=>request(true);$('mc_run').onclick=()=>request(false);
    $('mc_export').onclick=()=>{if(active()&&result)downloadGLB(result.d)};
    $('mc_receipt').onclick=()=>{if(active()&&result){const {glb,...receipt}=result.d;download(new Blob([JSON.stringify(receipt,null,2)],{type:'application/json'}),'calibrated-reconstruction.json')}};
    $('mc_insert').onclick=async()=>{if(!active()||!result)return;const {d,placement}=result;await insertMeshData(d.glb,'glb','Calibrated Reconstruction',d.artifact_sha256,d.source_sha256);if(model===base&&draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){Object.assign(draft,placement);const {glb,...receipt}=d;draft.reconstruction=receipt;renderForm();draw();status('Review calibrated placement and size, then Apply')}};
}
function humanGeneratePanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,p=$('form');
    p.innerHTML='<h3>Human Reconstruction · BETA</h3><p>Upload photos of the same head or full body. Select compatible surface views. Keep selected surface views in the same pose. Experimental rigid-region normalization can use additional poses for local detail only. Full unclipped subject silhouettes and varying camera elevations are needed. Local landmark and foreground models must be provisioned unless observations and masks are supplied through the API.</p>'+
        select('Subject','hg_scope',[['head','Head / face'],['body','Full body / figure'],['figure','Action Figure']],'head')+
        '<div id="hg_figure_options" hidden>'+field('Finished height (inches)','hg_figure_height',6)+'<p>Use full-length standing views around the subject plus clear facial detail. Qualified figures preserve the observed clothing and face; unsupported captures retain only the raw reconstruction.</p></div>'+
        '<div class="field"><label for="hg_photos">3–48 photographs</label><input id="hg_photos" type="file" accept="image/png,image/jpeg" multiple></div>'+
        '<div class="field"><label for="hg_masks">Optional matching binary PNG masks (same basenames)</label><input id="hg_masks" type="file" accept="image/png" multiple></div>'+
        '<div id="hg_neutral"></div><p id="hg_runtime" role="status">Checking local human reconstruction runtime…</p><button id="hg_setup" hidden>Install local human models</button>'+
        select('Geometry resolution','hg_resolution',[['64','64 · Draft'],['128','128 · Standard'],['192','192 · Detail'],['256','256 · High detail']],'128')+
        '<label><input type="checkbox" id="hg_dense" checked> Recover supported stereo detail</label>'+
        '<label><input type="checkbox" id="hg_detail" checked> Detect fine anatomical feature candidates locally</label>'+
        '<label><input type="checkbox" id="hg_closeups"> Automatically register non-surface photos as same-pose close-ups</label>'+
        '<label><input type="checkbox" id="hg_pose"> Use non-surface photos for experimental rigid-region pose normalization (same local anatomy)</label>'+   
        '<div id="hg_reference_panel" hidden><label><input type="checkbox" id="hg_reference"> Fit generic CC0 anatomical reference (separate estimated candidate)</label><label><input type="checkbox" id="hg_combined" checked> Combine qualified anatomical repairs</label><p id="hg_reference_status"></p></div>'+
        '<details><summary>Advanced landmark selection</summary><p>Candidate nose and mid-face landmarks are an experimental geometric heuristic, not verified visibility or neutral-expression labels.</p><input id="hg_labels" type="text" value="1,4,5,6,19,94,168,197,195,98,327,2,97,326,64,294,129,358,49,279,122,351,196,419"></details>'+
        '<details id="hg_review_panel"><summary>Review / correct landmarks</summary><p>Mark only visible landmarks. Click a photo to place or move the selected landmark; exclude occluded or incorrect points. Corrections stay in this session.</p><div class="actions"><button id="hg_review_load">Detect landmarks for review</button><button id="hg_review_manual">Start manual review</button></div><div id="hg_review_tools" hidden><div class="field"><label for="hg_review_view">Photograph</label><select id="hg_review_view"></select></div><div class="field"><label for="hg_review_kind">Landmark group</label><select id="hg_review_kind"><option value="coarse">Camera / pose anchors</option><option value="detail">Fine anatomy</option></select></div><div class="field"><label for="hg_review_label">Landmark</label><select id="hg_review_label"></select></div><div class="field"><label for="hg_review_zoom">Zoom</label><input id="hg_review_zoom" type="range" min="1" max="4" step=".25" value="1"></div><div id="hg_review_scroll" style="overflow:auto;max-height:480px;max-width:100%;background:#101719"><canvas id="hg_review_canvas" style="display:block;cursor:crosshair" aria-label="Photo landmark placement"></canvas></div><div class="actions"><button id="hg_review_exclude">Exclude selected point</button><button id="hg_review_restore">Restore detected point</button><button id="hg_review_undo">Undo edit</button><button id="hg_review_clear">Discard review</button></div><p id="hg_review_status" role="status"></p></div></details>'+
        '<label><input type="checkbox" id="hg_accept"> Selected surface photographs show the same static expression and subject shape. Allow estimated geometry.</label>'+
        '<div class="actions"><button id="hg_run" class="primary">Generate Model</button><button id="hg_back">Back</button></div><p id="hg_status" role="status"></p><div id="hg_preview"></div><div class="actions" id="hg_actions" hidden><button id="hg_insert">Insert Mesh Body</button><button id="hg_export">Export GLB</button><button id="hg_reference_export" hidden>Export estimated reference GLB</button><button id="hg_detail_export" hidden>Export fine-feature candidate GLB</button><button id="hg_joint_export" hidden>Export joint surface candidate GLB</button><button id="hg_gap_export" hidden>Export protected gap completion GLB</button><button id="hg_feature_export" hidden>Export estimated feature completion GLB</button><button id="hg_removal_export" hidden>Export estimated gap repair GLB</button><button id="hg_combined_export" hidden>Export combined reconstruction GLB</button><button id="hg_figure_insert" hidden>Insert qualified figure</button><button id="hg_figure_stl" hidden>Export figure STL</button><button id="hg_figure_3mf" hidden>Export figure 3MF</button></div>';
    const message=$('hg_status');let busy=false,result=null,serial=0;
    const active=()=>model===base&&$('hg_status')===message&&!draft;
    const controls=['hg_photos','hg_masks','hg_resolution','hg_dense','hg_labels','hg_accept','hg_detail','hg_closeups','hg_pose','hg_figure_height','hg_run','hg_back'];
    function reset(){serial++;result=null;$('hg_actions').hidden=true;$('hg_preview').replaceChildren();message.textContent=''}
    $('hg_photos').onchange=()=>{
        discardReview();reset();const list=$('hg_neutral');list.replaceChildren();
        for(const [i,file] of [...$('hg_photos').files].entries()){
            const label=document.createElement('label');label.style.display='block';
            const check=document.createElement('input');check.type='checkbox';check.value=String(i);check.checked=true;check.onchange=reset;
            label.append(check,document.createTextNode(' Surface view: '+file.name));list.append(label)
        }
    };
    for(const id of controls.slice(1,6))$(id).onchange=reset;
    $('hg_back').onclick=()=>{serial++;renderForm();draw()};
    let runtimeReady=false,lastRuntime=null;
    let review=null,reviewSource=null,reviewFiles=[],reviewDimensions=[],reviewLabels={},reviewUndo=[],reviewImage=null,reviewImageSerial=0;
    const reviewIds=['hg_review_load','hg_review_manual','hg_review_view','hg_review_kind','hg_review_label','hg_review_zoom','hg_review_exclude','hg_review_restore','hg_review_undo','hg_review_clear'];
    const bodyNames={b0:'Nose',b7:'Left ear',b8:'Right ear',b11:'Left shoulder',b12:'Right shoulder',b13:'Left elbow',b14:'Right elbow',b15:'Left wrist',b16:'Right wrist',b17:'Left little finger',b18:'Right little finger',b19:'Left index finger',b20:'Right index finger',b21:'Left thumb',b22:'Right thumb',b23:'Left hip',b24:'Right hip',b25:'Left knee',b26:'Right knee',b27:'Left ankle',b28:'Right ankle',b29:'Left heel',b30:'Right heel',b31:'Left foot tip',b32:'Right foot tip'};
    const faceNames={'1':'Nose tip','4':'Nose tip upper','5':'Nose ridge','6':'Nose bridge','19':'Nose underside','94':'Nose base','168':'Between eyes','197':'Upper nose ridge','195':'Mid nose ridge','98':'Right nostril','327':'Left nostril','2':'Nose base center','97':'Right nostril inner','326':'Left nostril inner','64':'Right nose side','294':'Left nose side','129':'Right nose outer','358':'Left nose outer','49':'Right nose edge','279':'Left nose edge','122':'Right nose bridge','351':'Left nose bridge','196':'Right upper bridge','419':'Left upper bridge','33':'Right outer eye','133':'Right inner eye','263':'Left outer eye','362':'Left inner eye','152':'Chin','61':'Right mouth corner','291':'Left mouth corner'};
    const reviewScope=()=>$('hg_scope').value==='head'?'head':'body';
    const currentView=()=>Number($('hg_review_view').value);
    const currentKind=()=>$('hg_review_kind').value;
    function canRun(){return runtimeReady||!!review}
    function refreshRun(){if(active())$('hg_run').disabled=busy||!canRun()}
    function discardReview(){reviewImageSerial++;review=null;reviewSource=null;reviewFiles=[];reviewDimensions=[];reviewLabels={};reviewUndo=[];reviewImage=null;$('hg_review_canvas').width=1;$('hg_review_canvas').height=1;$('hg_review_tools').hidden=true;$('hg_review_status').textContent='';refreshRun()}
    function setOptions(el,options){el.replaceChildren(...options.map(([value,label])=>{const o=document.createElement('option');o.value=value;o.textContent=label;return o}))}
    function reviewKeys(){
        const kind=currentKind(),keys=reviewLabels[kind]||[];
        if(kind==='coarse'&&reviewScope()==='head'){
            const stable=$('hg_labels').value.split(',').map(x=>x.trim()).filter(Boolean);
            return keys.filter(k=>stable.includes(k))
        }return keys
    }
    function updateReviewLabels(){const old=$('hg_review_label').value;setOptions($('hg_review_label'),reviewKeys().map(k=>[k,bodyNames[k]||faceNames[k]||k.replaceAll('_',' ')]));if(reviewKeys().includes(old))$('hg_review_label').value=old;drawReview()}
    function drawReview(){
        if(!active()||!review||!reviewImage)return;
        const i=currentView(),kind=currentKind(),label=$('hg_review_label').value,pts=review.views[i][kind],canvas=$('hg_review_canvas'),[w,h]=reviewDimensions[i];
        const baseWidth=Math.max(160,Math.min(640,$('hg_review_scroll').clientWidth||320));
        const scale=baseWidth/w*Number($('hg_review_zoom').value);
        canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));
        canvas.style.width=canvas.width+'px';canvas.style.height=canvas.height+'px';
        const ctx=canvas.getContext('2d'),sx=canvas.width/w,sy=canvas.height/h;
        ctx.drawImage(reviewImage,0,0,canvas.width,canvas.height);
        for(const [k,p] of Object.entries(pts)){
            if(!reviewKeys().includes(k))continue;
            const x=p[0]*sx,y=p[1]*sy;ctx.beginPath();ctx.arc(x,y,k===label?6:3,0,Math.PI*2);ctx.fillStyle=k===label?'#ffcc66':'#42d9c2';ctx.fill();ctx.strokeStyle='#101719';ctx.lineWidth=1.5;ctx.stroke();
            if(k===label){ctx.font='12px sans-serif';ctx.fillStyle='#ffcc66';ctx.fillText(bodyNames[k]||faceNames[k]||k,x+8,y-8)}
        }
        const p=pts[label];$('hg_review_status').textContent='Photo '+(i+1)+' of '+review.views.length+' · '+Object.keys(pts).length+' observations · '+(p?'Selected point: '+p.map(x=>x.toFixed(1)).join(', ')+' px':'Selected point absent / excluded')+' · '+reviewUndo.length+' edits available to undo.';
        $('hg_review_undo').disabled=busy||!reviewUndo.length;
    }
    async function loadReviewImage(){
        if(!review||!active())return;const i=currentView(),epoch=++reviewImageSerial;reviewImage=null;
        const blob=URL.createObjectURL(reviewFiles[i]);try{
            const im=new Image();im.src=blob;await im.decode();
            if(!active()||!review||epoch!==reviewImageSerial)return;
            if(im.naturalWidth!==reviewDimensions[i][0]||im.naturalHeight!==reviewDimensions[i][1])throw Error('Photo coordinate dimensions changed');
            reviewImage=im;drawReview()
        }catch(e){if(active()&&epoch===reviewImageSerial)$('hg_review_status').textContent=e.message}finally{URL.revokeObjectURL(blob)}
    }
    function editReview(value){
        if(!active()||busy||!review||!reviewImage)return;const i=currentView(),kind=currentKind(),k=$('hg_review_label').value;
        if(!reviewKeys().includes(k))return;
        const pts=review.views[i][kind],old=Object.hasOwn(pts,k)?pts[k].slice():null;
        reviewUndo.push({i,kind,k,old});if(reviewUndo.length>512)reviewUndo.shift();
        if(value===null)delete pts[k];else pts[k]=value.slice();
        reset();drawReview();refreshRun()
    }
    async function beginReview(manual){
        if(!active()||busy)return;reset();const epoch=serial;busy=true;
        for(const c of [...controls,...reviewIds,'hg_scope','hg_setup','hg_reference','hg_combined'])$(c).disabled=true;
        for(const c of $('hg_neutral').querySelectorAll('input'))c.disabled=true;
        try{
            const files=[...$('hg_photos').files];if(files.length<3||files.length>48||files.reduce((n,f)=>n+f.size,0)>48000000||files.some(f=>f.size>10000000))throw Error('Choose 3–48 photos within 48 MB');
            const images=[];for(const f of files)images.push(await multiRead(f));
            if(!active()||epoch!==serial)return;
            message.textContent=manual?'Preparing manual landmark editor…':'Detecting candidate landmarks locally…';
            const d=await multiCall({operation:'human_landmark_review',scope:reviewScope(),allow_estimate:true,manual_only:manual,images});
            if(!active()||epoch!==serial)return;
            if(d.review?.views?.length!==files.length||d.dimensions?.length!==files.length)throw Error('Invalid review response');
            review=d.review;reviewSource=JSON.parse(JSON.stringify(review));reviewFiles=files;reviewDimensions=d.dimensions;reviewLabels={coarse:d.coarse_labels,detail:d.detail_labels};reviewUndo=[];
            setOptions($('hg_review_view'),files.map((f,i)=>[String(i),(i+1)+': '+f.name]));
            $('hg_review_kind').value='coarse';$('hg_review_zoom').value='1';$('hg_review_tools').hidden=false;updateReviewLabels();await loadReviewImage();
            if(active()&&epoch===serial)message.textContent='Landmark review ready. '+Object.values(d.diagnostics||{}).join('; ')+'. Select Generate Model when finished.'
        }catch(e){if(active()&&epoch===serial)message.textContent=e.message}
        finally{busy=false;if(active()){for(const c of [...controls,...reviewIds,'hg_scope','hg_setup','hg_combined'])$(c).disabled=false;$('hg_reference').disabled=!lastRuntime?.human?.anatomical_reference_ready;for(const c of $('hg_neutral').querySelectorAll('input'))c.disabled=false;refreshRun();drawReview()}}
    }
    $('hg_labels').onchange=()=>{reset();if(review)updateReviewLabels()};
    $('hg_review_load').onclick=()=>beginReview(false);$('hg_review_manual').onclick=()=>beginReview(true);
    $('hg_review_view').onchange=loadReviewImage;$('hg_review_kind').onchange=updateReviewLabels;$('hg_review_label').onchange=drawReview;$('hg_review_zoom').oninput=drawReview;
    $('hg_review_canvas').onclick=e=>{if(!review||!reviewImage||busy)return;const b=e.currentTarget.getBoundingClientRect(),[w,h]=reviewDimensions[currentView()];editReview([Math.max(0,Math.min(w-1,(e.clientX-b.left)/b.width*w)),Math.max(0,Math.min(h-1,(e.clientY-b.top)/b.height*h))])};
    $('hg_review_exclude').onclick=()=>editReview(null);
    $('hg_review_restore').onclick=()=>{if(reviewSource)editReview(reviewSource.views[currentView()][currentKind()][$('hg_review_label').value]||null)};
    $('hg_review_undo').onclick=()=>{if(!review||busy||!reviewUndo.length)return;const e=reviewUndo.pop(),pts=review.views[e.i][e.kind];if(e.old===null)delete pts[e.k];else pts[e.k]=e.old;reset();$('hg_review_view').value=String(e.i);$('hg_review_kind').value=e.kind;updateReviewLabels();$('hg_review_label').value=e.k;loadReviewImage();refreshRun()};
    $('hg_review_clear').onclick=()=>{if(!busy){discardReview();reset()}};

    $('hg_scope').onchange=()=>{discardReview();reset();const figure=$('hg_scope').value==='figure';$('hg_figure_options').hidden=!figure;$('hg_reference_panel').hidden=$('hg_scope').value==='head';if(figure){$('hg_detail').checked=true;$('hg_dense').checked=true;$('hg_reference').checked=!!lastRuntime?.human?.anatomical_reference_ready;$('hg_combined').checked=true}if(lastRuntime)runtime(lastRuntime)};$('hg_figure_height').onchange=reset;
    $('hg_reference').onchange=reset;$('hg_combined').onchange=reset;$('hg_detail').onchange=reset;$('hg_closeups').onchange=()=>{if($('hg_closeups').checked)$('hg_pose').checked=false;reset()};$('hg_pose').onchange=()=>{if($('hg_pose').checked)$('hg_closeups').checked=false;reset()};
    $('hg_run').disabled=true;
    function runtime(d){
        if(!active())return;
        const h=d.human||{};
        lastRuntime=d;
        runtimeReady=$('hg_scope').value==='head'?h.landmarks_ready===true:$('hg_scope').value==='figure'?(h.body_landmarks_ready===true&&h.landmarks_ready===true):h.body_landmarks_ready===true;
        refreshRun();
        $('hg_setup').hidden=!h.can_provision||(runtimeReady&&h.foreground_ready&&($('hg_scope').value==='head'||h.anatomical_reference_ready));
        $('hg_reference').disabled=!h.anatomical_reference_ready;
        $('hg_reference_status').textContent=h.anatomical_reference_ready?'Reference asset verified; fit may be rejected if photos disagree.':'Install local human models to obtain the reference asset.';
        $('hg_setup').textContent='Install local human models ('+Math.ceil((h.download_bytes||0)/1000000)+' MB)';
        $('hg_runtime').textContent=(runtimeReady?'Local '+$('hg_scope').value+' landmark model verified.':'Local '+$('hg_scope').value+' landmark model not configured.')
            +' '+(h.foreground_ready?'Automatic foreground removal available.':'Use transparent photos or matching masks until foreground runtime is configured.')+' Manual landmark review is available without landmark models.';
    }
    multiCall({operation:'status',human:true}).then(runtime).catch(e=>{if(active())$('hg_runtime').textContent='Human runtime check failed: '+e.message});
    $('hg_setup').onclick=async()=>{
        if(!active()||busy)return;
        busy=true;$('hg_setup').disabled=true;$('hg_run').disabled=true;$('hg_scope').disabled=true;
        $('hg_runtime').textContent='Downloading and verifying local models. No photographs are transmitted.';
        try{runtime(await multiCall({operation:'human_provision',confirm_download:true}))}
        catch(e){if(active())$('hg_runtime').textContent=e.message}
        finally{busy=false;if(active()){$('hg_setup').disabled=false;$('hg_scope').disabled=false;$('hg_run').disabled=!canRun()}}
    };
    $('hg_run').onclick=async()=>{
        if(!active()||busy||!canRun())return;reset();const id=serial;busy=true;
        for(const c of [...controls,...reviewIds,'hg_scope','hg_setup','hg_reference','hg_combined'])$(c).disabled=true;
        for(const c of $('hg_neutral').querySelectorAll('input'))c.disabled=true;
        try{
            const photos=[...$('hg_photos').files],masks=[...$('hg_masks').files];
            if(photos.length<3||photos.length>48||[...photos,...masks].reduce((a,f)=>a+f.size,0)>48000000||[...photos,...masks].some(f=>f.size>10000000))throw Error('Choose 3–48 photographs within 48 MB total');
            if(!$('hg_accept').checked)throw Error('Confirm static surface views and estimated geometry');
            const neutral=[...$('hg_neutral').querySelectorAll('input:checked')].map(c=>Number(c.value));
            if(neutral.length<3)throw Error('Select at least three compatible surface views');
            const figureMode=$('hg_scope').value==='figure';const scope=figureMode?'body':$('hg_scope').value;
            const labels=$('hg_labels').value.split(',').map(s=>s.trim()).filter(Boolean);
            if(scope==='head'&&(labels.length<12||labels.length>64||new Set(labels).size!==labels.length||labels.some(s=>!/^\d+$/.test(s)||Number(s)>477)))throw Error('Choose 12–64 unique landmark IDs between 0 and 477');
            const stem=f=>f.name.replace(/\.[^.]+$/,'').toLowerCase();
            const byName=new Map(masks.map(f=>[stem(f),f]));
            if(byName.size!==masks.length||new Set(photos.map(stem)).size!==photos.length||masks.some(f=>!photos.some(p=>stem(p)===stem(f))))throw Error('Photo and optional mask basenames must match uniquely');
            const body={operation:'human_generate',scope,allow_estimate:true,images:[],masks:[],neutral_indices:neutral,...(scope==='head'?{stable_labels:labels}:{}),resolution:Number($('hg_resolution').value),dense_detail:$('hg_dense').checked,auto_detail:$('hg_detail').checked,auto_closeups:$('hg_closeups').checked,normalize_pose:$('hg_pose').checked};
            if(figureMode){const height=Number($('hg_figure_height').value);if(!Number.isFinite(height)||height<2||height>12)throw Error('Choose 2–12 inch finished height');body.action_figure={height_inches:height};body.auto_detail=true;body.combined_repair=true}
            if(scope==='body'&&$('hg_reference').checked&&lastRuntime?.human?.anatomical_reference_ready){body.anatomical_prior={provider:'makehuman_hm08',reference_authorized:true};body.combined_repair=$('hg_combined').checked}
            if(review){if(review.scope!==scope||reviewFiles.length!==photos.length||photos.some((f,i)=>f!==reviewFiles[i]))throw Error('Review does not match selected photographs');body.landmark_review=JSON.parse(JSON.stringify(review));if(scope==='head')for(const v of body.landmark_review.views)v.coarse=Object.fromEntries(Object.entries(v.coarse).filter(([k])=>labels.includes(k)))}
            for(const f of photos){body.images.push(await multiRead(f));body.masks.push(byName.has(stem(f))?await multiRead(byName.get(stem(f))):null)}
            if(!active()||serial!==id)return;
            message.textContent='Estimating cameras, reconstructing geometry and checking surface detail locally…';
            const d=await multiCall(body);if(!active()||serial!==id)return;
            if(!d.native_import||!d.quality?.watertight||!d.geometry_only||!d.glb)throw Error('No valid CAD mesh returned');
            const figure=d.action_figure_candidate?.available?d.action_figure_candidate:null;const display=figure||d;
            const preview=await build({version:1,units:'in',features:[{id:'human-preview',type:'mesh_body',name:'Generated geometry',source:display.glb,format:'glb',source_sha256:display.artifact_sha256,size_mm:figure?figure.reconstruction.longest_extent_mm:100,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0,mesh_operation:'separate'}]});
            if(!active()||serial!==id)return;
            if(preview.hybrid?.source_sha256!==display.artifact_sha256)throw Error('Preview artifact mismatch');
            const canvas=document.createElement('canvas');canvas.width=320;canvas.height=240;canvas.style.cssText='display:block;width:100%;max-width:320px;background:#101719';drawGenerationPreview(canvas,preview);
            const rotate=document.createElement('input');rotate.type='range';rotate.min='0';rotate.max='360';rotate.value='35';rotate.setAttribute('aria-label','Preview rotation in degrees');rotate.oninput=()=>{if(active()&&serial===id)drawGenerationPreview(canvas,preview,Number(rotate.value))};
            $('hg_preview').append(canvas,rotate);result=d;$('hg_actions').hidden=false;$('hg_reference_export').hidden=!d.reference_candidate?.available;$('hg_detail_export').hidden=!d.fine_feature_candidate?.glb;$('hg_joint_export').hidden=!d.joint_surface_candidate?.glb;$('hg_gap_export').hidden=!d.gap_completion_candidate?.glb;$('hg_feature_export').hidden=!d.feature_completion_candidate?.glb;$('hg_removal_export').hidden=!d.gap_removal_candidate?.glb;$('hg_combined_export').hidden=!d.combined_repair_candidate?.glb;$('hg_figure_insert').hidden=!figure;$('hg_figure_stl').hidden=!figure;$('hg_figure_3mf').hidden=!figure;$('hg_insert').textContent=figureMode?'Insert raw reconstruction':'Insert Mesh Body';$('hg_export').textContent=figureMode?'Export raw GLB':'Export GLB';
            message.textContent=d.quality.triangles.toLocaleString()+' triangles; '+d.reconstruction.accepted_pose_views.length+' accepted camera poses; '+(d.reconstruction.dense_status==='accepted'?'supported stereo detail accepted':'silhouette-only geometry (dense detail: '+d.reconstruction.dense_status+')')+'. Scale estimated; preview uses 100 mm longest extent. Set desired size when inserting.'+(d.reference_candidate?' Reference: '+(d.reference_candidate.available?'separate estimated candidate available':(d.reference_candidate.reconstruction?.reason||'not accepted'))+'.':'');
            if(figureMode)message.textContent=figure?'Qualified figure: '+figure.reconstruction.height_inches+' in; '+figure.reconstruction.face_landmark_count+' independently triangulated facial points; '+Math.round(figure.reconstruction.mean_silhouette_iou*100)+'% mean silhouette overlap; no detected triangle intersections; minimum sampled thickness '+figure.reconstruction.print_integrity.thickness.minimum_sampled_mm.toFixed(2)+' mm.'+(figure.reconstruction.thickness_repair?.accepted?' Local thickness correction accepted (maximum movement '+figure.reconstruction.thickness_repair.max_displacement_mm.toFixed(2)+' mm).':' No thickness correction applied.')+' Preview shows sized figure. Exact likeness, continuous minimum thickness and print supports not independently verified.':'Figure not qualified: '+(d.action_figure_candidate?.reason||'No qualified candidate')+' '+(d.action_figure_candidate?.candidate_failures||[]).map(x=>x.candidate+': '+x.reason+(x.print_integrity?.thickness?.minimum_sampled_mm!=null?' (minimum sampled '+x.print_integrity.thickness.minimum_sampled_mm.toFixed(2)+' mm; requested '+x.print_integrity.thickness.minimum_requested_mm+' mm)':'')).join('; ')+'. Raw reconstruction remains available for correction.';
        }catch(e){if(active()&&serial===id)message.textContent=e.message}
        finally{busy=false;if(active()){for(const c of [...controls,...reviewIds,'hg_scope','hg_setup'])$(c).disabled=false;refreshRun();drawReview();$('hg_reference').disabled=!lastRuntime?.human?.anatomical_reference_ready;$('hg_combined').disabled=false;for(const c of $('hg_neutral').querySelectorAll('input'))c.disabled=false}}
    };
    $('hg_reference_export').onclick=()=>{const d=result?.reference_candidate;if(d?.available&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'estimated-anatomical-reference.glb')};
    function figureExport(key,ext,mime){const d=result?.action_figure_candidate;if(d?.available&&d[key]&&active())download(new Blob([Uint8Array.from(atob(d[key]),c=>c.charCodeAt(0))],{type:mime}),'action-figure.'+ext)}
    $('hg_figure_stl').onclick=()=>figureExport('stl','stl','model/stl');$('hg_figure_3mf').onclick=()=>figureExport('three_mf','3mf','model/3mf');
    $('hg_figure_insert').onclick=async()=>{const d=result?.action_figure_candidate;if(!d?.available||!active())return;await insertMeshData(d.glb,'glb','Qualified Action Figure',d.artifact_sha256,result.source_sha256);if(draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){draft.size_mm=d.reconstruction.longest_extent_mm;draft.reconstruction=d.reconstruction;renderForm();draw()}};
    $('hg_combined_export').onclick=()=>{const d=result?.combined_repair_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'combined-estimated-reconstruction.glb')};
    $('hg_removal_export').onclick=()=>{const d=result?.gap_removal_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'estimated-gap-repair.glb')};
    $('hg_feature_export').onclick=()=>{const d=result?.feature_completion_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'estimated-feature-completion.glb')};
    $('hg_gap_export').onclick=()=>{const d=result?.gap_completion_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'estimated-gap-completion.glb')};
    $('hg_joint_export').onclick=()=>{const d=result?.joint_surface_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'joint-surface-candidate.glb')};
    $('hg_detail_export').onclick=()=>{const d=result?.fine_feature_candidate;if(d?.glb&&active())download(new Blob([Uint8Array.from(atob(d.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'fine-feature-candidate.glb')};
    $('hg_export').onclick=()=>{if(result&&active())download(new Blob([Uint8Array.from(atob(result.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'generated-model.glb')};
    $('hg_insert').onclick=async()=>{if(!result||!active())return;const d=result;await insertMeshData(d.glb,'glb','Generated Photo Model',d.artifact_sha256,d.source_sha256);if(draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){const {glb,reference_candidate,fine_feature_candidate,joint_surface_candidate,gap_completion_candidate,feature_completion_candidate,gap_removal_candidate,combined_repair_candidate,action_figure_candidate,...receipt}=d;if(reference_candidate){const {glb:referenceBytes,...referenceReceipt}=reference_candidate;receipt.reference_candidate=referenceReceipt}if(fine_feature_candidate){const {glb:fineBytes,...fineReceipt}=fine_feature_candidate;receipt.fine_feature_candidate=fineReceipt}if(joint_surface_candidate){const {glb:jointBytes,...jointReceipt}=joint_surface_candidate;receipt.joint_surface_candidate=jointReceipt}if(gap_completion_candidate){const {glb:gapBytes,...gapReceipt}=gap_completion_candidate;receipt.gap_completion_candidate=gapReceipt}if(feature_completion_candidate){const {glb:featureBytes,...featureReceipt}=feature_completion_candidate;receipt.feature_completion_candidate=featureReceipt}if(gap_removal_candidate){const {glb:removalBytes,...removalReceipt}=gap_removal_candidate;receipt.gap_removal_candidate=removalReceipt}if(combined_repair_candidate){const {glb:combinedBytes,...combinedReceipt}=combined_repair_candidate;receipt.combined_repair_candidate=combinedReceipt}if(action_figure_candidate){const {glb:figureBytes,stl:stlBytes,three_mf:mfBytes,...figureReceipt}=action_figure_candidate;receipt.action_figure_candidate=figureReceipt}draft.reconstruction=receipt}};
}
function multiViewPanel(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,p=$('form');
    p.innerHTML='<h3>Multi-View Reconstruction</h3><p>Reconstruct one shared surface from overlapping views. For a person, keep the same pose and move the camera around the subject. No face or body retouching.</p>'+
        select('Source','mv_kind',[['photos','Multiple photographs'],['video','Video frames']],'photos')+
        '<div class="field" id="mv_photos_field"><label for="mv_photos">8–48 PNG/JPEG images · 48 MB total</label><input id="mv_photos" type="file" accept="image/png,image/jpeg" multiple></div>'+
        '<div class="field" id="mv_video_field" hidden><label for="mv_video">Video · 64 MB, up to 3 minutes</label><input id="mv_video" type="file" accept=".mp4,.mov,.avi,.mkv,.webm"></div>'+
        field('Sample frame count','mv_frames',32)+field('Start time (seconds)','mv_start',0)+field('End time (seconds, blank = end)','mv_end','')+
        '<p id="mv_engine">Checking local engine…</p><label><input type="checkbox" id="mv_accept"> Allow estimated 3D surface. Exact likeness, scale and unseen details are not guaranteed.</label>'+
        '<div class="actions"><button id="mv_human">Human Reconstruction</button><button id="mv_metric">Calibrated Capture (CPU)</button><button id="mv_inspect">Inspect Views</button><button id="mv_register" disabled>Check Camera Registration</button><button id="mv_run" class="primary" disabled>Reconstruct</button><button id="mv_close">Close</button></div><div id="mv_receipt" role="status"></div><div id="mv_review"></div><div id="mv_actions" class="actions" hidden><button id="mv_insert">Insert Mesh Body</button><button id="mv_export">Export GLB</button><button id="mv_report">Export Receipt</button></div>';
    const marker=$('mv_receipt');let serial=0,configured=false,busy=false,result=null,assessed=null;
    const active=()=>model===base&&$('mv_receipt')===marker&&!draft;
    const report=m=>{if(active())marker.textContent=m};
    function buttons(){if(!active())return;$('mv_inspect').disabled=busy;$('mv_register').disabled=busy||!configured;for(const check of $('mv_review').querySelectorAll('input'))check.disabled=busy;$('mv_run').disabled=busy||!configured||!$('mv_accept').checked;$('mv_close').disabled=busy;for(const id of ['mv_kind','mv_photos','mv_video','mv_frames','mv_start','mv_end','mv_accept'])$(id).disabled=busy}
    function clear(){serial++;result=null;assessed=null;$('mv_review').replaceChildren();$('mv_actions').hidden=true;report('');buttons()}
    function toggle(){const v=$('mv_kind').value==='video';$('mv_photos_field').hidden=v;$('mv_video_field').hidden=!v;for(const id of ['mv_frames','mv_start','mv_end'])$(id).closest('.field').hidden=!v;clear()}
    $('mv_kind').onchange=toggle;$('mv_photos').onchange=clear;$('mv_video').onchange=clear;$('mv_frames').onchange=clear;$('mv_start').onchange=clear;$('mv_end').onchange=clear;$('mv_accept').onchange=buttons;$('mv_close').onclick=()=>{serial++;renderForm();draw()};toggle();
    multiCall({operation:'status'}).then(d=>{if(active()){configured=d.configured;$('mv_engine').textContent=configured?'COLMAP executable detected. Dense CUDA support is tested during reconstruction.':'COLMAP not installed. View inspection still works; install CUDA-enabled COLMAP for reconstruction.';buttons()}}).catch(e=>{if(active())$('mv_engine').textContent=e.message});
    async function request(op){
        if(busy||!active())return;const id=++serial;busy=true;buttons();$('mv_actions').hidden=true;result=null;
        try{
            const kind=$('mv_kind').value,body={operation:op,source_kind:kind,allow_estimate:$('mv_accept').checked};
            if(op==='inspect')body.thumbnails=true;
            if((op==='reconstruct'||op==='register')&&assessed){body.selected_views=[...$('mv_review').querySelectorAll('input:checked')].map(x=>x.value);if(body.selected_views.length<8)throw Error('Retain at least eight assessed views')}
            if(kind==='photos'){const files=[...$('mv_photos').files];if(files.length<8||files.length>48||files.some(f=>f.size>10000000)||files.reduce((a,f)=>a+f.size,0)>48000000)throw Error('Select 8–48 images, max 10 MB each and 48 MB total');body.images=[];for(const f of files)body.images.push(await multiRead(f))}
            else{const file=$('mv_video').files[0];if(!file||file.size>64000000)throw Error('Choose a video under 64 MB');body.extension=file.name.split('.').at(-1).toLowerCase();body.frame_count=Number($('mv_frames').value);body.start_seconds=Number($('mv_start').value);if($('mv_end').value.trim()!=='')body.end_seconds=Number($('mv_end').value);body.video=await multiRead(file)}
            if(!active()||id!==serial)return;
            report(op==='inspect'?'Extracting and validating views…':op==='register'?'Checking sparse camera registration locally…':'Registering cameras and reconstructing dense surface locally…');
            const d=await multiCall(body);if(!active()||id!==serial)return;
            if(op==='inspect'){
                assessed=d;const review=$('mv_review');review.replaceChildren();
                for(const v of d.views){
                    const label=document.createElement('label');label.style.display='flex';label.style.alignItems='center';label.style.gap='8px';
                    const check=document.createElement('input');check.type='checkbox';check.checked=true;check.value=v.sha256;label.append(check);
                    if(v.thumbnail_jpeg){const img=document.createElement('img');img.src='data:image/jpeg;base64,'+v.thumbnail_jpeg;img.width=80;img.alt='View preview';label.append(img)}
                    const caption=document.createElement('span');caption.textContent=(v.seconds===undefined?v.name:v.seconds.toFixed(2)+' s')+' · '+(v.quality_flags||[]).join(', ')+' · sharpness '+Number(v.sharpness).toFixed(1)+' · '+(v.linked_views??0)+' feature links';label.append(caption);review.append(label);
                }
                const o=d.overlap;report(d.count+' distinct views; '+d.flagged_views+' flagged. '+(o?o.links.length+' tentative feature links; '+o.components.length+' connected groups; '+o.isolated_views+' isolated views. ':'')+d.recommendation);return
            }
            if(op==='register'){
                const registered=new Map(d.views.map(v=>[v.sha256,v]));
                for(const check of $('mv_review').querySelectorAll('input[type=checkbox]')){
                    const label=check.parentElement;label.querySelector('[data-registration]')?.remove();
                    const evidence=registered.get(check.value);if(!evidence)continue;
                    const tag=document.createElement('span');tag.dataset.registration='true';tag.textContent=evidence.registered?'Registered · '+evidence.triangulated_observations+' observations':'Not registered';label.append(tag);
                }
                report('Registered '+d.registered_views+' / '+d.count+' selected views ('+(100*d.registered_fraction).toFixed(1)+'%). '+d.triangulated_observations+' triangulated image observations. '+(d.max_optical_axis_separation_deg===null?'':'Maximum optical-axis separation '+d.max_optical_axis_separation_deg.toFixed(1)+'°. ')+(d.dense_ready?'Minimum registration threshold met.':'Capture more overlapping viewpoints before dense reconstruction.')+' Direction spread is not physical surface coverage.');return}
            result=d;report('Registered '+d.registered_views+' / '+d.views.length+' views. '+d.triangles.toLocaleString()+' triangles. '+(d.positive_volume?'Closed positive-volume mesh.':'Surface requires repair before printing.')+' Scale is not calibrated.');
            $('mv_actions').hidden=false;$('mv_insert').disabled=!d.native_import;
            if(!d.native_import)marker.textContent+=' Exceeds native mesh import limits; export GLB.';
        }catch(e){if(active()&&id===serial)report(e.message)}
        finally{busy=false;buttons()}
    }
    $('mv_metric').onclick=()=>{if(!busy)metricCapturePanel()};
    $('mv_human').onclick=()=>{if(!busy)humanGeneratePanel()};
    $('mv_inspect').onclick=()=>request('inspect');$('mv_register').onclick=()=>request('register');$('mv_run').onclick=()=>request('reconstruct');
    $('mv_export').onclick=()=>{if(result&&active())download(new Blob([Uint8Array.from(atob(result.glb),c=>c.charCodeAt(0))],{type:'model/gltf-binary'}),'multi-view.glb')};
    $('mv_report').onclick=()=>{if(result&&active()){const {glb,...receipt}=result;download(new Blob([JSON.stringify(receipt,null,2)],{type:'application/json'}),'multi-view-receipt.json')}};
    $('mv_insert').onclick=async()=>{if(!result?.native_import||!active())return;const d=result;await insertMeshData(d.glb,'glb','Multi-View Mesh',d.artifact_sha256,d.source_sha256);if(draft?.type==='mesh_body'&&draft.source_sha256===d.artifact_sha256){const {glb,...receipt}=d;draft.reconstruction=receipt}};
}
renderForm();draw();

/* Native surface document tools. Coordinate inputs use the active document units. */
function startNativeSurface(type,label){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(model.features.some(f=>!f.suppressed&&!f.type.startsWith('surface_'))){status('Start a new surface document first',true);return}
    const points=[[0,0,0],[25.4,0,0]],defaults={
        surface_patch:{points:[[0,0,0],[25.4,0,0],[25.4,25.4,0],[0,25.4,0]]},
        surface_extrude:{points,direction:[0,0,25.4]},
        surface_revolve:{points:[[12.7,0,0],[25.4,0,0]],axis_origin:[0,0,0],axis_direction:[0,0,1],angle:90},
        surface_sweep:{points,path:[[0,0,0],[0,0,25.4]]},
        surface_loft:{sections:[points,[[0,0,25.4],[38.1,0,25.4]]],ruled:true},
        surface_trim:{source:'',margins:[2.54,2.54,2.54,2.54]},
        surface_extend:{source:'',margins:[2.54,2.54,2.54,2.54]},
        surface_stitch:{sources:[],tolerance:1e-5,make_solid:false},
        surface_thicken:{source:'',thickness:2.54}
    };
    draft={id:uid(),type,name:label+' '+(model.features.filter(f=>f.type===type).length+1),...defaults[type]};
    mode='model';renderForm();draw();
}
const surfaceRender=renderForm;
renderForm=function(){
    const f=draft;
    if(!f?.type.startsWith('surface_')){surfaceRender();return}
    const host=$('form'),index=model.features.findIndex(x=>x.id===f.id);
    const earlier=model.features.slice(0,index<0?model.features.length:index).filter(x=>!x.suppressed&&x.type.startsWith('surface_'));
    const choices=[['','Select source'],...earlier.map(x=>[x.id,x.name])];
    const asUnits=v=>Array.isArray(v)?v.map(asUnits):displayLength(v);
    const jsonField=(key,label,units=true)=>field(label+(units?' ('+lengthUnit()+')':''),'surf_'+key,JSON.stringify(units?asUnits(f[key]):f[key]),'text');
    const lenKeys=[],rawKeys=[];
    let html='<h3>'+escape(f.name)+'</h3><p>Native surfaces have area but no solid volume until explicitly closed or thickened.</p>';
    for(const key of ['points','direction','path','sections','axis_origin','margins'])if(f[key]!=null){lenKeys.push(key);html+=jsonField(key,key.replaceAll('_',' '))}
    if(f.axis_direction){rawKeys.push('axis_direction');html+=jsonField('axis_direction','Axis direction (unitless)',false)+field('Angle (degrees)','surf_angle',f.angle)}
    if('source' in f)html+=select('Source surface','surf_source',choices,f.source);
    if(f.type==='surface_stitch'){
        html+='<p>Select surfaces to stitch:</p>'+earlier.map(x=>'<label><input type="checkbox" data-stitch-source="'+escape(x.id)+'" '+(f.sources.includes(x.id)?'checked':'')+'> '+escape(x.name)+'</label>').join('')+field('Sewing tolerance (mm)','surf_tolerance',f.tolerance)+ '<label><input type="checkbox" id="surf_make_solid" '+(f.make_solid?'checked':'')+'> Convert closed shell to solid</label>';
    }
    if(f.type==='surface_thicken')html+=jsonField('thickness','Signed thickness');
    if(f.type==='surface_loft')html+='<label><input type="checkbox" id="surf_ruled" '+(f.ruled?'checked':'')+'> Ruled loft</label>';
    host.innerHTML=html+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
    const parse=v=>Array.isArray(v)?v.map(parse):(()=>{const d=parseLength(v);if(!Number.isFinite(d))throw Error('Invalid length');return d})();
    $('apply').onclick=()=>{try{
        const next=copy(f);
        for(const key of lenKeys)next[key]=parse(JSON.parse($('surf_'+key).value));
        for(const key of rawKeys)next[key]=JSON.parse($('surf_'+key).value);
        if($('surf_angle'))next.angle=Number($('surf_angle').value);
        if($('surf_source'))next.source=$('surf_source').value;
        if(f.type==='surface_stitch'){next.sources=[...host.querySelectorAll('[data-stitch-source]:checked')].map(x=>x.dataset.stitchSource);next.tolerance=Number($('surf_tolerance').value);next.make_solid=$('surf_make_solid').checked}
        if(f.type==='surface_thicken')next.thickness=parse(JSON.parse($('surf_thickness').value));
        if(f.type==='surface_loft')next.ruled=$('surf_ruled').checked;
        apply(next);
    }catch(e){status(e.message,true)}};
    $('cancel').onclick=cancel;
};
async function inspectNativeGeometry(){
    if(draft){status('Finish or cancel the active command first',true);return}
    const base=model,rev=requestId,host=$('form');
    host.innerHTML='<h3>Inspect Geometry</h3><div class="actions"><button id="inspect_spatial_distance">Point distance</button><button id="inspect_spatial_angle">Three-point angle</button></div><p id="native_inspection_result">Measuring native geometry…</p><button id="back">Back</button>';
    $('inspect_spatial_distance').onclick=()=>window.ezcadStartSpatialInspect('distance');
    $('inspect_spatial_angle').onclick=()=>window.ezcadStartSpatialInspect('angle');
    $('back').onclick=renderForm;const result=$('native_inspection_result');
    try{
        const response=await fetch('/api/inspect-native',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:base})});
        const data=await response.json();if(!response.ok)throw Error(data.error);
        if(model!==base||requestId!==rev||!result.isConnected)return;
        const n=(v,power=1)=>Number((v/lengthScale()**power).toPrecision(8))+' '+lengthUnit()+(power===2?'²':power===3?'³':'');
        result.textContent=(data.valid?'Valid':'Invalid')+' B-rep · '+data.solid_count+' solids · '+data.face_count+' faces · '+data.edge_count+' edges. Volume '+n(data.volume,3)+' · area '+n(data.area,2);
        const details=document.createElement('pre');details.style.whiteSpace='pre-wrap';
        details.textContent=['Bounds: '+data.bounds.map(v=>n(v)).join(' × '),...data.bodies.map(b=>'Body '+b.body+': '+n(b.volume,3)),...data.pairs.map(p=>'Bodies '+p.a+' / '+p.b+': '+p.status+' · distance '+n(p.distance)+' · overlap '+n(p.overlap,3)),...data.edge_lengths.map(e=>'Edge '+e.edge+' '+e.kind+': '+n(e.length)),...data.face_areas.map(f=>'Face '+f.face+' '+f.kind+': '+n(f.area,2))].join('\n');
        result.after(details);
    }catch(e){if(result.isConnected)result.textContent=e.message}
}
renderForm();draw();


/* Native parametric reliability controls. */
const relationReports=new WeakMap();
let relationPick=null;
function earlierFeatures(f){const i=model.features.findIndex(x=>x.id===f.id);return model.features.slice(0,i<0?model.features.length:i).filter(x=>!x.suppressed)}
function startOffsetDatum(){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(model.features.some(f=>!f.suppressed&&['component','mesh_body','sheet_face','faceted_brep'].includes(f.type))){status('Offset planes currently support native solid part documents',true);return}
    draft={id:uid(),type:'datum_plane',name:'Offset Plane '+(model.features.filter(f=>f.type==='datum_plane').length+1),plane:'XY',offset:25.4,datum_ref:''};
    mode='model';renderForm();draw();
}
const reliabilityRender=renderForm;
renderForm=function(){
    if(draft?.type==='datum_plane'){
        const f=draft,parents=earlierFeatures(f).filter(x=>x.type==='datum_plane');
        $('form').innerHTML='<h3>'+escape(f.name)+'</h3>'+select('Origin plane','datum_origin',[['XY','XY'],['XZ','XZ'],['YZ','YZ']],f.plane)+
          select('Reference plane','datum_parent',[['','Origin plane'],...parents.map(x=>[x.id,x.name])],f.datum_ref||'')+
          field('Signed offset','f_offset',f.offset)+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
        $('apply').onclick=()=>{f.plane=$('datum_origin').value;f.datum_ref=$('datum_parent').value;f.offset=readNumeric('f_offset');apply(copy(f))};
        $('cancel').onclick=cancel;
        return;
    }
    reliabilityRender();
    const f=draft;if(!f)return;
    const earlier=earlierFeatures(f),host=$('form');
    if(f.type==='sketch'&&f.kind){
        const planes=earlier.filter(x=>x.type==='datum_plane'),sources=earlier.filter(x=>x.type==='sketch'&&x.kind===f.kind&&['rectangle','circle'].includes(f.kind));
        if(planes.length||sources.length){
            host.insertAdjacentHTML('beforeend','<h3>Associative references</h3>'+
                select('Construction plane','assoc_datum',[['','Origin plane'],...planes.map(x=>[x.id,x.name])],f.datum_ref||'')+
                select('Project parallel profile','assoc_profile',[['','Independent profile'],...sources.map(x=>[x.id,x.name])],f.profile_ref||'')+
                '<p>Projection links the full rectangle or circle. Edit its source to change the dimensions. Offset is relative to the selected construction plane.</p>');
            $('assoc_datum').onchange=()=>{formValues();f.datum_ref=$('assoc_datum').value;const p=mesh.datums?.find(x=>x.id===f.datum_ref);if(p){f.plane=p.plane;if($('f_plane'))$('f_plane').value=p.plane}draw()};
            $('assoc_profile').onchange=()=>{formValues();f.profile_ref=$('assoc_profile').value;const s=mesh.sketch_frames?.[f.profile_ref];if(s){for(const k of ['x','y','w','h','r'])if(s[k]!=null){f[k]=s[k];if($('f_'+k))$('f_'+k).value=displayLength(s[k])}}draw()};
        }
    }
    if(['extrude','revolve','sweep','loft','hole','linear_pattern','circular_pattern','mirror'].includes(f.type)){
        const sources=earlier.filter(x=>['extrude','revolve','sweep','loft','gear','sheet_metal'].includes(x.type)&&(x.operation||'join')==='join');
        if(sources.length){
            host.insertAdjacentHTML('beforeend',select('Cut body target','cut_target',[['','Default / inherited target'],...sources.map(x=>[x.id,x.name])],f.body_target||'')+'<p>Optional for cuts: resolve the target from its additive feature. Ambiguous targets are rejected.</p>');
            $('cut_target').onchange=()=>{formValues();f.body_target=$('cut_target').value};
        }
    }
    if(!$('rel_type'))return;
    for(const [value,label] of [['distance_x','Vertex X Distance'],['distance_y','Vertex Y Distance'],['midpoint','Vertex at Edge Midpoint']]){
        const option=document.createElement('option');option.value=value;option.textContent=label;$('rel_type').append(option);
    }
    const type=$('rel_type'),oldToggle=type.onchange,oldAdd=$('rel_add').onclick;
    function updateRelationFields(){
        oldToggle?.();const t=type.value;
        if(['distance_x','distance_y','midpoint'].includes(t))$('rel_j').closest('.field').hidden=false;
        if(['distance_x','distance_y'].includes(t))$('rel_length').closest('.field').hidden=false;
    }
    type.onchange=updateRelationFields;
    $('rel_add').onclick=()=>{
        const t=type.value;if(!['distance_x','distance_y','midpoint'].includes(t)){oldAdd();return}
        const r={type:t,i:Number($('rel_i').value),j:Number($('rel_j').value)};
        if(t!=='midpoint'){r.value=readNumeric('rel_length');if(!Number.isFinite(r.value)){status('Enter a signed vertex distance',true);return}}
        solveDraftRelations(f,[...(f.constraints||[]),r]);
    };
    $('rel_add').insertAdjacentHTML('beforebegin','<div class="actions"><button id="pick_rel_i">Pick first</button><button id="pick_rel_j">Pick second</button><button id="check_dof">Analyze constraints</button></div><p id="dof_report"></p>');
    const report=relationReports.get(f);
    $('dof_report').textContent=report?report.degrees_of_freedom+' local degrees of freedom · rank '+report.rank+' · '+report.residual_count+' residuals (last solve)':'Degrees of freedom not yet analyzed';
    $('check_dof').onclick=()=>solveDraftRelations(f,f.constraints||[]);
    for(const key of ['i','j'])$('pick_rel_'+key).onclick=()=>{relationPick={f,key};status('Click a sketch edge or vertex for the relation');draw()};
};
window.addEventListener('pointerdown',e=>{
    if(!relationPick||e.target!==c||e.button!==0||mode!=='sketch')return;
    const {f,key}=relationPick;if(draft!==f){relationPick=null;return}
    const t=$('rel_type')?.value;
    const vertex=t==='fixed'||['distance_x','distance_y'].includes(t)||(t==='midpoint'&&key==='i');
    const [x,y]=loc(e);let best=-1,dist=14;
    for(let i=0;i<f.points.length;i++){
        const a=sketchProject(f.points[i]),b=sketchProject(f.points[(i+1)%f.points.length]);
        const dx=b[0]-a[0],dy=b[1]-a[1],u=vertex?0:Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/Math.max(1e-12,dx*dx+dy*dy)));
        const v=Math.hypot(x-a[0]-u*dx,y-a[1]-u*dy);if(v<dist){best=i;dist=v}
    }
    e.preventDefault();e.stopImmediatePropagation();
    if(best<0){status('Pick closer to a sketch edge or vertex',true);return}
    $('rel_'+key).value=String(best);relationPick=null;draw();status('Relation geometry selected');
},true);
const reliabilityDrawSketch=drawSketch;
drawSketch=function(){
    reliabilityDrawSketch();
    if(draft?.kind!=='polygon'||!$('rel_i'))return;
    const pts=draft.points||[];
    for(const key of ['i','j']){
        if(key==='j'&&$('rel_j').closest('.field').hidden)continue;
        const i=Number($('rel_'+key).value);if(!pts[i])continue;
        const a=sketchProject(pts[i]),b=sketchProject(pts[(i+1)%pts.length]);
        line(a,b,key==='i'?'#bcf36b':'#f3bf73',3);
    }
};
const reliabilityDraw=draw;
draw=function(){
    reliabilityDraw();
    if(mode!=='model')return;
    for(const d of mesh.datums||[]){
        const f=model.features.find(x=>x.id===d.id);
        if(!f||f.suppressed||f.datum_visible===false||(!f.datum_visible&&d.id!==selected))continue;
        const radius=Math.max(25.4,...(mesh.properties?.bounds||[50.8]))*.6;
        const world=(u,v)=>d.origin.map((o,i)=>o+radius*(u*d.x_dir[i]+v*d.y_dir[i]));
        const ps=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([u,v])=>project(world(u,v)));
        const active=d.id===selected;
        ctx.save();ctx.beginPath();ps.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.closePath();
        ctx.fillStyle=active?'#f3bf7322':'#c5a0ff18';ctx.fill();ctx.strokeStyle=active?'#f3bf73':'#c5a0ff';ctx.setLineDash([5,4]);ctx.stroke();
        const p=project(d.origin);ctx.fillStyle=ctx.strokeStyle;ctx.font='12px Segoe UI';ctx.fillText(f.name||'Work plane',p[0]+8,p[1]-8);ctx.restore();
    }
};
renderForm();draw();

/* Project actual native solid edges onto the active sketch plane. */
let projectionPicker=null,projectionPicking=false;
const projectionUi=renderForm;
renderForm=function(){
    projectionUi();
    const f=draft;if(f?.type!=='sketch'||!f.kind)return;
    const host=$('form');
    host.insertAdjacentHTML('beforeend','<h3>Project Geometry</h3><p>Link real solid edges to this sketch. Projected lines and circles remain associative where their source identity survives.</p>'+
        '<button id="project_geometry">Select source edges</button><div id="projection_panel"></div>'+
        '<label><input type="checkbox" id="projection_profile" '+(f.projection_profile?'checked':'')+'> Use closed projected loop as profile</label>'+
        '<p id="projection_count"></p><button id="projection_break">Break Link (keep profile)</button><button id="projection_clear">Clear projected geometry</button>');
    $('projection_count').textContent=(f.projected_edges?.length||0)+' linked edges';
    function refreshLinkedFields(){for(const key of ['points','x','y','w','h','r']){const el=$('f_'+key);if(el){el.disabled=!!f.projection_profile;el.setCustomValidity('')}}$('projection_break').disabled=!f.projection_profile||!f.projected_edges?.length;}
    $('projection_profile').onchange=()=>{f.projection_profile=$('projection_profile').checked;points=[];refreshLinkedFields();draw()};
    refreshLinkedFields();
    $('projection_break').disabled=!f.projection_profile||!f.projected_edges?.length;
    $('projection_break').onclick=async()=>{
        const base=model,revision=requestId,button=$('projection_break');
        formValues();const next=copy(base),candidate=copy(f),i=next.features.findIndex(x=>x.id===f.id);
        if(i<0)next.features.push(candidate);else next.features[i]=candidate;
        button.disabled=true;
        try{
            // Validate the exact live draft against the kernel before unlinking.
            const result=await build(next);
            if(draft!==f||model!==base||requestId!==revision)return;
            const frame=result.sketch_frames?.[f.id];
            if(!frame||!result.projected_geometry?.[f.id]?.length)throw Error('No resolved projected profile');
            if(f.kind==='polygon')f.points=copy(frame.points);
            else if(f.kind==='circle'){f.x=frame.x;f.y=frame.y;f.r=frame.r}
            else throw Error('Break Link supports a closed polygon or circle');
            delete f.projected_edges;delete f.projection_source;delete f.projection_profile;
            projectionPicker=null;projectionPicking=false;points=[];
            renderForm();draw();status('Link broken in draft; Apply to keep the independent profile');
        }catch(e){if(draft===f)status(e.message,true)}
        finally{if(draft===f&&button.isConnected)button.disabled=false}
    };
    $('projection_clear').onclick=()=>{delete f.projected_edges;delete f.projection_source;delete f.projection_profile;projectionPicker=null;projectionPicking=false;renderForm();draw()};
    $('project_geometry').onclick=async()=>{
        const base=model,serial=requestId,button=$('project_geometry');
        button.disabled=true;
        try{
            let data=mesh;
            if(model.features.some(x=>x.id===f.id)){
                const response=await fetch('/api/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:base,before_feature:f.id})});
                data=await response.json();if(!response.ok)throw Error(data.error);
            }
            if(draft!==f||model!==base||requestId!==serial)return;
            if(!data.projection_source||data.hybrid||!data.edge_refs?.length)throw Error('No preceding native solid is available');
            if(f.projection_source&&f.projection_source!==data.projection_source&&f.projected_edges?.length)throw Error('Clear prior projected geometry before selecting a new source');
            projectionPicker={draft:f,model:base,data};projectionPicking=true;
            showProjectionChoices();
            draw();
        }catch(e){if(draft===f)status(e.message,true)}
        finally{if(draft===f)button.disabled=false}
    };
    if(projectionPicker?.draft===f&&projectionPicker.model===model)showProjectionChoices();
};
function sketchLocal(world,f){
    const d=mesh.datums?.find(x=>x.id===f.datum_ref);
    const input=projectionPicker?.draft===f?projectionPicker.data:mesh;
    const face=f.face_source?input.face_meshes?.find(x=>same(x.ref,f.sketch_face))?.plane_frame:null;
    const frame=d||face||(f.face_source?mesh.sketch_frames?.[f.id]:null);
    if(frame?.origin&&frame.x_dir&&frame.y_dir){
        const delta=world.map((v,i)=>v-frame.origin[i]);
        const dot=a=>a.reduce((sum,v,i)=>sum+v*delta[i],0);
        return [dot(frame.x_dir),dot(frame.y_dir)];
    }
    const plane=f.plane||'XY';
    return plane==='XZ'?[world[0],world[2]]:plane==='YZ'?[world[1],world[2]]:[world[0],world[1]];
}
function showProjectionChoices(){
    const f=draft,data=projectionPicker.data;
    const choices=data.edge_refs.map((r,i)=>[String(i),r.kind+' · '+(i+1)+' · center '+r.center.map(v=>Number(displayLength(v).toFixed(3))).join(', ')])
        .filter(([i])=>['LINE','CIRCLE'].includes(data.edge_refs[Number(i)].kind));
    const host=$('projection_panel');
    host.innerHTML=select('Source edge ('+lengthUnit()+')','projection_edge',choices,choices[0]?.[0]||'')+
      '<button id="projection_add">Add selected edge</button><button id="projection_pick">'+(projectionPicking?'Finish picking':'Pick on sketch')+'</button>'+
      '<button id="projection_remove">Remove selected link</button><p>Click the projected outline or choose an exact source edge from the list. Overlapping edges require explicit selection.</p>';
    $('projection_pick').onclick=()=>{projectionPicking=!projectionPicking;$('projection_pick').textContent=projectionPicking?'Finish picking':'Pick on sketch';draw()};
    $('projection_remove').onclick=()=>{const r=data.edge_refs[Number($('projection_edge').value)];f.projected_edges=(f.projected_edges||[]).filter(x=>!same(x,r));if(!f.projected_edges.length){delete f.projection_source;delete f.projection_profile;$('projection_profile').checked=false;$('projection_profile').onchange()}$('projection_count').textContent=f.projected_edges.length+' linked edges';$('projection_break').disabled=!f.projection_profile;draw()};
    $('projection_edge').onchange=draw;
    $('projection_add').disabled=!choices.length;
    $('projection_add').onclick=()=>{
        const r=data.edge_refs[Number($('projection_edge').value)];if(!r)return;
        f.projection_source=data.projection_source;f.projected_edges=f.projected_edges||[];
        if(!f.projected_edges.some(x=>same(x,r)))f.projected_edges.push(copy(r));
        $('projection_count').textContent=f.projected_edges.length+' linked edges';$('projection_break').disabled=!f.projection_profile;draw();
    };
}
function projectedPickCandidates(data,f,x,y){
    const candidates=[];
    for(const [i,path] of data.edges.entries()){
        if(!['LINE','CIRCLE'].includes(data.edge_refs[i]?.kind))continue;
        const ps=path.map(v=>sketchProject(sketchLocal(v,f)));
        let best=Infinity;
        for(let j=1;j<ps.length;j++){
            const a=ps[j-1],b=ps[j],dx=b[0]-a[0],dy=b[1]-a[1];
            const u=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/Math.max(dx*dx+dy*dy,1e-12)));
            best=Math.min(best,Math.hypot(x-a[0]-u*dx,y-a[1]-u*dy));
        }
        if(best<=10)candidates.push({i,distance:best});
    }
    return candidates.sort((a,b)=>a.distance-b.distance);
}
window.addEventListener('pointerdown',e=>{
    if(!projectionPicking||e.target!==c||e.button!==0||keyMode||mode!=='sketch'||projectionPicker?.draft!==draft||projectionPicker.model!==model)return;
    e.preventDefault();e.stopImmediatePropagation();
    const candidates=projectedPickCandidates(projectionPicker.data,draft,...loc(e));
    if(!candidates.length){status('No projected edge at that location',true);return}
    const first=candidates[0];
    if(candidates.some(x=>x.i!==first.i&&x.distance-first.distance<2)){
        status('Overlapping projected edges: choose the exact source from the edge list',true);return;
    }
    $('projection_edge').value=String(first.i);$('projection_add').click();
    status('Projected edge linked');
},true);
const projectionDraw=drawSketch;
drawSketch=function(){
    projectionDraw();
    const f=draft;if(f?.type!=='sketch')return;
    const saved=f.projected_edges?.length&&projectionPicker?.draft!==f?(mesh.projected_geometry?.[f.id]||[]):[];
    ctx.save();ctx.setLineDash([5,3]);
    for(const curve of saved){
        let ps=curve.points;
        if(!ps)ps=Array.from({length:65},(_,i)=>{const a=i*Math.PI/32;return curve.center.map((v,j)=>v+Math.cos(a)*curve.u[j]+Math.sin(a)*curve.v[j])});
        ps=ps.map(sketchProject);for(let i=1;i<ps.length;i++)line(ps[i-1],ps[i],'#c5a0ff',2);
    }
    if(projectionPicker?.draft===f&&projectionPicker.model===model){
        const data=projectionPicker.data,selected=Number($('projection_edge')?.value??-1);
        for(let i=0;i<data.edges.length;i++){
            if(!projectionPicking&&i!==selected&&!f.projected_edges?.some(r=>same(r,data.edge_refs[i])))continue;
            if(!['LINE','CIRCLE'].includes(data.edge_refs[i]?.kind))continue;
            const ps=data.edges[i].map(v=>sketchProject(sketchLocal(v,f)));
            const linked=f.projected_edges?.some(r=>same(r,data.edge_refs[i]));
            for(let j=1;j<ps.length;j++)line(ps[j-1],ps[j],linked?'#c5a0ff':i===selected?'#f3bf73':'#71808a',linked?2:1);
        }
    }
    ctx.restore();
};
renderForm();draw();

/* Linked profile geometry cannot be independently dragged or drawn over. */
window.addEventListener('pointerdown',e=>{
    if(e.target===c&&e.button===0&&!keyMode&&mode==='sketch'&&draft?.projection_profile&&
       !(projectionPicking&&projectionPicker?.draft===draft&&projectionPicker.model===model)){
        e.preventDefault();e.stopImmediatePropagation();
        status('Projected profile is driven by its source; Break Link to edit independently');
    }
},true);

/* Reusable construction frames and independent native body operations. */
function startConstruction(type){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(mesh.hybrid||model.features.some(f=>!f.suppressed&&['component','sheet_face','sheet_metal','faceted_brep','mesh_body'].includes(f.type))){
        status('Command requires a native part document',true);return
    }
    const defaults={datum_point:{position:[0,0,0],datum_ref:''},datum_axis:{start:[0,0,0],end:[0,0,25.4],start_ref:'',end_ref:''},body_boolean:{target:'',tool:'',operation:'union'}};
    if(type==='body_boolean'&&Number(mesh.properties?.solids||0)<2){status('Create at least two independent bodies first',true);return}
    draft={id:uid(),type,name:({datum_point:'Point',datum_axis:'Axis',body_boolean:'Combine'})[type]+' '+(model.features.filter(x=>x.type===type).length+1),...defaults[type]};
    mode='model';renderForm();draw();
}
const constructionRender=renderForm;
renderForm=function(){
    const f=draft;
    if(f&&['datum_point','datum_axis','body_boolean'].includes(f.type)){
        const earlier=earlierFeatures(f),host=$('form'),pts=earlier.filter(x=>x.type==='datum_point'),planes=earlier.filter(x=>x.type==='datum_plane');
        const coords=(key,values)=>['x','y','z'].map((a,i)=>field(key+' '+a.toUpperCase(),'f_'+key+i,displayLength(values[i]))).join('');
        function xyz(key){return [0,1,2].map(i=>{const v=parseLength($('f_'+key+i).value);if(!Number.isFinite(v))throw Error('Invalid '+key+' coordinate');return v})}
        let html='<h3>'+escape(f.name)+'</h3>';
        if(f.type==='datum_point')html+=select('Reference plane','point_plane',[['','World'],...planes.map(x=>[x.id,x.name])],f.datum_ref||'')+coords('position',f.position)+'<p>Coordinates in '+lengthUnit()+'.</p>';
        if(f.type==='datum_axis')html+=select('Start point','axis_start',[['','Enter coordinates'],...pts.map(x=>[x.id,x.name])],f.start_ref||'')+coords('start',f.start)+select('End point','axis_end',[['','Enter coordinates'],...pts.map(x=>[x.id,x.name])],f.end_ref||'')+coords('end',f.end)+'<p>Coordinates in '+lengthUnit()+'. Linked points take precedence.</p>';
        if(f.type==='body_boolean'){
            const bodies=earlier.filter(x=>['extrude','revolve','sweep','loft','gear','body_boolean'].includes(x.type)&&['join','new_body','union','intersection','cut'].includes(x.operation||'join')&&(x.type==='body_boolean'||x.operation!=='cut'));
            const choices=[['','Select body feature'],...bodies.map(x=>[x.id,x.name])];
            html+=select('Target body','boolean_target',choices,f.target)+select('Tool body','boolean_tool',choices,f.tool)+select('Operation','boolean_operation',[['union','Join'],['cut','Cut'],['intersection','Intersect']],f.operation)+'<p>Both operands are consumed into the result. Choose bodies created independently; other bodies are preserved.</p>';
        }
        host.innerHTML=html+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
        $('apply').onclick=()=>{try{
            if(f.type==='datum_point'){f.position=xyz('position');f.datum_ref=$('point_plane').value}
            if(f.type==='datum_axis'){f.start=xyz('start');f.end=xyz('end');f.start_ref=$('axis_start').value;f.end_ref=$('axis_end').value}
            if(f.type==='body_boolean'){f.target=$('boolean_target').value;f.tool=$('boolean_tool').value;f.operation=$('boolean_operation').value}
            apply(copy(f));
        }catch(e){status(e.message,true)}};
        $('cancel').onclick=cancel;return;
    }
    constructionRender();
    if(!f)return;
    const host=$('form');
    if(f.type==='datum_plane'){
        const earlier=earlierFeatures(f);
        host.insertAdjacentHTML('beforeend',field('Local X tilt (degrees)','datum_tilt_x',f.tilt_x||0)+field('Local Y tilt (degrees)','datum_tilt_y',f.tilt_y||0)+select('Plane origin point','datum_point_ref',[['','Default origin'],...earlier.filter(x=>x.type==='datum_point').map(x=>[x.id,x.name])],f.point_ref||'')+select('Normal axis','datum_axis_ref',[['','Default normal'],...earlier.filter(x=>x.type==='datum_axis').map(x=>[x.id,x.name])],f.axis_ref||''));
        const old=$('apply').onclick;$('apply').onclick=()=>{
            f.tilt_x=readNumeric('datum_tilt_x');f.tilt_y=readNumeric('datum_tilt_y');
            if(!Number.isFinite(f.tilt_x)||!Number.isFinite(f.tilt_y)){status('Invalid tilt angle',true);return}
            f.point_ref=$('datum_point_ref').value;f.axis_ref=$('datum_axis_ref').value;old();
        };
    }
    if(f.type==='sketch_setup'){
        const choices=(mesh.datums||[]).map(x=>[x.id,model.features.find(f=>f.id===x.id)?.name||x.id]);
        if(choices.length){
            host.insertAdjacentHTML('beforeend',select('Construction plane','setup_datum',choices,choices[0][0])+'<button id="setup_on_datum">Sketch on construction plane</button>');
            $('setup_on_datum').onclick=()=>{const id=$('setup_datum').value,d=mesh.datums.find(x=>x.id===id);chooseSketchPlane(d.plane);draft.datum_ref=id;renderForm();draw()};
        }
        if(mesh.projection_source&&mesh.face_meshes?.some(x=>x.ref.kind==='PLANE')){
            host.insertAdjacentHTML('beforeend','<button id="setup_on_face">Select planar face in viewport</button>');
            $('setup_on_face').onclick=()=>{faceSketchPick=f;status('Click a visible planar face')};
        }
    }
    if(f.type==='sketch'&&f.kind&&f.face_source){
        host.insertAdjacentHTML('beforeend','<p>Sketch plane is linked to the selected native face.</p>');
        if($('f_plane'))$('f_plane').disabled=true;
        if($('assoc_datum'))$('assoc_datum').disabled=true;
        if($('assoc_profile'))$('assoc_profile').disabled=true;
    }
};
let faceSketchPick=null;
window.addEventListener('click',e=>{
    if(e.target!==c||e.button!==0||!draft||draft!==faceSketchPick||draft.type!=='sketch_setup')return;
    e.preventDefault();e.stopImmediatePropagation();
    const face=frontFace(...loc(e),mesh).hit;
    if(face?.ref.kind!=='PLANE'){status('Pick a visible planar face',true);return}
    const source=mesh.projection_source;faceSketchPick=null;
    chooseSketchPlane('XY');draft.face_source=source;draft.sketch_face=copy(face.ref);renderForm();draw();
},true);
const constructionDraw=draw;
draw=function(){
    constructionDraw();
    if(mode!=='model')return;
    const item=mesh.construction?.find(x=>x.id===selected);
    if(item?.kind==='point'){const p=project(item.position);line([p[0]-6,p[1]],[p[0]+6,p[1]],'#f3bf73',2);line([p[0],p[1]-6],[p[0],p[1]+6],'#f3bf73',2)}
    if(item?.kind==='axis'){const scale=Math.max(25.4,...(mesh.properties?.bounds||[]));const p=sign=>project(item.origin.map((x,i)=>x+sign*scale*item.direction[i]));line(p(-1),p(1),'#f3bf73',2)}
};
renderForm();draw();

/* Native split and face movement. Preview is transient, never a model commit. */
const faceOps=['split_body','press_pull','offset_face'];
const extendedPreviewOps=['linear_pattern','circular_pattern','sweep','loft','path'];
const nativePreviewOps=[...faceOps,...extendedPreviewOps];
let nativePreview=null,previewEpoch=0,previewTimer=null,constructionSnap=true;
let nativePreviewBusy=false,nativePreviewWaiting=null;
// Shared single-flight broker. Inline tools in #76 can submit their debounced
// build/receipt job here without owning another kernel queue. Each job must
// still validate its command, revision and form snapshot before and after build.
async function enqueueNativePreviewWork(run,onQueued){
    if(nativePreviewBusy){nativePreviewWaiting=run;onQueued?.();return}
    nativePreviewBusy=true;
    try{await run()}
    finally{
        nativePreviewBusy=false;const waiting=nativePreviewWaiting;nativePreviewWaiting=null;
        if(waiting)void enqueueNativePreviewWork(waiting);
    }
}
window.ezcadFeaturePreviewQueue=Object.freeze({
    submit:enqueueNativePreviewWork,
    cancelPending:()=>{nativePreviewWaiting=null}
});
function startNativeFaceOperation(type){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(mesh.hybrid||mesh.sheet||mesh.properties?.solids!==1||model.features.some(x=>!x.suppressed&&x.type==='component')){
        status('This command requires a single native part solid',true);return
    }
    draft={id:uid(),type,name:({'split_body':'Split Body','press_pull':'Press Pull','offset_face':'Offset Face'})[type]+' '+(model.features.filter(f=>f.type===type).length+1),
      plane:'XY',datum_ref:'',offset:0,distance:5};
    mode='model';renderForm();draw();
}
function readFaceDraft(f){
    if(f.type==='split_body'){
        f.plane=$('split_origin').value;f.datum_ref=$('split_datum').value;f.offset=readNumeric('f_offset');
        if(!Number.isFinite(f.offset))throw Error('Invalid split offset');
    }else{
        f.distance=readNumeric('f_distance');
        if(!Number.isFinite(f.distance)||!f.distance)throw Error('Enter a nonzero face offset');
        if(!f.face_ref)throw Error('Select a planar face');
    }
    return copy(f);
}
// Bind preview receipts to the current command, revision, and exact form state.
// The same predicate is available to the shared extrusion/revolution controller.
function featurePreviewReceiptIsCurrent(f,base,revision,snapshot){
    return draft===f&&model===base&&requestId===revision&&!pendingDocumentCommit&&
        featureEditSnapshot(f)===snapshot;
}
function requestNativePreview(){
    clearTimeout(previewTimer);nativePreviewWaiting=null;nativePreview=null;const serial=++previewEpoch;
    const f=draft,base=model,rev=requestId,note=$('native_preview_note');
    if(!f||!nativePreviewOps.includes(f.type)||!$('live_native_preview')?.checked||!note||pendingDocumentCommit){
        if(note)note.textContent='';draw();return;
    }
    const requestedAt=performance.now();
    note.textContent='Preview pending';draw();
    const run=async()=>{
        if(draft!==f||model!==base||requestId!==rev||serial!==previewEpoch||pendingDocumentCommit)return;
        let snapshot=null;
        const current=()=>serial===previewEpoch&&$('native_preview_note')===note&&
            featurePreviewReceiptIsCurrent(f,base,rev,snapshot);
        try{
            if(!faceOps.includes(f.type)){
                const invalid=[...$('form').querySelectorAll('input,select,textarea')].find(el=>!el.disabled&&!el.validity.valid);
                if(invalid)throw Error(invalid.validationMessage||'Invalid feature input');
            }
            const candidate=faceOps.includes(f.type)?readFaceDraft(f):copy(f),next=nativeStagedFeatureDocument(base,candidate);
            directEquations(next,candidate);
            snapshot=featureEditSnapshot(f);
            const started=performance.now(),data=await build(next),elapsedMs=performance.now()-started;
            if(!current())return;
            const totalMs=performance.now()-requestedAt;
            nativePreview={draft:f,model:base,data,revision:rev,snapshot,elapsedMs,totalMs};
            const p=data.properties;
            note.textContent=(p?'Preview: '+p.solids+' solid(s), '+Number((p.volume/lengthScale()**3).toPrecision(7))+' '+lengthUnit()+'³':'Preview: construction only')+' · '+Math.round(elapsedMs)+' ms rebuild · '+Math.round(totalMs)+' ms input to preview';
            draw();
        }catch(e){
            if(snapshot===null)snapshot=featureEditSnapshot(f);
            if(current()){note.textContent=e.message;draw()}
        }
    };
    previewTimer=setTimeout(()=>enqueueNativePreviewWork(run,()=>{note.textContent='Preview queued behind rebuild'}),faceOps.includes(f.type)?350:240);
}
const nativeFaceRender=renderForm;
renderForm=function(){
    clearTimeout(previewTimer);nativePreviewWaiting=null;nativePreview=null;++previewEpoch;
    const f=draft;
    if(!f||!faceOps.includes(f.type)){
        nativeFaceRender();
        if(f?.type==='sketch'&&f.kind&&$('form')){
            $('form').insertAdjacentHTML('beforeend','<label><input type="checkbox" id="snap_construction" '+(constructionSnap?'checked':'')+'> Snap to construction points and axis intersections</label>');
            $('snap_construction').onchange=()=>{constructionSnap=$('snap_construction').checked;draw()};
        }
        return;
    }
    const host=$('form');
    let html='<h3>'+escape(f.name)+'</h3>';
    if(f.type==='split_body'){
        const choices=earlierFeatures(f).filter(x=>x.type==='datum_plane').map(x=>[x.id,x.name]);
        html+=select('Origin plane','split_origin',[['XY','XY'],['XZ','XZ'],['YZ','YZ']],f.plane)+
              select('Construction plane','split_datum',[['','Origin plane'],...choices],f.datum_ref||'')+field('Signed offset','f_offset',f.offset)+'<p>Retains both pieces. The split must cross the solid.</p>';
    }else{
        html+=field('Signed normal distance','f_distance',f.distance)+'<p id="selection_hint">'+(f.face_ref?'Planar face selected':'Click a visible planar face')+'</p><button id="reselect_input">Reselect on input body</button><p id="reselect_note">Planar prismatic faces only. Positive moves outward.</p>';
    }
    host.innerHTML=html+'<label><input id="live_native_preview" type="checkbox" checked> Live preview</label><p id="native_preview_note"></p><div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
    $('apply').onclick=()=>{try{const candidate=readFaceDraft(f);clearTimeout(previewTimer);++previewEpoch;nativePreview=null;$('native_preview_note').textContent='';draw();apply(candidate)}catch(e){status(e.message,true)}};
    $('cancel').onclick=cancel;
    if($('reselect_input'))$('reselect_input').onclick=()=>{clearTimeout(previewTimer);++previewEpoch;nativePreview=null;$('native_preview_note').textContent='Pick input geometry';draw();loadSelectionInput(f)};
    host.querySelectorAll('input,select').forEach(el=>el.addEventListener('input',requestNativePreview));
    requestNativePreview();
};
window.addEventListener('click',e=>{
    if(e.target!==c||e.button!==0||mode!=='model'||!['press_pull','offset_face'].includes(draft?.type))return;
    e.preventDefault();e.stopImmediatePropagation();
    if(model.features.some(f=>f.id===draft.id)&&!hasSelectionInput()){status('Reselect on input body first',true);return}
    const face=frontFace(...loc(e)).hit;
    if(face?.ref.kind!=='PLANE'){status('Select a planar face',true);return}
    draft.face_ref=copy(face.ref);$('selection_hint').textContent='Planar face selected';requestNativePreview();
},true);
const facePreviewDraw=draw;
draw=function(){
    const current=mode==='model'&&nativePreview&&featurePreviewReceiptIsCurrent(nativePreview.draft,nativePreview.model,nativePreview.revision,nativePreview.snapshot);
    if(!current){facePreviewDraw();return}
    const data=nativePreview.data;
    // Render the candidate using the existing depth-buffered rasterizer.
    // Restore the input mesh synchronously even if rendering throws.
    if(extendedPreviewOps.includes(draft.type)&&data.vertices?.length&&data.triangles?.length&&!hasSelectionInput()){
        committedGeometry();
        const saved=mesh;
        try{
            mesh=data;
            facePreviewDraw();
        }finally{mesh=saved}
        return;
    }
    facePreviewDraw();
    ctx.save();
    for(const path of data.edges||[]){
        const ps=path.map(v=>project(v));
        for(let i=1;i<ps.length;i++)line(ps[i-1],ps[i],'#c5a0ff',2);
    }
    ctx.restore();
};
// Shared orthographic signed-axis math. A screen delta is resolved onto
// the projected world normal; screen motion perpendicular to it is ignored.
function nativeSignedAxis(origin,normal){
    const a=project(origin),b=project(origin.map((v,i)=>v+normal[i]));
    const dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
    return {a,dx,dy,n};
}
function nativeSignedDragDistance(axis,start,dx,dy){
    if(!axis||axis.n<.0025)return null;
    const value=start+(dx*axis.dx+dy*axis.dy)/axis.n;
    return Number.isFinite(value)&&Math.abs(value)<=1e6?value:null;
}
(()=>{
    const host=c.closest('.viewport');if(!host)return;
    let handle=null,gesture=null,command=null;
    const active=()=>mode==='model'&&['press_pull','offset_face'].includes(draft?.type);
    function axis(){
        if(!active()||!draft.face_ref||pendingDocumentCommit)return null;
        if(model.features.some(f=>f.id===draft.id)&&!hasSelectionInput())return null;
        const face=(selectionGeometry().face_meshes||[]).find(x=>same(x.ref,draft.face_ref));
        const center=face?.ref?.center,normal=face?.plane_frame?.normal;
        if(!center||!normal)return null;
        const a=nativeSignedAxis(center,normal);return a.n>=.0025?a:null;
    }
    function value(){return parseLength($('f_distance')?.value||'')}
    function update(mm){
        const field=$('f_distance');if(!field)return;
        field.value=String(Number((mm/lengthScale()).toPrecision(12)));
        field.dispatchEvent(new Event('input',{bubbles:true}));
    }
    function position(){
        if(!handle)return;
        const a=axis(),d=value();
        if(!a||!Number.isFinite(d)){handle.hidden=true;handle.style.display='none';return}
        const x=a.a[0]+d*a.dx,y=a.a[1]+d*a.dy;
        handle.hidden=!gesture&&(x<12||y<12||x>W()-12||y>H()-12);
        handle.style.display=handle.hidden?'none':'grid';
        handle.style.left=(Math.max(12,Math.min(W()-12,x))-13)+'px';
        handle.style.top=(Math.max(12,Math.min(H()-12,y))-13)+'px';
        handle.style.transform='rotate('+Math.atan2(a.dy,a.dx)+'rad)';
        if(!handle.hidden)line(a.a,[x,y],'#bcf36b',1.5);
    }
    function sync(){
        if(!active()){
            gesture=null;command=null;handle?.remove();handle=null;return;
        }
        if(command!==draft){gesture=null;command=draft;handle?.remove();handle=null}
        if(!handle){
            handle=document.createElement('button');handle.type='button';handle.id='native_face_distance_handle';
            handle.textContent='➤';handle.setAttribute('aria-label','Drag face offset distance');handle.title='Drag along face normal; enter an exact distance in Properties';
            handle.style.cssText='position:absolute;z-index:13;width:26px;height:26px;padding:0;border-radius:13px;background:#bcf36b;color:#172021;border:1px solid #e3ffbd;cursor:grab;touch-action:none;place-items:center';
            host.append(handle);
            handle.addEventListener('pointerdown',e=>{
                const a=axis(),start=value();if(e.button!==0||!a||!Number.isFinite(start))return;
                e.preventDefault();e.stopPropagation();gesture={f:draft,id:e.pointerId,a,start,x:e.clientX,y:e.clientY,raw:$('f_distance').value};
                handle.setPointerCapture(e.pointerId);handle.style.cursor='grabbing';
            });
            handle.addEventListener('pointermove',e=>{
                const g=gesture;if(!g||g.id!==e.pointerId||g.f!==draft)return;
                e.preventDefault();e.stopPropagation();const mm=nativeSignedDragDistance(g.a,g.start,e.clientX-g.x,e.clientY-g.y);
                if(mm!==null)update(Math.abs(mm)<1e-5?(mm<0?-1e-5:1e-5):mm);
            });
            function end(e,cancelled=false){
                const g=gesture;if(!g||g.id!==e.pointerId)return;
                gesture=null;handle.style.cursor='grab';
                if(cancelled&&draft===g.f){const field=$('f_distance');field.value=g.raw;field.dispatchEvent(new Event('input',{bubbles:true}))}
                draw();
            }
            handle.addEventListener('pointerup',e=>end(e));handle.addEventListener('pointercancel',e=>end(e,true));handle.addEventListener('lostpointercapture',e=>end(e,true));
            handle.addEventListener('keydown',e=>{
                if(e.key==='Escape'&&gesture){e.preventDefault();e.stopPropagation();end({pointerId:gesture.id},true)}
                else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();$('cancel')?.click()}
                else if(e.key==='Enter'){e.preventDefault();e.stopPropagation();$('apply')?.click()}
            });
        }
        position();
    }
    const render=renderForm;renderForm=function(){const result=render();sync();return result};
    const prior=draw;draw=function(){prior();position()};
})();
function currentConstructionFrame(f){
    const datum=mesh.datums?.find(d=>d.id===f.datum_ref);
    const face=mesh.face_meshes?.find(x=>same(x.ref,f.sketch_face))?.plane_frame;
    const saved=f.face_source?mesh.sketch_frames?.[f.id]:null;
    const origin=datum||face||saved||({XY:{origin:[0,0,0],x_dir:[1,0,0],y_dir:[0,1,0],normal:[0,0,1]},XZ:{origin:[0,0,0],x_dir:[1,0,0],y_dir:[0,0,1],normal:[0,-1,0]},YZ:{origin:[0,0,0],x_dir:[0,1,0],y_dir:[0,0,1],normal:[1,0,0]}}[f.plane||'XY']);
    if(!origin?.normal)return null;
    return {...origin,origin:origin.origin.map((v,i)=>v+origin.normal[i]*(f.offset||0))};
}
function constructionCandidates(f){
    const frame=currentConstructionFrame(f);if(!frame)return [];
    const earlier=new Set(earlierFeatures(f).map(x=>x.id)),pts=[];
    for(const item of mesh.construction||[]){
        if(!earlier.has(item.id))continue;
        let p=item.position;
        if(item.kind==='axis'){
            const den=dot(item.direction,frame.normal);if(Math.abs(den)<1e-9)continue;
            const t=dot(sub(frame.origin,item.origin),frame.normal)/den;
            p=item.origin.map((v,i)=>v+t*item.direction[i]);
        }
        if(!p)continue;const delta=sub(p,frame.origin);
        pts.push({p:[dot(delta,frame.x_dir),dot(delta,frame.y_dir)],kind:item.kind});
    }
    return pts;
}
const constructionUnproject=sketchUnproject;
sketchUnproject=function(x,y){
    const ordinary=constructionUnproject(x,y);
    if(!constructionSnap||draft?.type!=='sketch'||draft.projection_profile||snapHint==='Close profile')return ordinary;
    const options=constructionCandidates(draft).map(o=>({...o,d:Math.hypot(...sub(sketchProject(o.p),[x,y]))})).filter(o=>o.d<=8).sort((a,b)=>a.d-b.d);
    if(options.length&&(!options[1]||options[1].d-options[0].d>1||Math.hypot(...sub(options[0].p,options[1].p))<1e-7)){
        snapHint=options[0].kind==='axis'?'Construction axis intersection':'Projected construction point';
        return options[0].p.slice();
    }
    return ordinary;
};
const constructionSnapDraw=drawSketch;
drawSketch=function(){
    constructionSnapDraw();
    if(!constructionSnap||draft?.type!=='sketch')return;
    for(const item of constructionCandidates(draft)){const p=sketchProject(item.p);line([p[0]-4,p[1]],[p[0]+4,p[1]],'#f3bf73',1);line([p[0],p[1]-4],[p[0],p[1]+4],'#f3bf73',1)}
};
renderForm();draw();

/* Native ribs, webs, planar emboss and bounded-cell fill. */
const reinforceTypes=['rib','web','emboss','boundary_fill'];
function startReinforce(type){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(mesh.hybrid||mesh.sheet||!mesh.properties||model.features.some(f=>!f.suppressed&&f.type==='component')){status('Create native part solids first',true);return}
    const defaults=type==='boundary_fill'?{target:'',tool:'',seed:[0,0,0]}:type==='emboss'?{sketch:selectedSketch()?.id||'',distance:2.54,emboss_mode:'raise'}:{plane:'XY',datum_ref:'',offset:0,thickness:2.54,distance:12.7,segments:[[[-12.7,0],[12.7,0]],...(type==='web'?[[[0,-12.7],[0,12.7]]]:[])]};
    draft={id:uid(),type,name:({rib:'Rib',web:'Web',emboss:'Emboss',boundary_fill:'Boundary Fill'})[type]+' '+(model.features.filter(x=>x.type===type).length+1),...defaults};
    mode='model';renderForm();draw();
}
const reinforceRender=renderForm;
renderForm=function(){
    const f=draft;
    if(f&&reinforceTypes.includes(f.type)){
        const earlier=earlierFeatures(f),host=$('form');
        let html='<h3>'+escape(f.name)+'</h3>';
        if(['rib','web'].includes(f.type)){
            html+=select('Origin plane','reinforce_plane',[['XY','XY'],['XZ','XZ'],['YZ','YZ']],f.plane)+
                select('Construction plane','reinforce_datum',[['','Origin plane'],...earlier.filter(x=>x.type==='datum_plane').map(x=>[x.id,x.name])],f.datum_ref||'')+
                field('Normal offset','f_offset',f.offset)+field('Width','f_thickness',f.thickness)+field('Signed depth','f_distance',f.distance)+
                field('Segments: [[[x1,y1],[x2,y2]],…] ('+lengthUnit()+')','reinforce_segments',JSON.stringify((f.segments||[]).map(s=>s.map(p=>p.map(displayLength)))),'text')+
                '<p>Finite straight strips; the result must join the existing solid. Automatic extension to other faces is not implemented.</p>';
        }else if(f.type==='emboss'){
            html+=select('Face-linked sketch','emboss_sketch',[['','Select a sketch'],...earlier.filter(x=>x.type==='sketch'&&x.face_source).map(x=>[x.id,x.name])],f.sketch)+select('Operation','emboss_mode',[['raise','Raise'],['recess','Recess']],f.emboss_mode)+field('Depth','f_distance',f.distance)+'<p>Planar emboss or engraving only; complete profile must contact the target body.</p>';
        }else{
            const options=[['','Select independent body'],...earlier.filter(x=>['extrude','revolve','sweep','loft','gear','body_boolean','boundary_fill'].includes(x.type)&&x.operation!=='cut').map(x=>[x.id,x.name])];
            html+=select('First body','fill_target',options,f.target)+select('Second body','fill_tool',options,f.tool)+['X','Y','Z'].map((a,i)=>field('Interior point '+a+' ('+lengthUnit()+')','fill_seed_'+i,displayLength(f.seed[i]),'text')).join('')+'<p>Choose a point strictly inside one of the bounded cells. Both input bodies are consumed; other solids remain.</p>';
        }
        host.innerHTML=html+'<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
        $('apply').onclick=()=>{try{
            if(['rib','web'].includes(f.type)){
                f.plane=$('reinforce_plane').value;f.datum_ref=$('reinforce_datum').value;
                for(const key of ($('reinforce_sketch')?.value?['thickness','distance']:['offset','thickness','distance'])){f[key]=readNumeric('f_'+key);if(!Number.isFinite(f[key]))throw Error('Invalid '+key)}
                if($('reinforce_sketch')?.value){
                    f.sketch=$('reinforce_sketch').value;delete f.datum_ref;f.offset=0;
                }else{
                    delete f.sketch;
                    const raw=JSON.parse($('reinforce_segments').value);
                    if(!Array.isArray(raw)||!raw.every(s=>Array.isArray(s)&&s.length===2&&s.every(p=>Array.isArray(p)&&p.length===2)))throw Error('Enter two XY endpoints per segment');
                    f.segments=raw.map(s=>s.map(p=>p.map(v=>{const d=parseLength(v);if(!Number.isFinite(d))throw Error('Invalid segment coordinate');return d})));
                }
            }else if(f.type==='emboss'){f.sketch=$('emboss_sketch').value;f.emboss_mode=$('emboss_mode').value;f.distance=readNumeric('f_distance');if(!Number.isFinite(f.distance))throw Error('Invalid depth')}
            else{f.target=$('fill_target').value;f.tool=$('fill_tool').value;f.seed=[0,1,2].map(i=>{const d=parseLength($('fill_seed_'+i).value);if(!Number.isFinite(d))throw Error('Invalid interior point');return d})}
            apply(copy(f));
        }catch(e){status(e.message,true)}};
        $('cancel').onclick=cancel;return;
    }
    reinforceRender();
    if(!f)return;
    const host=$('form');
    if(f.type==='fillet'){
        host.insertAdjacentHTML('beforeend',select('Radius mode','fillet_mode',[['constant','Constant radius'],['variable','Variable radius (linear)'],['individual','Individual edge radii']],f.fillet_mode||'constant')+field('End radius','f_end_radius',f.end_radius??f.size)+'<label><input type="checkbox" id="flip_radius" '+(f.flip_radius?'checked':'')+'> Flip radius direction</label><p>Variable mode requires a single picked straight edge. Radius direction follows the kernel contour; use Flip to reverse.</p>');
        const sync=()=>{$('f_end_radius').disabled=$('fillet_mode').value!=='variable';$('f_end_radius').closest('.field').hidden=$('f_end_radius').disabled};
        const syncFillet=()=>{f.fillet_mode=$('fillet_mode').value;f.flip_radius=$('flip_radius').checked;if(f.fillet_mode==='variable')f.end_radius=readNumeric('f_end_radius');sync()};
        for(const id of ['fillet_mode','flip_radius','f_end_radius'])$(id).oninput=syncFillet;
        $('fillet_mode').onchange=syncFillet;
        const old=$('apply').onclick;
        $('apply').onclick=()=>{syncFillet();if(f.fillet_mode==='variable'&&(!Number.isFinite(f.end_radius)||f.end_radius<=0)){status('Enter a positive end radius',true);return}old()};
        syncFillet();
    }
    if(f.type==='shell'){
        host.insertAdjacentHTML('beforeend',select('Thickness direction','shell_direction',[['inward','Inward'],['outward','Outward']],f.shell_direction||'inward')+select('Corner style','shell_join',[['arc','Round'],['intersection','Sharp']],f.shell_join||'arc')+'<p id="shell_multi_note">Click opening faces to toggle multiple. </p>');
        const sync=()=>{$('shell_multi_note').textContent=(f.face_refs?.length||0)+' opening faces selected. Click to toggle.'};
        const syncShell=()=>{f.shell_direction=$('shell_direction').value;f.shell_join=$('shell_join').value};
        $('shell_direction').oninput=syncShell;$('shell_join').oninput=syncShell;syncShell();
        const old=$('apply').onclick;$('apply').onclick=()=>{syncShell();old()};
        const clear=$('clear_refs');if(clear){const oldClear=clear.onclick;clear.onclick=()=>{delete f.face_refs;oldClear()}}
        sync();
    }
};
renderForm();draw();

/* Native rigid Move / Copy, with editable history and exact length equations. */
function startNativeMoveCopy(){
    if(draft){status('Finish or cancel the active command first',true);return}
    if(!mesh.properties||mesh.hybrid||model.features.some(f=>!f.suppressed&&['component','sheet_face','sheet_metal'].includes(f.type))){
        status('Move / Copy requires a native solid part',true);return
    }
    draft={id:uid(),type:'move_copy',name:'Move / Copy '+(model.features.filter(f=>f.type==='move_copy').length+1),
      action:'move',pivot:'origin',tx:0,ty:0,tz:0,rx:0,ry:0,rz:0};
    mode='model';renderForm();draw();
}
const nativeMoveForm=renderForm;
renderForm=function(){
    if(draft?.type!=='move_copy'){nativeMoveForm();return}
    const f=draft,host=$('form');
    host.innerHTML='<h3>'+escape(f.name)+'</h3><p>Exact B-rep placement. Rotate about fixed global X, Y, Z axes, then translate. Copy requires one solid and a separated destination.</p>'+
      select('Operation','move_action',[['move','Move current result'],['copy','Copy single solid']],f.action)+
      select('Rotation pivot','move_pivot',[['origin','Global origin'],['center','Center of mass']],f.pivot)+
      ['x','y','z'].map(a=>field('Translate '+a.toUpperCase(),'f_t'+a,f['t'+a])).join('')+
      ['x','y','z'].map(a=>field('Rotate '+a.toUpperCase()+' (degrees)','f_r'+a,f['r'+a])).join('')+
      '<div class="actions"><button class="primary" id="apply">Apply</button><button id="cancel">Cancel</button></div>';
    $('apply').onclick=()=>{
        f.action=$('move_action').value;f.pivot=$('move_pivot').value;
        for(const key of ['tx','ty','tz','rx','ry','rz']){
            f[key]=readNumeric('f_'+key);
            if(!Number.isFinite(f[key])){status('Enter a valid '+key+' dimension',true);return}
        }
        apply(copy(f));
    };
    $('cancel').onclick=cancel;
};
renderForm();draw();

/* Precise advanced native extent and chamfer controls. */
const advancedNativeRender=renderForm;
let extentFacePick=null;
renderForm=function(){
    if(extentFacePick!==draft)extentFacePick=null;
    advancedNativeRender();
    const f=draft;if(!f)return;
    const host=$('form');
    if(f.type==='sketch'&&f.kind&&!f.datum_ref&&!f.face_source){
        host.insertAdjacentHTML('beforeend','<h3>Angled sketch plane</h3>'+field('Tilt about local X (degrees)','sketch_tilt_x',f.tilt_x||0)+field('Tilt about local Y (degrees)','sketch_tilt_y',f.tilt_y||0)+'<p>Rotate the origin plane before applying its normal offset.</p>');
        for(const a of ['x','y'])$('sketch_tilt_'+a).oninput=()=>{f['tilt_'+a]=readNumeric('sketch_tilt_'+a)};
    }
    if(f.type==='extrude'&&$('f_extent')){
        host.insertAdjacentHTML('beforeend',field('Taper angle (degrees)','extrude_taper',f.taper||0)+select('Through All direction','extent_direction',[['forward','Forward'],['reverse','Reverse'],['both','Both directions']],f.direction||'forward')+'<p id="termination_note"></p><button id="extent_pick_face">Pick termination face</button>');
        function refreshExtent(){
            const e=$('f_extent').value,through=e==='through_all',face=e==='to_face';
            $('extrude_taper').disabled=e!=='one_side';
            $('extent_direction').closest('.field').hidden=!through;
            $('extent_pick_face').hidden=!face;
            $('f_distance').disabled=through||face;
            $('termination_note').textContent=face?(f.termination_face?'Termination face selected':'Pick a visible parallel planar face'):through?'Cut through the current solid bounds in the chosen direction.':'';
        }
        $('extrude_taper').oninput=()=>{f.taper=readNumeric('extrude_taper')};
        $('extent_direction').oninput=()=>{f.direction=$('extent_direction').value};
        $('f_extent').addEventListener('input',()=>{if($('f_extent').value!=='one_side'){f.taper=0;$('extrude_taper').value='0'}if($('f_extent').value!=='to_face')extentFacePick=null;refreshExtent()});
        $('extent_pick_face').onclick=async()=>{
            extentFacePick=null;
            if(model.features.some(x=>x.id===f.id)){
                await loadSelectionInput(f);
                if(!hasSelectionInput())return;
            }
            if(draft===f&&f.extent==='to_face'){
                extentFacePick=f;status('Click a visible parallel planar face');
            }
        };
        refreshExtent();
    }
    if(f.type==='chamfer'){
        host.insertAdjacentHTML('beforeend',select('Chamfer type','chamfer_mode',[['equal','Equal distance'],['two_distance','Two distances']],f.chamfer_mode||'equal')+field('Second distance','f_second_size',f.second_size??f.size)+'<p id="chamfer_face_note"></p>');
        function refreshChamfer(){
            const unequal=$('chamfer_mode').value==='two_distance';
            $('f_second_size').disabled=!unequal;
            $('f_second_size').closest('.field').hidden=!unequal;
            $('chamfer_face_note').textContent=unequal?(f.chamfer_face?'Reference face selected.':'Select one edge, then Shift-click its adjacent planar face.'):'';
        }
        const syncChamfer=()=>{f.chamfer_mode=$('chamfer_mode').value;f.second_size=readNumeric('f_second_size');refreshChamfer()};
        $('chamfer_mode').oninput=syncChamfer;
        $('chamfer_mode').onchange=syncChamfer;
        $('f_second_size').oninput=()=>{f.second_size=readNumeric('f_second_size')};
        syncChamfer();
        const old=$('apply').onclick;
        $('apply').onclick=()=>{if(f.chamfer_mode==='two_distance')f.second_size=readNumeric('f_second_size');old()};
        refreshChamfer();
    }
};
window.addEventListener('click',e=>{
    const f=draft;if(e.target!==c||e.button!==0||mode!=='model'||!f)return;
    const term=f.type==='extrude'&&f.extent==='to_face'&&extentFacePick===f,chamfer=f.type==='chamfer'&&f.chamfer_mode==='two_distance'&&e.shiftKey;
    if(!term&&!chamfer)return;
    if(term&&(keyMode||e.shiftKey||e.ctrlKey||e.metaKey||e.altKey))return;
    e.preventDefault();e.stopImmediatePropagation();
    if(model.features.some(x=>x.id===f.id)&&!hasSelectionInput()){status('Reselect on input body first',true);return}
    const face=frontFace(...loc(e)).hit;
    if(face?.ref?.kind!=='PLANE'){status('Select a visible planar face',true);return}
    if(term){
        const sk=model.features.find(x=>x.id===f.sketch),frame=sk&&(mesh.sketch_frames?.[sk.id]||currentConstructionFrame(sk));
        if(!frame?.normal||!face.plane_frame?.normal||Math.abs(Math.abs(dot(frame.normal,face.plane_frame.normal))-1)>1e-7){
            status('Select a planar face parallel to the sketch',true);return;
        }
        if(Math.abs(dot(sub(face.plane_frame.origin,frame.origin),frame.normal))<1e-6){status('Termination face lies on the sketch plane',true);return}
        f.termination_face=copy(face.ref);extentFacePick=null;$('termination_note').textContent='Termination face selected';
        $('termination_note').dispatchEvent(new Event('input',{bubbles:true}));
    }
    else{
        const data=selectionGeometry(),idx=f.edge_refs?.length===1?data.edge_refs.findIndex(r=>same(r,f.edge_refs[0])):-1;
        if(idx<0||!face.edge_indices?.includes(idx)){status('Select a planar face adjacent to the selected edge',true);return}
        f.chamfer_face=copy(face.ref);$('chamfer_face_note').textContent='Reference face selected';
        $('chamfer_face_note').dispatchEvent(new Event('input',{bubbles:true}));
    }
    status('Planar face selected');draw();
},true);
renderForm();draw();

/* Modeling workflow: contextual feature commands without discarding active edits.
 * The feature tree is regenerated by the existing renderer. Work with its
 * current rows, preserve the native transaction/history path and never
 * infer a feature ID from its (possibly duplicated) display name.
 */
(()=>{
'use strict';
const tree=$('tree');
if(!tree)return;
const style=document.createElement('style');
style.textContent='#ez_model_context{position:fixed;z-index:1500;min-width:200px;max-width:min(290px,90vw);padding:5px;background:#20272c;border:1px solid #46535a;border-radius:6px;box-shadow:0 8px 24px #0008}#ez_model_context[hidden]{display:none}#ez_model_context button{display:block;width:100%;text-align:left;background:transparent;border:0;padding:8px 10px}#ez_model_context button:hover,#ez_model_context button:focus-visible{background:#334638;color:var(--accent);outline:none}#ez_model_context strong{display:block;padding:7px 10px;color:var(--muted);overflow-wrap:anywhere;font-size:11px}#tree .node:focus-visible{outline:1px solid var(--accent);outline-offset:-1px}';
document.head.append(style);
const menu=document.createElement('div');menu.id='ez_model_context';menu.hidden=true;menu.setAttribute('role','menu');menu.setAttribute('aria-label','Feature commands');document.body.append(menu);
let returnId=null,renaming=false;
const rows=()=>Array.from(tree.children).filter(n=>n.classList.contains('node'));
function rowFor(id){const hits=rows().filter(n=>n.dataset.featureId===id&&!n.hidden);return hits.find(n=>n.dataset.browserRole!=='reference')||hits[0]||null}
function featureFor(row){return model.features.find(f=>f.id===row.dataset.featureId)||null}
function decorate(){for(const row of rows()){row.tabIndex=0;row.setAttribute('aria-haspopup','menu')}}
decorate();new MutationObserver(()=>{decorate();if(!menu.hidden)close()}).observe(tree,{childList:true});
function blocked(){
 if(draft){status('Finish or cancel the active CAD command before changing feature selection',true);return true}
 if(renaming||$('status').textContent==='Regenerating geometry…'){return true}
 if(tree.querySelector('.history-marker')){status('Restore End of Part before using feature shortcuts',true);return true}
 return false;
}
function close(restore=false){menu.hidden=true;if(restore&&returnId)rowFor(returnId)?.focus();returnId=null}
function selectFeature(id){const row=rowFor(id);if(!row)return false;row.click();return selected===id}
async function rename(id){
 const feature=model.features.find(f=>f.id===id);if(!feature||blocked())return;
 const name=prompt('Feature name',feature.name||feature.type);if(name===null)return;
 const value=name.trim();if(!value||value.length>120){status('Enter a feature name of 1 to 120 characters',true);return}
 if(value===(feature.name||feature.type))return;
 const next=copy(model);next.features.find(f=>f.id===id).name=value;
 renaming=true;try{await commit(next,id)}finally{renaming=false}
}
function open(row,x,y){
 const f=featureFor(row);if(!f||blocked())return;
 close();returnId=f.id;
 const original=model;menu.replaceChildren();
 const title=document.createElement('strong');title.textContent=f.name||f.type;menu.append(title);
 function command(key,label,action){
  const b=document.createElement('button');b.type='button';b.dataset.command=key;b.textContent=label;b.setAttribute('role','menuitem');
  b.onclick=()=>{close();if(original!==model||blocked()||!selectFeature(f.id))return;action()};menu.append(b);
 }
 command('edit','Edit feature',()=>edit(model.features.find(a=>a.id===f.id)));
 command('rename','Rename',()=>rename(f.id));
 window.ezAssemblyOccurrenceCommands?.(f,command);
 command('suppress',f.suppressed?'Unsuppress':'Suppress',()=>$('suppress')?.click());
 if(f.type==='sketch'&&!f.suppressed){
  command('sketch_visibility',f.browser_visible===true?'Hide sketch':'Show sketch',async()=>{
   const next=copy(model),sk=next.features.find(x=>x.id===f.id);
   sk.browser_visible=sk.browser_visible!==true;
   await commit(next,f.id);
  });
  const uses=model.features.filter(x=>sketchReferences(x).includes(f.id)).length;
  if(uses<2)command('share_sketch',f.browser_shared?'Stop sharing sketch':'Share sketch',async()=>{const next=copy(model),sk=next.features.find(x=>x.id===f.id);if(sk.browser_shared)delete sk.browser_shared;else sk.browser_shared=true;await commit(next,f.id)});
  command('extrude','Extrude this sketch',()=>startFeature('extrude'));
  command('revolve','Revolve this sketch',()=>startFeature('revolve'));
  command('sweep','Sweep this sketch',()=>startFeature('sweep'));
 }
 menu.hidden=false;menu.style.left=Math.max(4,Math.min(x,window.innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(y,window.innerHeight-menu.offsetHeight-4))+'px';menu.querySelector('button')?.focus();
}
// Existing node click handlers clear draft. Intercept before those handlers.
for(const event of ['click','dblclick'])tree.addEventListener(event,e=>{
 if(e.target.closest('.browser-expand'))return;
 if(!e.target.closest('.node'))return;
 if(draft||renaming||$('status').textContent==='Regenerating geometry…'){
  e.preventDefault();e.stopImmediatePropagation();
  if(draft)status('Finish or cancel the active CAD command before changing feature selection',true);
 }
},true);
tree.addEventListener('contextmenu',e=>{const row=e.target.closest('.node');if(!row)return;e.preventDefault();e.stopPropagation();open(row,e.clientX,e.clientY)});
tree.addEventListener('keydown',e=>{
 if(e.target.closest('.browser-expand'))return; // Preserve native keyboard activation of the expand button.
 const row=e.target.closest('.node');if(!row)return;
 if(e.key==='ContextMenu'||(e.shiftKey&&e.key==='F10')){e.preventDefault();e.stopImmediatePropagation();const p=row.getBoundingClientRect();open(row,p.left+12,p.bottom)}
 else if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopImmediatePropagation();if(!blocked())row.click()}
});
menu.addEventListener('keydown',e=>{
 const items=Array.from(menu.querySelectorAll('button'));const i=items.indexOf(document.activeElement);
 if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Home'||e.key==='End'){
  e.preventDefault();e.stopPropagation();items[e.key==='Home'?0:e.key==='End'?items.length-1:(i+(e.key==='ArrowDown'?1:items.length-1))%items.length]?.focus();
 }
});
window.addEventListener('keydown',e=>{if(!menu.hidden&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();close(true)}},true);
document.addEventListener('pointerdown',e=>{if(!menu.hidden&&!menu.contains(e.target))close()},true);
window.addEventListener('resize',()=>close());window.addEventListener('blur',()=>close());
})();

/* Compact, single-row engineering ribbon. Keep the actual command buttons
 * and workspace/search semantics; overflow is horizontal, not vertical. */
(()=>{
 const style=document.createElement('style');
 style.textContent=`
 body>header{height:40px;min-height:40px;flex:0 0 40px;gap:8px;padding:0 10px}
 body>header button{padding:4px 8px}
 .cad-nav{flex:0 0 auto;flex-wrap:nowrap;gap:2px;padding:3px 8px;overflow-x:auto;overflow-y:hidden;scrollbar-width:thin}
 .cad-nav button{flex:none;white-space:nowrap;padding:4px 7px;font-size:11px}
 .cad-nav input{flex:0 0 156px;min-width:120px;width:156px;padding:4px 7px;font-size:11px}
 .cad-ribbon{flex:0 0 auto;flex-wrap:nowrap;align-items:stretch;align-content:normal;min-height:0;max-height:none;gap:5px;padding:3px 8px 2px;overflow-x:auto;overflow-y:hidden;scrollbar-width:thin}
 .cad-ribbon .group{flex:0 0 auto;flex-wrap:nowrap;align-items:flex-start;align-content:normal;gap:2px;padding:0 7px 13px 0}
 .cad-ribbon .group small{font-size:9px;letter-spacing:.5px;line-height:11px}
 .cad-ribbon .tool{flex:none;width:auto;min-width:59px;height:43px;gap:2px;padding:2px 5px;font-size:10px;line-height:11px}
 .cad-ribbon .tool svg{height:22px;width:22px}
 .cad-ribbon .tool .cad-title{font-weight:600;white-space:nowrap}
 .cad-ribbon .cad-noresults{padding:10px 6px;font-size:11px}
 .cad-guidance{flex:0 0 auto;min-height:27px;padding:3px 9px;gap:7px;font-size:11px}
 .cad-guidance span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .cad-guidance button{flex:none;padding:3px 6px;font-size:10px}
 .ez-quickbar{padding:2px 8px;gap:2px}
 .ez-quickbar button{height:24px;padding:2px 6px}
 .ez-tabbar{padding:2px 8px 0}
 .ez-doc-tab button{padding:4px 6px}
 @media(max-width:1000px){.cad-nav input{flex-basis:126px;width:126px}.cad-guidance strong{max-width:36%;overflow:hidden;text-overflow:ellipsis}}
 `;
 document.head.append(style);
 const ribbon=document.querySelector('.cad-ribbon'),nav=document.querySelector('.cad-nav');
 if(!ribbon||!nav)return;
 ribbon.setAttribute('aria-label','CAD commands; use split-button menus for alternatives');
 const reset=()=>{ribbon.scrollLeft=0};
 nav.addEventListener('click',e=>{if(e.target.closest('[data-cad-tab]'))reset()});
 $('cad_search')?.addEventListener('input',reset);
 ribbon.addEventListener('wheel',e=>{
  if(e.ctrlKey||e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)||ribbon.scrollWidth<=ribbon.clientWidth)return;
  const unit=e.deltaMode===1?16:e.deltaMode===2?ribbon.clientWidth:1;
  const next=Math.max(0,Math.min(ribbon.scrollWidth-ribbon.clientWidth,ribbon.scrollLeft+e.deltaY*unit));
  if(next!==ribbon.scrollLeft){e.preventDefault();ribbon.scrollLeft=next}
 },{passive:false});
})();

/* Compact Properties inspector. Keep original command handlers/inputs in
 * place; the pinned actions call those controls rather than a second apply
 * implementation. Hidden hole-specific fields retain their stored values. */
(()=>{
'use strict';
const form=$('form'),panel=form?.closest('.panel.right'),stats=panel?.querySelector('.stats');
if(!form||!panel||!stats)return;
const style=document.createElement('style');
style.textContent=`
 .main>.panel.right{display:flex;flex-direction:column;overflow:hidden}
 .main>.panel.right>.panelhead{flex:none;padding:8px 10px}
 .main>.panel.right>#form{flex:1 1 auto;min-height:0;overflow:auto;scrollbar-width:thin;padding:9px 10px}
 #form h3{font-size:14px;margin:0 0 4px}
 #form p{font-size:11px;line-height:1.4;margin:5px 0 9px}
 #form .field{display:grid;grid-template-columns:minmax(0,43%) minmax(0,1fr);align-items:center;gap:5px;margin-bottom:5px}
 #form .field label{font-size:11px;line-height:1.25;overflow-wrap:anywhere}
 #form .field input,#form .field select{min-height:26px;padding:3px 5px;font-size:12px;width:100%;min-width:0}
 #form .field input[type=checkbox]{width:auto;min-height:0;justify-self:start}
 #form .field[hidden],#ez_props_actions[hidden],.right>.stats[hidden]{display:none!important}
 #form button{padding:5px 7px;font-size:11px}
 #form .actions{gap:4px;margin:7px 0}
 #form details{margin:5px 0}
 #form summary{cursor:pointer;padding:3px 0;font-size:12px}
 #form textarea{max-width:100%;padding:5px}
 #ez_props_actions{display:flex;gap:5px;flex:none;padding:6px 8px;border-top:1px solid var(--border);background:var(--panel)}
 #ez_props_actions button{flex:1;min-width:0;padding:6px 4px;font-size:11px;overflow-wrap:anywhere}
 #ez_props_stats_toggle{font-size:10px;padding:2px 5px;letter-spacing:0;text-transform:none;margin-left:auto;margin-right:5px}
 .right>.stats{flex:0 1 auto;max-height:28%;overflow:auto;scrollbar-width:thin;padding:6px 10px}
 .right>.stats .stat{font-size:11px;margin:5px 0}
 .main>.panel:not(.right) .panelhead{padding:9px 10px}
 .main>.panel:not(.right) .node{padding:5px 7px}
 .main>.panel:not(.right) .root{padding:8px 9px}
 .main>.panel:not(.right) .origin{padding:4px 14px 6px}
 .viewcontrols{top:10px;right:10px;grid-template-columns:repeat(2,42px);gap:3px}
 .viewcontrols button{padding:4px 3px}
 .viewcontrols .iso{height:30px;font-size:12px}
 `;
 document.head.append(style);
 const bar=document.createElement('div');bar.id='ez_props_actions';bar.hidden=true;bar.setAttribute('aria-label','Active feature actions');
 const accept=document.createElement('button'),dismiss=document.createElement('button');
 accept.id='ez_props_apply';accept.className='primary';dismiss.id='ez_props_cancel';
 accept.type=dismiss.type='button';bar.append(accept,dismiss);form.after(bar);
 const toggle=document.createElement('button');toggle.id='ez_props_stats_toggle';toggle.type='button';toggle.setAttribute('aria-controls','ez_geometry_stats');stats.id='ez_geometry_stats';
 const head=panel.querySelector('.panelhead');head.insertBefore(toggle,head.querySelector('.badge'));
 let currentDraft=null,showStats=true;
 function controls(){return [form.querySelector('#apply'),form.querySelector('#cancel')]}
 function busy(){return $('status')?.textContent==='Regenerating geometry…'}
 function syncHole(){
  const kind=form.querySelector('#f_hole_kind');if(draft?.type!=='hole'||!kind)return;
  const visible={head_diameter:['counterbore','countersink'],head_depth:['counterbore'],included_angle:['countersink'],major_diameter:['tapped'],pitch:['tapped']};
  for(const [name,kinds] of Object.entries(visible)){
   const row=form.querySelector('#f_'+name)?.closest('.field');if(row)row.hidden=!kinds.includes(kind.value);
  }
 }
 function syncStats(){stats.hidden=!showStats;toggle.textContent=showStats?'Hide geometry':'Geometry';toggle.setAttribute('aria-expanded',String(showStats))}
 function sync(){
  if(currentDraft!==draft){currentDraft=draft;showStats=!draft;form.scrollTop=0}
  const [a,b]=controls();const active=!!draft&&!!(a||b);
  bar.hidden=!active;accept.hidden=!a;dismiss.hidden=!b;
  if(a){accept.textContent=a.textContent.trim();accept.disabled=a.disabled||busy()}
  if(b){dismiss.textContent=b.textContent.trim();dismiss.disabled=b.disabled||busy()}
  syncStats();syncHole();
 }
 function forward(index){const target=controls()[index];if(draft&&target&&!target.disabled&&!busy())target.click()}
 accept.onclick=()=>forward(0);dismiss.onclick=()=>forward(1);
 toggle.onclick=()=>{showStats=!showStats;syncStats()};
 form.addEventListener('change',syncHole);
 new MutationObserver(sync).observe(form,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
 new MutationObserver(sync).observe($('status'),{childList:true,characterData:true,subtree:true});
 sync();
})();

/* restrained desktop finish: keep the dense layout, native drawing colors,
 * and all existing command semantics. No external assets or animation. */
(()=>{
 const style=document.createElement('style');style.id='ez-desktop-finish';
 style.textContent=`
 body{--panel:#181f24;--border:#2d3941;--muted:#9baab3;--text:#e0e8ed;--accent:#bcf36b}
 body>header{background:linear-gradient(110deg,#182128,#11171c 58%);box-shadow:inset 0 1px #ffffff08}
 body>header .brand{font-size:18px;letter-spacing:1.5px}
 body>header .badge{background:#253529;border-color:#40583a}
 .cad-nav{background:#151d23;border-bottom-color:#2e3b44}
 .cad-nav button{position:relative;border-radius:4px 4px 2px 2px;color:#bdc9d0}
 .cad-nav button[aria-selected=true]{color:var(--accent);background:#25322a;border-color:#3c5239;box-shadow:inset 0 -2px var(--accent)}
 .cad-nav input{background:#10171c;border-color:#394750}
 .cad-ribbon{background:linear-gradient(180deg,#222b32,#1b2329);border-bottom-color:#36434d;box-shadow:inset 0 1px #ffffff06}
 .cad-ribbon .group{border-right-color:#39464e}
 .cad-ribbon .group small{color:#a0afb7}
 .cad-ribbon .tool{border-radius:5px}
 .cad-ribbon .tool:not([aria-disabled=true]):not(:disabled):hover{background:#304039;border-color:#567449}
 .cad-ribbon .tool.active{box-shadow:inset 0 0 0 1px #a2d45b55}
 .cad-ribbon .tool[aria-disabled=true]{opacity:.55}
 .cad-guidance{background:#141d22;border-bottom-color:#2f3d44}
 .cad-guidance strong{font-weight:650}
 .main>.panel{background:var(--panel)}
 .main>.panel .panelhead{background:#1d272e;color:#bac7cf;font-weight:650;letter-spacing:1px}
 .main>.panel:not(.right) .tree{padding:6px}
 .main>.panel:not(.right) .node{border-radius:4px;min-height:28px;color:#c6d1d8}
 .main>.panel:not(.right) .node.selected{background:#2b3c2f;border-color:#4e6745;color:var(--accent);box-shadow:inset 2px 0 var(--accent)}
 .main>.panel:not(.right) .node:not(.selected):hover{background:#253139}
 .viewport{background:radial-gradient(ellipse at 48% 38%,#2b3842 0,#1c262e 53%,#11191f 100%)}
 .viewportlabel{color:#a7b8c2;letter-spacing:1px}
 .viewcontrols button{background:#1c272f;border-color:#41515c;color:#c6d5dd;box-shadow:0 1px 2px #0003}
 .viewcontrols .iso{color:var(--accent);border-color:#526849;background:#222f28}
 .viewcontrols button:hover{border-color:var(--accent);color:var(--accent)}
 #form h3{font-weight:650;color:#edf3f6}
 #form .field label{color:#b8c5ce}
 #form .field input,#form .field select,#form textarea{background:#10181e;border-color:#394953;border-radius:4px}
 #form input:focus,#form select:focus,#form textarea:focus{outline:1px solid var(--accent);outline-offset:0;border-color:var(--accent)}
 #form input:disabled,#form select:disabled{opacity:.6}
 #form details{border-top:1px solid #303e46;padding-top:3px}
 #ez_props_actions{background:#1d282e;border-top-color:#3b494f}
 #ez_props_actions .primary{background:#bcf36b;border-color:#c6f589;color:#172213;font-weight:700}
 #ez_props_actions .primary:not(:disabled):hover{background:#d0fa94}
 #ez_props_actions button:not(.primary){background:#27343d;border-color:#40515c}
 .right>.stats{background:#141e24}
 .right>.stats .stat b{color:#e0eaee}
 footer.status{background:#12191f;border-top-color:#32414b;color:#a5b5bf}
 #ez_document_tabs .ez-doc-tab[data-active=true]{box-shadow:inset 0 2px var(--accent)}
 .ez-quickbar button:not(:disabled):hover{background:#29363c}
 .cad-ribbon,.cad-nav,.main>.panel,#form{scrollbar-color:#455762 #182127}
 button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
 `;
 document.head.append(style);
})();

/* Shared workspace chrome. Keep native model DOM and handlers intact. */
(function(){
 const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
 const css=make('style');css.textContent=`
 body.ez-workspace-open>.cad-nav,body.ez-workspace-open>.cad-ribbon,body.ez-workspace-open>.cad-guidance,body.ez-workspace-open>.main,body.ez-workspace-open>footer.status{display:none!important}
 .ez-workspace{position:relative;flex:1 1 0;min-height:0;display:flex;flex-direction:column;overflow:hidden;background:var(--bg)}
 .ez-workspace>.main{flex:1;min-height:0;grid-template-columns:minmax(155px,22%) minmax(0,1fr) minmax(185px,24%)}
 .ez-workspace .cad-ribbon .tool::before{content:'';display:block;width:22px;height:22px;flex:none;background:var(--accent);mask:var(--workspace-icon) center/contain no-repeat;-webkit-mask:var(--workspace-icon) center/contain no-repeat}
 .ez-workspace .cad-ribbon .tool{font-weight:600;min-width:64px;white-space:nowrap}
 .ez-workspace .cad-ribbon .group{position:relative}
 .ez-workspace .panelhead{min-height:30px;padding:8px 10px}
 .ez-workspace .panel .form{padding:10px;overflow-wrap:anywhere}
 .ez-workspace .panel .field{margin-bottom:9px}
 .ez-workspace .panel .node{font-size:12px;width:100%;text-align:left;min-height:28px;padding:5px 7px;background:transparent}
 .ez-workspace .panel .node.selected{background:#2b3c2f;border-color:#4e6745}
 .ez-workspace .workspace-tree-heading{font-size:11px;color:var(--muted);margin:12px 7px 4px;text-transform:uppercase;letter-spacing:.6px}
 .ez-workspace .workspace-paper{position:absolute;inset:0;overflow:auto;background:#293238;scrollbar-width:thin;overscroll-behavior:contain}
 .ez-workspace .workspace-stage{width:max-content;min-width:100%;min-height:100%;display:flex;align-items:center;justify-content:center;padding:14px}
 .ez-workspace .workspace-stage>svg{display:block;flex:none;background:white;box-shadow:0 3px 18px #0008;touch-action:none}
 .ez-workspace .workspace-command{display:grid;gap:6px;margin-bottom:8px}
 .ez-workspace .workspace-command>div{display:flex!important;flex-wrap:wrap;gap:6px;align-items:center}
 .ez-workspace .workspace-command select{max-width:100%}
 .ez-workspace .status{flex:none;min-height:27px;height:27px;padding:0 10px}
 .ez-workspace .status>span:not(.dot){overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .ez-workspace .workspace-result{height:100%;overflow:auto;padding:12px}
 .ez-workspace .workspace-result table{font-size:11px}
 .ez-workspace .workspace-result canvas{max-width:100%;height:auto}
 .ez-workspace .workspace-props input,.ez-workspace .workspace-props select{max-width:100%;min-width:0}
 .ez-workspace .workspace-props .wb-grid{grid-template-columns:1fr!important}
 .ez-workspace .workspace-props .wb-row{display:grid!important;gap:8px}
 .ez-workspace .workspace-props .wb-row button{width:100%}
 .ez-workspace .workspace-props label{display:grid;gap:5px;min-width:0}
 @media(max-width:1100px){.ez-workspace>.main{grid-template-columns:150px minmax(0,1fr) 185px}}
 @media(max-width:760px){.ez-workspace>.main{grid-template-columns:110px minmax(0,1fr) 150px}.ez-workspace .panel .form{padding:6px}}
 `;document.head.append(css);

 const paths={
 '◇':'M12 2 22 12 12 22 2 12Z M7 12h10',
 '◫':'M3 4h18v16H3Z M12 4v16 M3 8h9 M3 12h9 M3 16h9',
 '◉':'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8',
 '≋':'M3 5h18v14H3Z M10 5l3 4-3 3 3 4-3 3',
 '×':'M5 5l14 14 M19 5 5 19',
 '↺':'M4 11a8 8 0 1 1 2 7 M4 11V4 M4 11h7',
 '↔':'M4 6v12 M20 6v12 M4 12h16 M9 9l-5 3 5 3 M15 9l5 3-5 3',
 '∠':'M3 21 20 21 M3 21 17 4 M10 21a7 7 0 0 0-3-5',
 '⌀':'M12 4a8 8 0 1 0 0 16 8 8 0 1 0 0-16 M3 21 21 3',
 '◎':'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8 M12 1v22 M1 12h22',
 '⌴':'M4 4v16h16V4 M8 4v7h8V4',
 'R':'M3 19a16 16 0 0 1 16-16 M3 19 14 8 M10 8h4v4',
 '⊕':'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 7v10 M7 12h10',
 '⊖':'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M7 12h10',
 '⌖':'M12 4a8 8 0 1 0 0 16 8 8 0 1 0 0-16 M12 1v22 M1 12h22',
 '▣':'M3 4h18v16H3Z M3 10h18 M9 10v10',
 '≡':'M4 5h16 M4 10h16 M4 15h12 M4 20h14',
 '±':'M12 3v12 M6 9h12 M6 19h12',
 '⌯':'M2 10l6 10 8-16 M13 10h9',
 '·':'M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6 M12 2v4 M12 18v4 M2 12h4 M18 12h4',
 '╱':'M4 20 20 4 M3 17v4h4 M17 3h4v4',
 '┄':'M2 12h7 M11 12h2 M15 12h7',
 '◌':'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 2v20 M2 12h20',
 '▤':'M4 3h16v18H4Z M4 15h16 M12 15v6 M7 7h10 M7 10h8',
 '⛶':'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6',
 '↶':'M9 5 3 11l6 6 M3 11h12a5 5 0 0 1 0 10',
 '↷':'M15 5l6 6-6 6 M21 11H9a5 5 0 0 0 0 10',
 '▱':'M3 7h8l2 3h8l-2 10H3Z M3 7V4h8l3 3h7',
 '⇩':'M12 2v14 M6 10l6 6 6-6 M4 18v4h16v-4',
 '⌁':'M2 6h20 M2 18h20 M4 12h4l2-4 4 8 2-4h4'
 };
 const icon=g=>'url("data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="none" stroke="black" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="'+(paths[g]||paths['◇'])+'"/></svg>')+'")';
 const api={active:null};
 api.create=(id,title,browserTitle='Document browser')=>{
  const root=make('section','ez-workspace');root.id=id;root.tabIndex=-1;root.setAttribute('aria-label',title+' workspace');
  const nav=make('nav','cad-nav');nav.setAttribute('aria-label',title+' tool categories');
  const ribbon=make('div','cad-ribbon');ribbon.setAttribute('aria-label',title+' commands');
  const main=make('div','main'),left=make('aside','panel'),right=make('aside','panel right'),center=make('main','viewport');
  const browser=make('div','tree'),properties=make('div','form workspace-props');
  left.append(make('div','panelhead',browserTitle),browser);right.append(make('div','panelhead','Properties'),properties);main.append(left,center,right);
  const footer=make('footer','status'),note=make('span','', 'Ready'),meta=make('span','',title.toUpperCase());note.setAttribute('role','status');footer.append(make('span','dot'),note,make('div','spacer'),meta);
  root.append(nav,ribbon,main,footer);
  const w={root,nav,ribbon,main,browser,properties,center,footer,note,title,menus:{},quick:{},shortcuts:{}};
  w.group=(name,commands,glyphs=[],existing=null)=>{
   const group=existing||make('div','group');group.classList.add('group');
   const tab=make('button','',name);tab.type='button';tab.setAttribute('aria-selected',String(!nav.children.length));
   for(let i=0;i<commands.length;i++){const b=commands[i];b.classList.add('tool');b.style.setProperty('--workspace-icon',icon(glyphs[i]||'◇'));if(!b.title)b.title=b.textContent;group.append(b)}
   group.append(make('small','',name));ribbon.append(group);nav.append(tab);
   tab.onclick=()=>{for(const t of nav.querySelectorAll('button'))t.setAttribute('aria-selected',String(t===tab));ribbon.scrollLeft=group.offsetLeft-ribbon.offsetLeft;};
   return group;
  };
  ribbon.addEventListener('wheel',e=>{if(e.ctrlKey||e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)||ribbon.scrollWidth<=ribbon.clientWidth)return;const next=Math.max(0,Math.min(ribbon.scrollWidth-ribbon.clientWidth,ribbon.scrollLeft+e.deltaY));if(next!==ribbon.scrollLeft){e.preventDefault();ribbon.scrollLeft=next}}, {passive:false});
  w.mount=()=>{if(api.active)return false;api.active=w;document.body.classList.add('ez-workspace-open');document.querySelector('body>footer.status').before(root);window.ezWorkspaceChanged?.();root.focus();return true};
  w.unmount=()=>{if(api.active!==w)return;api.active=null;root.remove();document.body.classList.remove('ez-workspace-open');window.ezWorkspaceChanged?.();document.getElementById('canvas')?.focus();};
  w.changed=()=>window.ezWorkspaceChanged?.();
  return w;
 };
 window.EZWorkspace=api;
})();


// Direct-manipulation sketch setup and primitive dimensions.
(function(){
  let planes=[],hover=null,hoverFace=null,press=null,labels=[],dimensionEditor=null,editingKey=null,labelDrag=null,primitivePress=null,creationQueue=[],referencePick=null,dimensionPick=null;
  const setup=()=>draft?.type==='sketch_setup'&&mode==='model';
  const primitive=()=>mode==='sketch'&&draft?.type==='sketch'&&['rectangle','circle','ellipse','slot'].includes(draft.kind);
  const referenceActive=()=>referencePick&&referencePick.draft===draft&&referencePick.model===model;
  window.ezcadBeginPlaneReferencePick=(callback,options={})=>{if(!draft||typeof callback!=='function')return false;referencePick={draft,model,callback,allowFace:!!options.allowFace};hover=hoverFace=null;draw();status(options.allowFace?'Pick an origin plane, work plane or planar face':'Pick an origin or work plane');return true;};
  const closeEditor=()=>{const old=dimensionEditor;dimensionEditor=null;editingKey=null;old?.remove()};
  const dimensionHistory=new WeakMap();
  function dimensionSnapshot(f){return {values:Object.fromEntries(['x','y','w','h','r'].filter(k=>Object.hasOwn(f,k)).map(k=>[k,f[k]])),rows:copy(draftParameterRows.get(f)||{})}}
  function dimensionStack(f){let h=dimensionHistory.get(f);if(!h){h={undo:[],redo:[]};dimensionHistory.set(f,h)}return h}
  function undoDimension(redo=false){
    if(!primitive())return false;
    const f=draft,h=dimensionStack(f),from=redo?h.redo:h.undo,to=redo?h.undo:h.redo;
    creationQueue=[];closeEditor();
    if(!from.length){status('No inline dimension '+(redo?'redo':'undo')+' available');draw();return true}
    to.push(dimensionSnapshot(f));const old=from.pop();Object.assign(f,old.values);draftParameterRows.set(f,old.rows);anchorPrimitive(f);
    renderForm();draw();c.focus();status(redo?'Dimension redone':'Dimension undone');return true;
  }
  window.addEventListener('keydown',e=>{
    if(!primitive()||!e.ctrlKey||e.altKey||e.metaKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))return;
    if(e.key.toLowerCase()==='z'||e.key.toLowerCase()==='y'){e.preventDefault();e.stopImmediatePropagation();undoDimension(e.shiftKey||e.key.toLowerCase()==='y')}
  },true);
  for(const [id,redo] of [['undo',false],['redo',true]])$(id)?.addEventListener('click',e=>{if(primitive()){e.preventDefault();e.stopImmediatePropagation();undoDimension(redo)}},true);
  function inside(p,poly){let result=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])result=!result}return result}
  function hitPlane(p){
    const label=planes.find(o=>Math.abs(p[0]-o.label[0])<=o.width/2&&Math.abs(p[1]-o.label[1])<=11);
    if(label)return label;
    const hits=planes.filter(o=>inside(p,o.poly)).map(o=>{
      const [a,b,c,d]=o.poly,z=Math.max(bary(a,b,c,...p),bary(a,c,d,...p));return {o,z};
    }).sort((a,b)=>b.z-a.z);
    return hits[0]?.o;
  }
  function hitSketchTarget(p,data=mesh){
    const plane=hitPlane(p),faceHit=frontFace(...p,data),face=faceHit.hit;
    if(plane){
      const label=Math.abs(p[0]-plane.label[0])<=plane.width/2&&Math.abs(p[1]-plane.label[1])<=11;
      const [a,b,c,d]=plane.poly,z=Math.max(bary(a,b,c,...p),bary(a,c,d,...p));
      if(label||z>=faceHit.z-1e-6||!face||face.ref.kind!=='PLANE')return {plane};
    }
    if(face?.ref.kind==='PLANE'&&data.projection_source)return {face};
    return {};
  }
  function path(poly){ctx.beginPath();poly.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.closePath()}
  function drawPlanes(){
    planes=[];const size=Math.max(.001,Math.min(W(),H())*.23/view.zoom);
    // Positive/negative quadrants are chosen so the three planes fan out in the isometric view.
    const defs=[['XY','Top','#70bfff',[[0,0,0],[-size,0,0],[-size,-size,0],[0,-size,0]]],['XZ','Front','#f5bb76',[[0,0,0],[size,0,0],[size,0,size],[0,0,size]]],['YZ','Right','#a9d797',[[0,0,0],[0,size,0],[0,size,size],[0,0,size]]]];
    for(const d of (referenceActive()?selectionGeometry():mesh).datums||[]){
      if(!d.origin||!d.x_dir||!d.y_dir)continue;
      const world=(u,v)=>d.origin.map((o,i)=>o+size*.65*(u*d.x_dir[i]+v*d.y_dir[i]));
      defs.push(['datum:'+d.id,model.features.find(f=>f.id===d.id)?.name||'Work plane','#c5a0ff',[world(-1,-1),world(1,-1),world(1,1),world(-1,1)],d]);
    }
    ctx.save();ctx.font='bold 12px Segoe UI';
    for(const [id,name,color,corners,datum] of defs){
      const poly=corners.map(p=>project(p)),center=poly.reduce((a,p)=>[a[0]+p[0]/4,a[1]+p[1]/4],[0,0]);
      const width=Math.min(W()-12,ctx.measureText(name).width+24);
      const label=[Math.max(width/2+4,Math.min(W()-width/2-4,center[0])),Math.max(14,Math.min(H()-14,center[1]))];
      // Keep labels independently clickable even when coincident datum planes overlap.
      const original=label.slice();
      for(let k=0;k<Math.floor(H()/24)&&planes.some(o=>Math.abs(o.label[0]-label[0])<(o.width+width)/2+4&&Math.abs(o.label[1]-label[1])<22);k++){
        label[1]=Math.max(14,Math.min(H()-14,original[1]+(k%2===0?1:-1)*24*(Math.floor(k/2)+1)));
      }
      planes.push({id,poly,label,width,color,name,datum,center});
      path(poly);ctx.fillStyle=color;ctx.globalAlpha=hover===id?.45:.22;ctx.fill();ctx.globalAlpha=1;ctx.strokeStyle=color;ctx.lineWidth=hover===id?2.5:1;ctx.stroke();
    }
    for(const o of planes){const [x,y]=o.label;line(o.center,o.label,o.color,.8);ctx.fillStyle=hover===o.id?'#36534b':'#172021';ctx.fillRect(x-o.width/2,y-10,o.width,20);ctx.fillStyle=o.color;ctx.textAlign='center';ctx.fillText(o.name,x,y+4)}
    ctx.restore();
  }
  function arrow(a,b){const dx=b[0]-a[0],dy=b[1]-a[1],n=Math.hypot(dx,dy)||1;for(const k of [-1,1])line(a,[a[0]+(dx*7+dy*k*3)/n,a[1]+(dy*7-dx*k*3)/n],'#b9e6f6',1)}
  function drawPrimitiveDimensions(){
    labels=[];const f=draft,rotation=(f.kind==='rectangle'?0:f.rotation||0)*Math.PI/180;
    const local=(x,y)=>sketchProject([f.x+x*Math.cos(rotation)-y*Math.sin(rotation),f.y+x*Math.sin(rotation)+y*Math.cos(rotation)]);
    const defs=f.kind==='circle'?[['r',[-f.r,0],[f.r,0],2,'Ø ']]:[['w',[-f.w/2,-f.h/2],[f.w/2,-f.h/2],1,''],['h',[f.w/2,-f.h/2],[f.w/2,f.h/2],1,'']];
    ctx.save();ctx.font='12px Segoe UI';
    for(const [key,p,q,factor,prefix] of defs){
      if(!Number.isFinite(f[key])||f[key]<=0)continue;
      const a=local(...p),b=local(...q),dx=b[0]-a[0],dy=b[1]-a[1],n=Math.hypot(dx,dy)||1,normal=[-dy/n,dx/n],mid=[(a[0]+b[0])/2,(a[1]+b[1])/2];
      const stored=f.profile_dimension_positions?.[key],pos=stored?sketchProject(stored):null;
      let d=pos?(pos[0]-mid[0])*normal[0]+(pos[1]-mid[1])*normal[1]:key==='h'?28:32;
      if(Math.abs(d)<14)d=d<0?-14:14;
      const aa=a.map((v,i)=>v+d*normal[i]),bb=b.map((v,i)=>v+d*normal[i]);
      line(a,aa,'#b9e6f6',1);line(b,bb,'#b9e6f6',1);line(aa,bb,'#b9e6f6',1);arrow(aa,bb);arrow(bb,aa);
      const expr=dimensionRow(key)?.[1]?.expression,text=(expr?'fx ':'')+prefix+Number((f[key]*factor/lengthScale()).toPrecision(7))+' '+lengthUnit();
      const w=ctx.measureText(text).width+12,h=19,x=Math.max(0,Math.min(W()-w,(aa[0]+bb[0]-w)/2)),y=Math.max(0,Math.min(H()-h,(aa[1]+bb[1]-h)/2));
      ctx.fillStyle='#172021';ctx.fillRect(x,y,w,h);ctx.fillStyle='#b9e6f6';ctx.fillText(text,x+6,y+13);
      const box={key,factor,x,y,w,h};labels.push(box);if(editingKey===key&&dimensionEditor)positionDimensionInput(dimensionEditor,box);
    }
    ctx.restore();
  }
  window.ezcadStartPrimitiveDimension=()=>{
    if(!primitive()||placementState(draft).phase==='anchored')return false;
    closeEditor();creationQueue=[];dimensionPick={feature:draft,key:null};c.focus();status('Dimension: select a sketch edge or circle');draw();return true;
  };
  function primitiveDimensionHit(e){
    const f=draft,xy=loc(e),q=sketchUnproject(...xy),tol=9/view.zoom;
    const angle=(f.kind==='rectangle'?0:f.rotation||0)*Math.PI/180,dx=q[0]-f.x,dy=q[1]-f.y;
    const x=dx*Math.cos(angle)+dy*Math.sin(angle),y=-dx*Math.sin(angle)+dy*Math.cos(angle);
    if(f.kind==='circle')return Math.abs(Math.hypot(x,y)-f.r)<=tol?'r':null;
    if(f.kind==='rectangle'){
      const w=f.w/2,h=f.h/2,candidates=[];
      if(Math.abs(x)<=w+tol)candidates.push(['w',Math.abs(Math.abs(y)-h)]);
      if(Math.abs(y)<=h+tol)candidates.push(['h',Math.abs(Math.abs(x)-w)]);
      candidates.sort((a,b)=>a[1]-b[1]);return candidates[0]?.[1]<=tol?candidates[0][0]:null;
    }
    return null;
  }
  function hitLabel(e){const [x,y]=loc(e);return labels.find(o=>x>=o.x&&x<=o.x+o.w&&y>=o.y&&y<=o.y+o.h)}
  function editLabel(o,e){
    closeEditor();const f=draft,field=$('f_'+o.key);if(!field||field.disabled)return;
    const input=document.createElement('input');input.id='profile_inline_dimension';input.type='text';input.setAttribute('aria-label',o.key==='w'?'Width':o.key==='h'?'Height':'Diameter');input.value=dimensionInputValue(o.key,f[o.key],o.factor);
    styleDimensionInput(input);document.body.append(input);editingKey=o.key;dimensionEditor=input;positionDimensionInput(input,o);input.focus();input.select();
    input.addEventListener('keydown',async ev=>{ev.stopImmediatePropagation();if(ev.key==='Escape'){ev.preventDefault();creationQueue=[];closeEditor();return}if(ev.key!=='Enter'&&ev.key!=='Tab')return;ev.preventDefault();if(draft!==f){closeEditor();return}try{
      if(input.readOnly)return;input.readOnly=true;
      const result=await evaluateSketchDimension(f,o.key,input.value,f[o.key],o.factor);
      if(draft!==f||dimensionEditor!==input)return;
      const h=dimensionStack(f);h.undo.push(dimensionSnapshot(f));h.redo=[];
      draftParameterRows.set(f,result.rows);
      for(const [name,row] of Object.entries(result.rows))if(!row.field.includes('/')&&Number.isFinite(result.result[name]?.mm))f[row.field]=result.result[name].mm;
      anchorPrimitive(f);
      closeEditor();renderForm();draw();
      const next=creationQueue.shift()||(ev.key==='Tab'&&labels.length>1?labels[(labels.findIndex(l=>l.key===o.key)+(ev.shiftKey?labels.length-1:1))%labels.length]?.key:null);if(next){const box=labels.find(l=>l.key===next);if(box)editLabel(box)}
    }catch(err){status(err.message,true);if(dimensionEditor===input){input.readOnly=false;input.select()}}});
    input.addEventListener('blur',()=>{if(dimensionEditor===input){creationQueue=[];closeEditor()}});
  }
  const browserStyle=document.createElement('style');browserStyle.textContent='#tree .browser-expand{padding:0 2px;border:0;background:none;font-size:12px;min-width:14px}#tree .node[hidden]{display:none!important}#tree .sketch-draft-node{display:flex;align-items:center;gap:6px;padding:7px 8px;border:1px solid #506746;border-radius:4px;background:#293729;color:var(--accent);margin-top:4px}#tree small{margin-left:auto;font-size:10px;color:var(--muted)}';document.head.append(browserStyle);
  const origin=document.querySelector('.tree>.origin');
  if(origin){const details=document.createElement('details');details.className='origin';const summary=document.createElement('summary');summary.textContent='Origin';details.append(summary);for(const [plane,name] of [['XY','XY · Top'],['XZ','XZ · Front'],['YZ','YZ · Right']]){const b=document.createElement('button');b.type='button';b.dataset.browserPlane=plane;b.textContent=name;b.style.cssText='display:block;width:100%;text-align:left;margin:3px 0;background:transparent;border:1px solid transparent';b.onclick=()=>{if(!draft)newSketchCommand();if(setup())chooseSketchPlane(plane);else status('Finish or cancel the active command first',true)};details.append(b)}origin.replaceWith(details)}
  const browserRender=renderForm;let browserKey="";
  renderForm=function(){browserRender();if(primitive()&&draft.kind==='rectangle'&&!isEditingProfile){const p=placementState(draft);const row=document.createElement('div');row.className='sketch-tool-grid';row.setAttribute('aria-label','Rectangle placement mode');for(const [kind,label] of [['rectangle','Corner Rectangle'],['center_rectangle','Center Rectangle']]){const b=document.createElement('button');b.type='button';b.dataset.rectangleMode=kind;b.textContent=label;b.classList.toggle('active',p.mode===(kind==='rectangle'?'corner':'center'));b.disabled=p.phase==='anchored'||p.phase==='placed';b.onclick=()=>{startSketch(kind);window.ezcadSelectRectangleRibbon?.(kind)};row.append(b)}$('form').insertBefore(row,$('form').firstChild);window.ezcadSelectRectangleRibbon?.(p.mode==='center'?'center_rectangle':'rectangle')}const key=[draft?.id||"",draft?.type||"",model.features.length].join("|");if(key!==browserKey){browserKey=key;renderTree()}};
  const baseEdit=edit;edit=function(f){baseEdit(f);if(draft?.type==='sketch'&&draft.region_entities?.length)$('multi_entity_start')?.click()};
  let pendingPlacement=null;
  window.ezcadPrimitivePlaced=f=>{pendingPlacement=f};
  function beginEntry(f,initial=null){
    if(!primitive()||draft!==f)return false;
    const state=placementState(f);if(state.phase==='anchored'){
      // Entering exact dimensions ends rubber-band motion, not the sketch.
      if(f.kind==='circle'){if(!(f.r>1e-6))f.r=state.before?.r||15;}else{if(!(f.w>1e-6))f.w=state.before?.w||60;if(!(f.h>1e-6))f.h=state.before?.h||40;}
      anchorPrimitive(f);state.phase='placed';points=[];cursor=null;renderForm();
    }
    draw();creationQueue=f.kind==='circle'?['r']:['w','h'];const first=labels.find(l=>l.key===creationQueue.shift());if(!first)return false;editLabel(first);if(dimensionEditor&&initial!==null){dimensionEditor.value=initial;dimensionEditor.setSelectionRange(initial.length,initial.length)}return !!dimensionEditor;
  }
  const baseDraw=draw;draw=function(){baseDraw();if(referencePick&&!referenceActive())referencePick=null;if(setup()||referenceActive()){if(hoverFace){ctx.save();ctx.fillStyle='#70bfff55';const vs=hoverFace.vertices.map(p=>project(p));for(const tri of hoverFace.triangles){path(tri.map(i=>vs[i]));ctx.fill()}ctx.restore()}drawPlanes()}else{if(planes.length)c.style.cursor='';planes=[];hover=null;hoverFace=null}if(primitive()){if(dimensionPick&&dimensionPick.feature!==draft)dimensionPick=null;drawPrimitiveDimensions();}else{pendingPlacement=null;dimensionPick=null;labels=[];closeEditor();labelDrag=null;primitivePress=null;creationQueue=[]}};
  function stop(e){e.preventDefault();e.stopImmediatePropagation()}
  window.addEventListener('pointermove',e=>{
    if(e.target!==c||keyMode||drag)return;
    if(setup()||referenceActive()){const t=referenceActive()?(referencePick.allowFace?hitSketchTarget(loc(e),selectionGeometry()):{plane:hitPlane(loc(e))}):hitSketchTarget(loc(e)),id=t.plane?.id||null,face=t.face||null;if(id!==hover||face!==hoverFace){hover=id;hoverFace=face;draw()}c.style.cursor=id||face?'pointer':'';return}
    if(primitive()&&labelDrag?.feature===draft){stop(e);const xy=loc(e);if(Math.hypot(xy[0]-labelDrag.start[0],xy[1]-labelDrag.start[1])>4){draft.profile_dimension_positions??={};draft.profile_dimension_positions[labelDrag.key]=sketchUnproject(...xy);draw()}}
  },true);
  window.addEventListener('pointerdown',e=>{
    if(e.target!==c||e.button!==0||keyMode)return;
    if(referenceActive()){stop(e);press={p:loc(e),feature:draft};return}
    if(setup()){press={p:loc(e),feature:draft};return}
    if(primitive()){if(dimensionPick?.feature===draft){
      stop(e);primitivePress=null;c.focus();
      if(!dimensionPick.key){const key=primitiveDimensionHit(e)||hitLabel(e)?.key;if(!key){status('Select a rectangle edge or circle perimeter',true);return}dimensionPick.key=key;status('Click to place the dimension');draw();return}
      const key=dimensionPick.key;dimensionPick=null;draft.profile_dimension_positions??={};draft.profile_dimension_positions[key]=sketchUnproject(...loc(e));draw();const box=labels.find(l=>l.key===key);if(box)editLabel(box,e);return
    }const p=placementState(draft);const o=p.phase==='anchored'||p.phase==='idle'&&!isEditingProfile?null:hitLabel(e);if(o){stop(e);labelDrag={feature:draft,key:o.key,start:loc(e)};c.setPointerCapture(e.pointerId);return}primitivePress={feature:draft,hadAnchor:points.length===1,editing:isEditingProfile}}
  },true);
  window.addEventListener('pointerup',e=>{if(labelDrag&&e.target===c){stop(e);labelDrag=null;draw();return}const p=primitivePress;primitivePress=null;if(e.target===c&&e.button===0&&primitive()&&placementState(draft).phase==='placed'&&(pendingPlacement===draft||(p?.feature===draft&&p.hadAnchor&&!p.editing))){const f=draft;pendingPlacement=null;setTimeout(()=>{if(draft===f&&primitive()&&!dimensionEditor)beginEntry(f)},0)}},true);
  window.addEventListener('pointercancel',()=>{labelDrag=null;press=null},true);
  window.addEventListener('dblclick',e=>{if(e.target!==c)return;if(primitive()){const o=hitLabel(e);if(o){stop(e);editLabel(o,e)}return}if(draft||mode!=='model'||keyMode||drag)return;if(selectVisibleSketchAt(e,true))return;if(!mesh.projection_source)return;const face=frontFace(...loc(e),mesh).hit;if(face?.ref.kind!=='PLANE')return;stop(e);const source=mesh.projection_source,ref=copy(face.ref);newSketchCommand();chooseSketchPlane('XY');if(draft?.type==='sketch'){draft.face_source=source;draft.sketch_face=ref;renderForm();draw()}},true);
  window.addEventListener('click',e=>{
    if(e.target===c&&e.button===0&&referenceActive()&&!keyMode){stop(e);const p=loc(e),active=referencePick;if(press?.feature!==draft||Math.hypot(p[0]-press.p[0],p[1]-press.p[1])>5)return;press=null;const data=selectionGeometry(),t=active.allowFace?hitSketchTarget(p,data):{plane:hitPlane(p)};const target=t.plane?(t.plane.datum?{datum_ref:t.plane.datum.id}:{origin_plane:t.plane.id}):t.face?{source:data.projection_source,ref:copy(t.face.ref)}:null;if(!target){status('Select valid reference geometry',true);return}referencePick=null;hover=hoverFace=null;const accepted=active.callback(target);if(accepted===false&&active.draft===draft&&active.model===model){referencePick=active;status('Select an earlier valid reference',true)}draw();return}
    if(e.target!==c||e.button!==0||!setup()||keyMode||draft===faceSketchPick)return;
    const p=loc(e);if(press?.feature!==draft||Math.hypot(p[0]-press.p[0],p[1]-press.p[1])>5)return;press=null;
    const target=hitSketchTarget(p),plane=target.plane,face=target.face;
    if(plane){stop(e);const before=draft;chooseSketchPlane(plane.datum?.plane||plane.id);if(draft===before)return;if(plane.datum)draft.datum_ref=plane.datum.id;c.style.cursor='';renderForm();draw();return}
    if(face){stop(e);const source=mesh.projection_source,before=draft;chooseSketchPlane('XY');if(draft===before)return;draft.face_source=source;draft.sketch_face=copy(face.ref);c.style.cursor='';renderForm();draw()}
  },true);
  window.addEventListener('keydown',e=>{if(primitive()&&placementState(draft).phase==='anchored'&&!dimensionEditor&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!e.isComposing&&!/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)&&(e.key==='Tab'||e.key==='Enter'||/^[0-9.=+-]$/.test(e.key))){stop(e);beginEntry(draft,e.key==='Tab'||e.key==='Enter'?null:e.key);return}if(e.key==='Escape'&&dimensionPick?.feature===draft){stop(e);dimensionPick=null;draw();status('Dimension command ended');return}if(e.key.toLowerCase()==='d'&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)&&primitive()&&window.ezcadStartPrimitiveDimension()){stop(e);return}if(e.key==='Escape'&&referenceActive()){stop(e);referencePick=null;hover=hoverFace=null;press=null;draw();status('Reference selection cancelled')}},true);
  draw();
})();


// Native Extrude / Revolve: in-canvas entry and exact, non-committing kernel preview.
(function(){
  let command=null,preview=null,epoch=0,timer=null,widget=null,editor=null,note=null,reverse=null,handle=null,gesture=null;
  const host=c.closest('.viewport');
  const enabled=()=>mode==='model'&&draft&&['extrude','revolve','fillet','chamfer','hole'].includes(draft.type);
  const fieldId=()=>({extrude:'f_distance',revolve:'f_angle',fillet:'f_size',chamfer:'f_size',hole:'f_diameter'}[draft?.type]);
  function remove(){clearTimeout(timer);if(command)window.ezcadFeaturePreviewQueue?.cancelPending();++epoch;command=null;preview=null;gesture=null;widget?.remove();handle?.remove();widget=editor=note=reverse=handle=null}
  function schedule(){
    clearTimeout(timer);window.ezcadFeaturePreviewQueue?.cancelPending();const serial=++epoch,f=draft,base=model,revision=requestId;preview=null;
    if(!enabled()||!widget){draw();return}
    note.textContent='Preview pending';draw();
    const requestedAt=performance.now();
    const run=async()=>{
      if(serial!==epoch||draft!==f||model!==base||revision!==requestId||pendingDocumentCommit)return;
      let snapshot=featureEditSnapshot(f);
      const current=()=>serial===epoch&&widget&&featurePreviewReceiptIsCurrent(f,base,revision,snapshot);
      try{
        const candidate=copy(f),next=copy(base),i=next.features.findIndex(x=>x.id===candidate.id);
        if(i<0)next.features.push(candidate);else next.features[i]=candidate;
        const linked=candidate.type==='hole'&&typeof linkedHoleDocument==='function'?linkedHoleDocument(base,candidate):null;
        if(!linked)directEquations(next,candidate);
        snapshot=featureEditSnapshot(f);
        const data=await build(linked?linked.next:next);
        if(!current())return;
        preview={f,base,data,revision,snapshot};note.textContent='Exact preview · '+Math.round(performance.now()-requestedAt)+' ms';draw();
      }catch(e){if(current()){note.textContent=e.message;draw()}}
    };
    timer=setTimeout(()=>window.ezcadFeaturePreviewQueue.submit(run,()=>{if(serial===epoch&&note)note.textContent='Preview queued behind rebuild'}),240);
  }
  function extrusionAxis(){
    const f=draft,sk=model.features.find(x=>x.id===f?.sketch),frame=mesh.sketch_frames?.[sk?.id]||(sk&&currentConstructionFrame(sk));
    if(!frame?.origin||!frame.normal||!frame.x_dir||!frame.y_dir)return null;
    const x=Number.isFinite(sk.x)?sk.x:0,y=Number.isFinite(sk.y)?sk.y:0;
    const origin=frame.origin.map((v,i)=>v+x*frame.x_dir[i]+y*frame.y_dir[i]);
    const a=project(origin),b=project(origin.map((v,i)=>v+frame.normal[i]));
    const dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
    return {a,dx,dy,n,origin,normal:frame.normal};
  }
  function canDrag(){
    const field=$(fieldId());
    return enabled()&&draft.type==='extrude'&&(draft.extent||'one_side')==='one_side'&&field&&!field.disabled&&Number.isFinite(parseLength(field.value));
  }
  function setDragDistance(mm){
    const field=$(fieldId());if(!field||!Number.isFinite(mm))return;
    // The display is rounded; the geometry and submitted value use the same precision.
    field.value=String(Number((mm/lengthScale()).toPrecision(10)));editor.value=field.value;
    field.dispatchEvent(new Event('input',{bubbles:true}));
  }
  function position(){
    if(!widget||!enabled())return;
    const f=draft,sk=model.features.find(x=>x.id===f.sketch),frame=mesh.sketch_frames?.[sk?.id]||(sk&&currentConstructionFrame(sk));
    let p=[W()/2,H()/2];
    if(frame?.origin&&frame.normal){
      const d=f.type==='extrude'&&Number.isFinite(f.distance)?f.distance:0;
      const x=Number.isFinite(sk.x)?sk.x:0,y=Number.isFinite(sk.y)?sk.y:0;
      p=project(frame.origin.map((v,i)=>v+x*frame.x_dir[i]+y*frame.y_dir[i]+d*frame.normal[i]));
    }
    if(['fillet','chamfer'].includes(f.type)&&f.edge_refs?.length){
      const data=selectionGeometry(),i=data.edge_refs?.findIndex(ref=>same(ref,f.edge_refs[0])),path=data.edges?.[i];
      if(path?.length){const a=path[0],b=path.at(-1);p=project(a.map((v,k)=>(v+b[k])/2))}
    }else if(f.type==='hole'){
      const frame=({XY:{x:[1,0,0],y:[0,1,0],n:[0,0,1]},XZ:{x:[1,0,0],y:[0,0,1],n:[0,-1,0]},YZ:{x:[0,1,0],y:[0,0,1],n:[1,0,0]}})[f.plane];
      if(frame&&[f.x,f.y,f.offset].every(Number.isFinite))p=project(frame.x.map((v,k)=>v*f.x+frame.y[k]*f.y+frame.n[k]*f.offset));
    }
    const axis=canDrag()?extrusionAxis():null;
    if(handle){
      handle.hidden=!axis||axis.n<.0025;handle.style.display=handle.hidden?'none':'grid';
      if(!handle.hidden){
        const d=gesture?.f===f?gesture.current:parseLength($(fieldId()).value);
        const x=axis.a[0]+d*axis.dx,y=axis.a[1]+d*axis.dy;
        const visible=x>=12&&x<=W()-12&&y>=12&&y<=H()-12;
        handle.hidden=!visible&&!gesture;handle.style.display=handle.hidden?'none':'grid';
        handle.style.left=(Math.max(12,Math.min(W()-12,x))-13)+'px';handle.style.top=(Math.max(12,Math.min(H()-12,y))-13)+'px';
        handle.style.transform='rotate('+Math.atan2(axis.dy,axis.dx)+'rad)';
      }
    }
    widget.style.left=Math.max(5,Math.min(W()-widget.offsetWidth-5,p[0]+14))+'px';
    widget.style.top=Math.max(5,Math.min(H()-widget.offsetHeight-5,p[1]-38))+'px';
  }
  function sync(){
    if(!enabled()){if(command)remove();return}
    const f=draft,field=$(fieldId());
    if(!field)return;
    const fresh=command!==f;
    if(fresh||!widget){
      remove();command=f;
      widget=document.createElement('div');widget.id='native_feature_inline';widget.style.cssText='position:absolute;z-index:12;display:flex;align-items:center;gap:5px;max-width:240px;flex-wrap:wrap;padding:6px;background:#172021ee;border:1px solid #627781;border-radius:5px';
      editor=document.createElement('input');editor.id='native_feature_value';editor.type='text';editor.autocomplete='off';editor.spellcheck=false;editor.style.cssText='width:94px;padding:4px;text-align:center';editor.setAttribute('aria-label',({extrude:'Extrusion distance',revolve:'Revolution angle',fillet:'Fillet radius',chamfer:'Chamfer distance',hole:'Hole diameter'})[f.type]);
      editor.addEventListener('input',()=>{const field=$(fieldId());if(!field||draft!==f)return;field.value=editor.value;field.dispatchEvent(new Event('input',{bubbles:true}));});
      editor.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Enter'){e.preventDefault();$('apply')?.click()}else if(e.key==='Escape'){e.preventDefault();$('cancel')?.click()}});
      reverse=document.createElement('button');reverse.type='button';reverse.textContent='Reverse';reverse.onclick=()=>{const field=$(fieldId());if(!field||draft!==f)return;const raw=field.value.trim();const n=parseLength(raw);field.value=raw.startsWith('=')?'=-('+raw.slice(1)+')':String(-n/lengthScale());field.dispatchEvent(new Event('input',{bubbles:true}));editor.value=field.value;editor.focus();editor.select()};
      note=document.createElement('small');note.style.cssText='width:100%;overflow-wrap:anywhere;color:#b5c8cf';note.setAttribute('role','status');
      widget.append(editor,reverse,note);host.append(widget);
      handle=document.createElement('button');handle.id='native_extrude_handle';handle.type='button';handle.setAttribute('aria-label','Drag extrusion distance');handle.title='Drag along the sketch normal; use the dimension field for exact entry';
      handle.style.cssText='position:absolute;z-index:13;width:26px;height:26px;padding:0;border-radius:13px;background:#bcf36b;color:#172021;border:1px solid #e3ffbd;cursor:grab;touch-action:none;display:grid;place-items:center';
      handle.textContent='➤';host.append(handle);
      handle.addEventListener('pointerdown',e=>{
        if(e.button!==0||!canDrag())return;const axis=extrusionAxis();if(!axis||axis.n<.0025)return;
        e.preventDefault();e.stopPropagation();const value=parseLength($(fieldId()).value);
        gesture={f:draft,id:e.pointerId,x:e.clientX,y:e.clientY,axis,start:value,current:value};handle.setPointerCapture(e.pointerId);handle.style.cursor='grabbing';
      });
      handle.addEventListener('pointermove',e=>{
        const g=gesture;if(!g||g.id!==e.pointerId||draft!==g.f)return;e.preventDefault();e.stopPropagation();
        const delta=((e.clientX-g.x)*g.axis.dx+(e.clientY-g.y)*g.axis.dy)/g.axis.n;
        const value=g.start+delta;if(!Number.isFinite(value)||Math.abs(value)>1e6)return;
        g.current=Math.abs(value)<1e-5?(value<0?-1e-5:1e-5):value;setDragDistance(g.current);
      });
      function end(e,cancel=false){const g=gesture;if(!g||g.id!==e.pointerId)return;e.preventDefault();e.stopPropagation();gesture=null;handle.style.cursor='grab';if(cancel&&draft===g.f)setDragDistance(g.start);else draw()}
      handle.addEventListener('pointerup',e=>end(e));handle.addEventListener('pointercancel',e=>end(e,true));
      handle.addEventListener('lostpointercapture',e=>{if(gesture?.id===e.pointerId)end(e,true)});
      handle.addEventListener('keydown',e=>{if(e.key==='Escape'&&gesture){const g=gesture;gesture=null;handle.style.cursor='grab';setDragDistance(g.start);e.preventDefault();e.stopPropagation()}});

    }
    if(document.activeElement!==editor)editor.value=field.value;
    editor.disabled=field.disabled||(f.type==='extrude'&&['through_all','to_face'].includes(f.extent));
    reverse.hidden=f.type!=='extrude'||(f.extent||'one_side')!=='one_side'||editor.disabled;
    position();schedule();
    if(fresh&&!editor.disabled){editor.focus();editor.select()}
  }
  const originalRender=renderForm;
  renderForm=function(){const result=originalRender();sync();return result};
  document.addEventListener('input',e=>{
    if(!enabled()||!$('form').contains(e.target)||!widget)return;
    const field=$(fieldId());if(field&&document.activeElement!==editor)editor.value=field.value;
    if(field){editor.disabled=field.disabled||(draft.type==='extrude'&&['through_all','to_face'].includes(draft.extent));reverse.hidden=draft.type!=='extrude'||(draft.extent||'one_side')!=='one_side'||editor.disabled}
    schedule()
  });
  // Geometry selections change the feature without necessarily changing a form field.
  // Recompute after the existing click handlers have picked the source edges.
  c.addEventListener('click',()=>{if(enabled()&&['fillet','chamfer'].includes(draft.type))queueMicrotask(()=>{if(enabled())schedule()})});
  const originalDraw=draw;
  draw=function(){
    if(preview&&enabled()&&featurePreviewReceiptIsCurrent(preview.f,preview.base,preview.revision,preview.snapshot)){
      const saved=mesh;mesh=preview.data;try{originalDraw()}finally{mesh=saved}
    }else originalDraw();
    if(handle&&!handle.hidden&&canDrag()){const a=extrusionAxis(),d=gesture?.current??parseLength($(fieldId()).value);if(a&&a.n>=.0025){const p=[a.a[0]+d*a.dx,a.a[1]+d*a.dy];line(a.a,p,'#bcf36b',1.5)}}
    position();
  };
})();


let selectVisibleSketchAt=()=>false;
// Explicit sketch visibility is presentation-only; the same native sketch identity
// drives all consumers. Render resolved profiles, never mutate the solid mesh.
(function(){
  const previous=draw;let hoverId=null,press=null;
  function profilePaths(f){
    const paths=[];
    const add=(p,closed=false,construction=false)=>{if(Array.isArray(p)&&p.length>1&&p.every(v=>Array.isArray(v)&&v.length===2&&v.every(Number.isFinite)))paths.push({p,closed,construction})};
    if(f.kind==='regions'&&Array.isArray(f.regions)){
      for(const r of f.regions)for(const loop of [r.outer,...(r.holes||[])])add(sampledRegionLoop(loop),true);
    }else if(f.kind==='polygon'){
      add(f.curve_loops?.[0]?.preview||f.points,true);
      (f.holes||[]).forEach((h,i)=>add(f.curve_loops?.[i+1]?.preview||h,true));
    }else if(f.kind==='spline'&&f.spline_poles?.length>=4){
      add(samplePeriodicSpline(f.spline_poles),true);
    }else if(f.kind==='rectangle'||f.kind==='slot'||f.kind==='ellipse'||f.kind==='circle'){
      const x=f.x||0,y=f.y||0,angle=(f.rotation||0)*Math.PI/180,co=Math.cos(angle),si=Math.sin(angle),local=(u,v)=>[x+co*u-si*v,y+si*u+co*v];
      if(f.kind==='circle')add(Array.from({length:96},(_,i)=>local(f.r*Math.cos(i*Math.PI/48),f.r*Math.sin(i*Math.PI/48))),true);
      else if(f.kind==='rectangle')add([[-1,-1],[1,-1],[1,1],[-1,1]].map(([u,v])=>local(u*f.w/2,v*f.h/2)),true);
      else if(f.kind==='ellipse')add(Array.from({length:96},(_,i)=>local(f.w/2*Math.cos(i*Math.PI/48),f.h/2*Math.sin(i*Math.PI/48))),true);
      else if(f.w>f.h&&f.h>0){const r=f.h/2,d=f.w/2-r,p=[];for(const side of [1,-1])for(let i=0;i<=48;i++){const a=(side===1?-Math.PI/2:Math.PI/2)+i*Math.PI/48;p.push(local(side*d+r*Math.cos(a),r*Math.sin(a)))}add(p,true)}
    }
    for(const segment of f.region_construction||[])add(segment,false,true);
    return paths;
  }
  function projectedSketches(){
    const out=[];
    for(const sketch of model.features){
      if(sketch.type!=='sketch'||sketch.suppressed||sketch.browser_visible!==true)continue;
      const resolved=mesh.sketch_frames?.[sketch.id];
      const frame=resolved?.origin&&resolved?.x_dir&&resolved?.y_dir?resolved:currentConstructionFrame(sketch);
      if(!frame?.origin||!frame.x_dir||!frame.y_dir)continue;
      const paths=profilePaths({...sketch,...(resolved||{})}).map(path=>({...path,pts:path.p.map(([x,y])=>project(frame.origin.map((v,i)=>v+x*frame.x_dir[i]+y*frame.y_dir[i])))}));
      if(paths.length)out.push({sketch,paths});
    }
    return out;
  }
  const idle=()=>mode==='model'&&!draft&&!keyMode&&!drag&&$('status').textContent!=='Regenerating geometry…'&&!$('tree').querySelector('.history-marker');
  function hitVisibleSketch(p){
    const hits=[];
    for(const {sketch,paths} of projectedSketches()){
      let best=null;
      for(const {pts,closed} of paths)for(let i=0;i<(closed?pts.length:pts.length-1);i++){
        const a=pts[i],b=pts[(i+1)%pts.length],dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
        if(n<1e-10)continue;
        const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n)),d=Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy),z=a[2]+t*(b[2]-a[2]);
        if(!best||d<best.d-0.5||(Math.abs(d-best.d)<=0.5&&z>best.z))best={sketch,d,z};
      }
      if(best&&best.d<=7)hits.push(best);
    }
    hits.sort((a,b)=>a.d-b.d);
    if(!hits.length)return null;
    const near=hits.filter(h=>h.d<=hits[0].d+1).sort((a,b)=>b.z-a.z);
    if(near.length>1&&Math.abs(near[0].z-near[1].z)*view.zoom<1)return {ambiguous:true};
    return near[0];
  }
  selectVisibleSketchAt=(e,editing=false)=>{
    if(!idle()||e.target!==c||e.button!==0)return false;
    const hit=hitVisibleSketch(loc(e));if(!hit)return false;
    e.preventDefault();e.stopImmediatePropagation();
    if(hit.ambiguous){status('Overlapping sketch outlines; select a definition in the model browser',true);return true}
    const f=hit.sketch;
    selected=f.id;points=[];
    for(const item of $('tree').children)item.classList.toggle('selected',item.dataset.featureId===f.id);
    if(editing){hoverId=null;edit(f)}
    else{renderForm();draw();status('Selected '+(f.name||'sketch'))}
    return true;
  };
  window.addEventListener('pointerdown',e=>{press=idle()&&e.target===c&&e.button===0?{p:loc(e),id:e.pointerId}:null},true);
  window.addEventListener('pointercancel',()=>{press=null},true);
  window.addEventListener('click',e=>{
    const start=press;press=null;
    if(start&&e.target===c&&Math.hypot(...loc(e).map((v,i)=>v-start.p[i]))<=5)selectVisibleSketchAt(e);
  },true);
  window.addEventListener('pointermove',e=>{
    const h=idle()&&e.target===c?hitVisibleSketch(loc(e)):null,id=h?.sketch?.id||null;
    if(id!==hoverId){hoverId=id;draw()}
  },true);
  c.addEventListener('pointerleave',()=>{if(hoverId){hoverId=null;draw()}});
  draw=function(){
    previous();
    if(mode!=='model')return;
    ctx.save();
    try{
      for(const {sketch,paths} of projectedSketches())for(const path of paths){
        const pts=path.pts;
        ctx.strokeStyle=selected===sketch.id?'#bcf36b':hoverId===sketch.id&&!draft?'#ffb85c':'#69c4ed';
        ctx.lineWidth=selected===sketch.id||hoverId===sketch.id&&!draft?2.2:1.5;ctx.setLineDash(path.construction?[5,4]:[]);
        ctx.beginPath();pts.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));if(path.closed)ctx.closePath();ctx.stroke();
      }
    }finally{ctx.restore()}
  };
  draw();
})();

// Direct sketch-axis and hole-center selection, using the existing native feature transactions.
(()=>{
 let pick=null,hover=null,mark=null;
 const active=()=>mode==='model'&&['revolve','hole'].includes(draft?.type);
 const frames=[{plane:'XY',x:[1,0,0],y:[0,1,0],n:[0,0,1]},{plane:'XZ',x:[1,0,0],y:[0,0,1],n:[0,-1,0]},{plane:'YZ',x:[0,1,0],y:[0,0,1],n:[1,0,0]}];
 function axes(){
  const s=model.features.find(f=>f.id===draft?.sketch);if(!s)return [];
  const frame=mesh.sketch_frames?.[s.id]||currentConstructionFrame(s);
  if(!frame?.origin||!frame.x_dir||!frame.y_dir)return [];
  const out=[],world=p=>frame.origin.map((v,i)=>v+p[0]*frame.x_dir[i]+p[1]*frame.y_dir[i]);
  const add=(kind,rows)=>rows.forEach((row,index)=>{if(Array.isArray(row)&&row.length===2&&row.every(p=>Array.isArray(p)&&p.length===2)&&Math.hypot(row[1][0]-row[0][0],row[1][1]-row[0][1])>1e-7)out.push({kind,index,points:row.map(world)})});
  add('construction',s.region_construction||[]);add('entity',s.region_entities||[]);
  if(s.kind==='polygon'&&s.points?.length)add('polygon',s.points.map((p,i)=>[p,s.points[(i+1)%s.points.length]]));
  return out;
 }
 function nearest(p){
  const hits=axes().map(row=>{const [a,b]=row.points.map(v=>project(v)),dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy,t=n?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n)):0;return {...row,d:Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)}}).filter(x=>x.d<=9).sort((a,b)=>a.d-b.d);
  return hits.length&&!(hits[1]&&Math.abs(hits[0].d-hits[1].d)<1)?hits[0]:null;
 }
 function holeHit(p){
  const h=frontFace(...p,selectionGeometry()),face=h.hit;if(!face?.plane_frame||!Number.isFinite(h.z))return null;
  const frame=frames.find(f=>dot(f.n,face.plane_frame.normal)>1-1e-7);if(!frame)return null;
  const b=basis(),sx=(p[0]-W()/2-view.px)/view.zoom,sy=(H()/2+view.py-p[1])/view.zoom;
  return {frame,world:view.center.map((v,i)=>v+sx*b[0][i]+sy*b[1][i]+h.z*b[2][i])};
 }
 const start=startFeature;startFeature=function(type){const old=draft,result=start(type);if(type==='revolve'&&active()&&draft!==old){const a=axes().filter(x=>x.kind==='construction');if(a.length===1){draft.axis_ref={kind:a[0].kind,index:a[0].index};renderForm();draw()}}return result};
 const render=renderForm;renderForm=function(){render();if(!active()){pick=hover=mark=null;return}const f=draft;
  const btn=document.createElement('button');btn.type='button';btn.id=f.type==='revolve'?'revolve_pick_axis':'hole_pick_center';btn.textContent=f.type==='revolve'?'Pick sketch axis':'Pick hole center on face';
  btn.onclick=async()=>{if(f.type==='hole'&&model.features.some(x=>x.id===f.id)){await loadSelectionInput(f);if(selectionGeometry()===mesh)return}if(draft!==f)return;pick=f;hover=null;status(f.type==='revolve'?'Click a straight sketch line or construction centerline':'Click a visible positive-normal principal-plane face');draw()};
  $('form').prepend(btn);
  if(f.type==='revolve'){
   const note=document.createElement('p');note.id='revolve_axis_note';note.textContent=f.axis_ref?f.axis_ref.kind+' line '+(f.axis_ref.index+1)+' selected':'Local Y axis (default)';btn.after(note);
   const reset=document.createElement('button');reset.type='button';reset.textContent='Use local Y';reset.onclick=()=>{delete f.axis_ref;pick=hover=null;renderForm();draw()};note.after(reset);
   const sk=model.features.find(x=>x.id===f.sketch);
   if(sk?.kind==='regions'&&sk.regions?.length>1){for(const row of sk.regions){const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.checked=(f.region_ids||[]).includes(row.id);check.onchange=()=>{const ids=new Set(f.region_ids||[]);if(check.checked)ids.add(row.id);else ids.delete(row.id);f.region_ids=[...ids];renderForm();draw()};label.append(check,document.createTextNode(' Region '+row.id));reset.after(label)}}
   $('f_sketch')?.addEventListener('change',()=>{delete f.axis_ref;delete f.region_ids;pick=hover=null;renderForm();draw()});
  }
 };
 window.addEventListener('pointermove',e=>{if(active()&&pick===draft&&e.target===c&&!drag&&!keyMode){hover=draft.type==='revolve'?nearest(loc(e)):holeHit(loc(e));draw()}},true);
 window.addEventListener('click',e=>{if(!active()||pick!==draft||e.target!==c||e.button!==0||keyMode)return;e.preventDefault();e.stopImmediatePropagation();
  const f=draft,h=f.type==='revolve'?nearest(loc(e)):holeHit(loc(e));if(!h){status('Select supported, unambiguous geometry',true);return}
  if(f.type==='revolve')f.axis_ref={kind:h.kind,index:h.index};
  else{const {frame,world}=h;f.plane=frame.plane;f.x=dot(world,frame.x);f.y=dot(world,frame.y);f.offset=dot(world,frame.n);f.start='surface';f.extent='through_all';mark={f,world}}
  pick=hover=null;renderForm();draw();status(f.type==='revolve'?'Revolve axis selected':'Hole center selected; adjust diameter or termination, then Apply');
 },true);
 const base=draw;draw=function(){base();if(!active())return;
  if(draft.type==='revolve'){for(const row of axes()){const chosen=draft.axis_ref?.kind===row.kind&&draft.axis_ref?.index===row.index,over=hover?.kind===row.kind&&hover?.index===row.index;if(!chosen&&pick!==draft)continue;ctx.save();if(row.kind==='construction')ctx.setLineDash([7,4]);line(...row.points.map(v=>project(v)),chosen?'#bcf36b':over?'#ffb85c':'#8eb8ce',chosen||over?3:1.5);ctx.restore()}}
  else{const h=pick===draft?hover:mark?.f===draft?mark:null;if(!h)return;const p=project(h.world);ctx.save();ctx.strokeStyle='#bcf36b';ctx.lineWidth=1.5;ctx.beginPath();ctx.arc(p[0],p[1],7,0,2*Math.PI);ctx.stroke();line([p[0]-12,p[1]],[p[0]+12,p[1]],'#bcf36b');line([p[0],p[1]-12],[p[0],p[1]+12],'#bcf36b');ctx.restore()}
 };
})();


// Sketch circle centers create individually editable, linked native hole features
// in one undoable transaction. No duplicated sketch or inferred world coordinates.
const linkedHoleBatches=new WeakMap();
function linkedHoleDocument(base,f){
 const batch=linkedHoleBatches.get(draft);if(!batch)return null;if(!batch.selected.length)throw Error('Select at least one sketch center');
 const next=copy(base),rows=batch.selected.map((index,i)=>({...copy(f),id:i?batch.ids.get(index):f.id,name:i?f.name+' · '+(i+1):f.name,center_ref:{sketch:batch.sketch,index},start:'surface'}));
 for(const row of rows){const at=next.features.findIndex(x=>x.id===row.id);if(at<0)next.features.push(row);else next.features[at]=row}
 directEquations(next,rows[0]);
 // A batch shares the entered dimensional equations, not independently rounded results.
 const parameters=next.parameters||{};
 for(const row of rows.slice(1))for(const [name,record] of Object.entries({...parameters})){
  if(record.feature!==rows[0].id||!['diameter','depth','head_diameter','head_depth','pitch','major_diameter'].includes(record.field))continue;
  let n=1;while(Object.hasOwn(parameters,'d'+n))n++;parameters['d'+n]={feature:row.id,field:record.field,expression:'='+name,display_factor:1};
 }
 next.parameters=parameters;return {next,id:rows[0].id};
}
(()=>{
 let pick=null;
 const active=()=>mode==='model'&&draft?.type==='hole';
 const candidates=s=>s?.kind==='circle'?[{index:0,q:[s.x,s.y]}]:(s?.region_entities||[]).flatMap((e,index)=>e.circle?[{index,q:e.circle.slice(0,2)}]:[]);
 function rows(){
  const f=draft,batch=linkedHoleBatches.get(f),s=model.features.find(x=>x.id===batch?.sketch);if(!s)return [];
  const frame=mesh.sketch_frames?.[s.id]||currentConstructionFrame(s);
  if(!frame?.origin||!frame.x_dir||!frame.y_dir)return [];
  return candidates(s).map(({index,q})=>({index,world:frame.origin.map((v,i)=>v+q[0]*frame.x_dir[i]+q[1]*frame.y_dir[i])}));
 }
 const render=renderForm;renderForm=function(){
  render();if(!active()){pick=null;return}const f=draft;
  if(model.features.some(x=>x.id===f.id)){if(f.center_ref){const note=document.createElement('p');note.textContent='Center follows linked sketch '+(model.features.find(x=>x.id===f.center_ref.sketch)?.name||f.center_ref.sketch);$('form').prepend(note);if($('hole_pick_center'))$('hole_pick_center').disabled=true;for(const k of ['x','y','offset','plane','start'])if($('f_'+k))$('f_'+k).disabled=true}return}
  const sketches=model.features.filter(s=>s.type==='sketch'&&!s.suppressed&&candidates(s).length);
  if(!sketches.length)return;
  const wrap=document.createElement('div'),sel=document.createElement('select');sel.id='hole_center_sketch';
  const free=document.createElement('option');free.value='';free.textContent='Free hole position';sel.append(free);
  for(const sk of sketches){const o=document.createElement('option');o.value=sk.id;o.textContent=sk.name||'Sketch';sel.append(o)}
  const batch=linkedHoleBatches.get(f);sel.value=batch?.sketch||'';
  const selectSketch=id=>{pick=null;if(!id){linkedHoleBatches.delete(f);renderForm();draw();return}const sk=sketches.find(x=>x.id===id),selected=candidates(sk).map(x=>x.index);linkedHoleBatches.set(f,{sketch:id,selected,ids:new Map(selected.map(i=>[i,uid()]))});f.start='surface';f.extent='through_all';renderForm();draw()};
  sel.onchange=()=>selectSketch(sel.value);const label=document.createElement('label');label.textContent='Linked hole centers ';label.append(sel);wrap.append(label);
  if(batch){
   const b=document.createElement('button');b.type='button';b.id='hole_pick_sketch_centers';b.textContent='Toggle centers on canvas ('+batch.selected.length+')';b.onclick=()=>{pick=f;status('Click visible sketch center marks to include or exclude holes');draw()};wrap.append(b);
   for(const k of ['x','y','offset','plane','start'])if($('f_'+k))$('f_'+k).disabled=true;
   if($('hole_pick_center'))$('hole_pick_center').disabled=true;
   $('apply').disabled=!batch.selected.length;
   $('apply').onclick=()=>{try{formValues();const result=linkedHoleDocument(model,f);if(!result)throw Error('Select at least one center');commit(result.next,result.id)}catch(e){status(e.message,true)}};
  }
  $('form').prepend(wrap);
 };
 window.addEventListener('click',e=>{if(!active()||pick!==draft||e.target!==c||e.button!==0||keyMode)return;e.preventDefault();e.stopImmediatePropagation();const p=loc(e),hits=rows().map(row=>({...row,d:Math.hypot(...project(row.world).slice(0,2).map((v,i)=>v-p[i]))})).filter(x=>x.d<10).sort((a,b)=>a.d-b.d);if(!hits.length||(hits[1]&&Math.abs(hits[0].d-hits[1].d)<1)){status('Select a distinct sketch center',true);return}const batch=linkedHoleBatches.get(draft),i=hits[0].index;batch.selected=batch.selected.includes(i)?batch.selected.filter(x=>x!==i):[...batch.selected,i];renderForm();draw()},true);
 const base=draw;draw=function(){base();if(!active()||!linkedHoleBatches.has(draft))return;const batch=linkedHoleBatches.get(draft);for(const row of rows()){const [x,y]=project(row.world),selected=batch.selected.includes(row.index),color=selected?'#bcf36b':'#849ba9';ctx.save();ctx.strokeStyle=color;ctx.beginPath();ctx.arc(x,y,7,0,2*Math.PI);ctx.stroke();line([x-10,y],[x+10,y],color);line([x,y-10],[x,y+10],color);ctx.restore()}};
})();

// Only select a feature from topology when the kernel supplied its provenance.
(()=>{
 let pick=null,hover=null;
 const active=()=>mode==='model'&&['linear_pattern','circular_pattern','mirror'].includes(draft?.type);
 function sourceAt(e){
  const h=frontFace(...loc(e),mesh).hit,topology=h?.ref?.topology;
  if(!['rect-extrusion-v1','circle-extrusion-v1'].includes(topology?.scheme))return null;
  const id=topology.source?.extrusion;
  return model.features.some(f=>f.id===id&&!f.suppressed)?{id,face:h}:null;
 }
 const render=renderForm;renderForm=function(){render();if(!active()){pick=hover=null;return}const f=draft,b=document.createElement('button');b.type='button';b.id='pattern_pick_source';b.textContent='Pick source feature on model';b.onclick=()=>{pick=f;status('Select a face with verified feature provenance; use browser selection otherwise');draw()};$('form').prepend(b)};
 window.addEventListener('pointermove',e=>{if(active()&&pick===draft&&e.target===c&&!drag&&!keyMode){hover=sourceAt(e);draw()}},true);
 window.addEventListener('click',e=>{if(!active()||pick!==draft||e.target!==c||e.button!==0||keyMode)return;e.preventDefault();e.stopImmediatePropagation();const hit=sourceAt(e);if(!hit){status('This face has no unambiguous feature provenance; select the source in the browser',true);return}draft.source=hit.id;pick=hover=null;renderForm();draw();status('Pattern source selected')},true);
 const base=draw;draw=function(){base();if(!active()||pick!==draft||!hover)return;ctx.save();ctx.fillStyle='#bcf36b44';const vs=hover.face.vertices.map(p=>project(p));for(const t of hover.face.triangles){path(t.map(i=>vs[i]));ctx.fill()}ctx.restore()};
})();

/* One sheet-metal UI: host the final Claude workbench inside the common CAD shell.
   The frame is same-origin and owns its own document; native part state is untouched. */
(()=>{
const make=(label,id,action)=>{const b=document.createElement('button');b.type='button';b.id=id;b.textContent=label;b.onclick=action;return b};
let workspace=null,frame=null,buttons=null,loaded=false;
const page=()=>loaded&&frame?.contentWindow?.EZSheetPage;
function command(id){const p=page();if(p)p.command(id)}
function changed(){
    if(!workspace)return;
    const st=page()?.state()||{busy:true,dirty:false,file:'',status:'Loading sheet metal workspace…'};
    const w=workspace;w.dirty=st.dirty;
    w.note.textContent=st.status||'Ready';
    w.browser.replaceChildren();
    const node=(txt,cls='node')=>{const n=document.createElement('div');n.className=cls;n.textContent=txt;w.browser.append(n);return n};
    node('Sheet Metal','root');node(st.file||'No formed STEP selected','origin');
    node('Convert to Sheet Metal');node('Stationary Face');node('Flat Pattern');node('Manufacturing DXF');
    for(const [key,allowed] of Object.entries({open:st.canOpen,openDoc:st.canOpen,recognize:st.canRecognize,develop:st.canFlatten,dxf:st.canExport,save:st.canSave,all:st.canBatch,fit:st.canFit}))buttons[key].disabled=st.busy||!allowed;
    w.changed();
}
function open(){
    if(workspace&&window.EZWorkspace.active===workspace)return;
    if(window.EZWorkspace.active||draft){status('Finish or close the active command first',true);return}
    const w=window.EZWorkspace.create('ez-sheet-workspace','Sheet Metal','Sheet metal browser');
    workspace=w;loaded=false;
    // The child already owns a compact parameter panel and paired formed/flat views.
    // Keep the standard shell/browser and let the child span the viewport/properties columns.
    w.main.style.gridTemplateColumns='minmax(155px,17%) minmax(0,1fr)';
    w.main.lastElementChild.hidden=true;
    frame=document.createElement('iframe');frame.id='ez_sheet_frame';frame.title='Sheet metal flat pattern workspace';frame.src='/sheet-unfold';frame.style.cssText='display:block;border:0;width:100%;height:100%;background:var(--bg)';
    w.center.append(frame);
    const close=()=>{const st=page()?.state();if(st?.busy){w.note.textContent='Finish the current sheet metal operation first.';return}if(st?.dirty&&!confirm('Discard unsaved sheet metal changes?'))return;loaded=false;w.unmount();workspace=frame=buttons=null};
    buttons={};for(const [id,label] of [['open','Convert to Sheet Metal'],['openDoc','Open Flat Pattern'],['recognize','Recognize Bends'],['develop','Flatten'],['dxf','Export DXF'],['save','Save Flat Pattern'],['all','Export All Bodies'],['fit','Fit']])buttons[id]=make(label,'ez_sheet_'+id,()=>command(id));
    buttons.close=make('Close Workspace','ez_sheet_close',close);
    w.close=close;w.group('Convert',[buttons.open,buttons.openDoc,buttons.recognize],['▱','▤','◇']);
    w.group('Flat Pattern',[buttons.develop,buttons.fit],['≋','⛶']);
    w.group('Export',[buttons.dxf,buttons.save,buttons.all],['⇩','▤','⇩']);w.group('Workspace',[buttons.close],['×']);
    w.quick={open:buttons.open,save:buttons.save,fit:buttons.fit};w.shortcuts={o:buttons.open,s:buttons.save,w:buttons.close};
    const item=b=>[b.textContent,'',()=>b.click(),b.disabled];
    w.menus={File:()=>[item(buttons.open),item(buttons.openDoc),item(buttons.save),null,item(buttons.dxf),item(buttons.all),null,item(buttons.close)],View:()=>[item(buttons.fit)],Tools:()=>[item(buttons.recognize),item(buttons.develop)],Help:()=>[['Sheet Metal','',()=>alert('Import formed STEP, select a stationary face, set K-factor, Flatten, review the result and export DXF.')]]};
    frame.addEventListener('load',()=>{if(workspace!==w)return;loaded=true;changed()});
    if(!w.mount()){workspace=frame=buttons=null;return}changed();
}
window.EZSheetWorkspace={open,changed};
})();

// Multi-feature native patterns. Keep the existing primary selector for
// compatibility with the provenance-based viewport picker and old documents.
(()=>{
  lengthFieldIds.add('pattern_second_spacing');
  const prior=renderForm;
  renderForm=function(){
    prior();
    const f=draft,primary=$('f_source');
    if(!f||!['linear_pattern','circular_pattern'].includes(f.type)||!primary)return;
    const i=model.features.findIndex(row=>row.id===f.id);
    const earlier=model.features.slice(0,i<0?model.features.length:i);
    const eligible=earlier.filter(row=>!row.suppressed&&row.operation!=='intersect'&&
      ['extrude','revolve','sweep','loft','hole','sheet_metal','gear','faceted_brep'].includes(row.type));
    const allowed=new Set(eligible.map(row=>row.id));
    // Never silently replace a missing saved reference with a different feature.
    const options=eligible.map(row=>new Option(row.name||row.id,row.id));
    if(!allowed.has(f.source))options.unshift(new Option('Reselect missing or unsupported source',f.source||''));
    primary.replaceChildren(...options);primary.value=f.source||'';
    const box=document.createElement('fieldset');box.id='pattern_additional_sources';
    const legend=document.createElement('legend');legend.textContent='Additional features';box.append(legend);
    const note=document.createElement('p');note.id='pattern_source_count';note.setAttribute('aria-live','polite');
    const actions=$('form').querySelector('.actions');actions.before(box,note);
    function refresh(){
      for(const child of [...box.children].slice(1))child.remove();
      const ids=f.additional_sources||[];
      for(const row of eligible.filter(row=>row.id!==f.source)){
        const label=document.createElement('label'),check=document.createElement('input');
        label.style.display='block';check.type='checkbox';check.value=row.id;check.checked=ids.includes(row.id);
        check.oninput=()=>{
          const next=new Set(f.additional_sources||[]);
          if(check.checked)next.add(row.id);else next.delete(row.id);
          f.additional_sources=[...next];refreshCount();draw();
        };
        label.append(check,document.createTextNode(' '+(row.name||row.id)));box.append(label);
      }
      for(const id of ids.filter(id=>!allowed.has(id)||id===f.source)){
        const label=document.createElement('label'),check=document.createElement('input');
        label.style.display='block';check.type='checkbox';check.checked=true;
        check.oninput=()=>{f.additional_sources=(f.additional_sources||[]).filter(key=>key!==id);refresh();draw()};
        label.append(check,document.createTextNode(' Remove invalid reference '+id));box.append(label);
      }
      refreshCount();
    }
    function refreshCount(){
      note.textContent=(f.source?1:0)+(f.additional_sources||[]).length+' source features · repeated in feature history order';
    }
    primary.addEventListener('input',()=>{f.source=primary.value;f.additional_sources=(f.additional_sources||[]).filter(id=>id!==f.source);refresh()});
    refresh();
    if(f.type==='linear_pattern'){
      const controls=document.createElement('div');controls.innerHTML='<label><input type="checkbox" id="pattern_second_direction"> Second direction</label>'+
        select('Second axis','pattern_second_axis',axisOptions,f.second_axis||'Y')+
        field('Second direction instances','pattern_second_count',f.second_count??2)+
        field('Second direction spacing','pattern_second_spacing',f.second_spacing??15);
      actions.before(controls);
      const toggle=$('pattern_second_direction');toggle.checked=!!f.second_direction;
      function update(){
        f.second_direction=toggle.checked;f.second_axis=$('pattern_second_axis').value;
        f.second_count=readNumeric('pattern_second_count');f.second_spacing=readNumeric('pattern_second_spacing');
        for(const id of ['pattern_second_axis','pattern_second_count','pattern_second_spacing']){
          $(id).disabled=!toggle.checked;$(id).closest('.field').hidden=!toggle.checked;
        }
      }
      controls.addEventListener('input',update);update();
    }
    const applyBefore=$('apply').onclick;
    $('apply').onclick=()=>{
      const ids=[f.source,...(f.additional_sources||[])];
      if(ids.some(id=>!allowed.has(id))||new Set(ids).size!==ids.length){
        status('Select distinct earlier active pattern sources',true);return;
      }
      applyBefore();
    };
  };
})();

// Pattern axes are native construction references; the displayed line is
// a selection affordance, never a frozen coordinate transform.
(()=>{
    let session=null,hover=null,press=null;
    const pattern=()=>mode==='model'&&['linear_pattern','circular_pattern'].includes(draft?.type);
    const active=()=>pattern()&&session?.f===draft&&session.base===model;
    const rows=f=>{
        const eligible=new Set(earlierFeatures(f).filter(x=>x.type==='datum_axis').map(x=>x.id));
        return (committedGeometry().construction||[]).filter(x=>x.kind==='axis'&&eligible.has(x.id));
    };
    function guides(){
        if(!active()||session.kind!=='datum')return [];
        const data=committedGeometry(),span=Math.max(25.4,...(data.properties?.bounds||[]))*0.75;
        return rows(draft).map(row=>{
            const ends=[-span,span].map(t=>project(row.origin.map((v,i)=>v+t*row.direction[i])));
            return {id:row.id,a:ends[0],b:ends[1]};
        });
    }
    function nearest(p){
        const hits=[];
        for(const g of guides()){
            const dx=g.b[0]-g.a[0],dy=g.b[1]-g.a[1],n=dx*dx+dy*dy;
            if(n<4)continue;
            const t=Math.max(0,Math.min(1,((p[0]-g.a[0])*dx+(p[1]-g.a[1])*dy)/n));
            const d=Math.hypot(p[0]-g.a[0]-t*dx,p[1]-g.a[1]-t*dy);
            if(d<=9)hits.push({id:g.id,d});
        }
        hits.sort((a,b)=>a.d-b.d);
        return hits.length&&(!hits[1]||hits[1].d-hits[0].d>1)?hits[0].id:null;
    }
    function solidHit(p){
        if(!active()||session.kind==='datum')return null;
        const data=selectionGeometry(),index=window.ezcadNativePickIndex;
        if(!index||session.data!==data)return null;
        if(session.kind==='edge'){
            const hits=index.edges(p,data,{through:false,tolerance:9}).filter(h=>h.ref.kind==='LINE');
            if(!hits.length||hits[1]&&Math.abs(hits[0].d-hits[1].d)<1)return null;
            return {kind:'edge',i:hits[0].i,ref:hits[0].ref,path:hits[0].path};
        }
        const hit=index.faces(p,data)[0];
        if(!hit||hit.face.ref.kind!=='CYLINDER'||!hit.face.pattern_axis)return null;
        return {kind:'face',i:hit.i,ref:hit.face.ref,face:hit.face};
    }
    const prior=renderForm;renderForm=function(){
        prior();session=hover=press=null;
        if(!pattern())return;
        const f=draft,earlier=earlierFeatures(f).filter(x=>x.type==='datum_axis');
        for(const [key,fieldId] of [['axis','f_axis'],['second_axis','pattern_second_axis']]){
            const field=$(fieldId);if(!field)continue;
            const label=field.closest('.field');
            const panel=document.createElement('div');panel.id='pattern_'+key+'_reference';
            panel.innerHTML=select(key==='axis'?'Direction / rotation axis':'Second direction reference','pattern_'+key+'_ref',
                [['','Principal axis'],...earlier.map(row=>[row.id,row.name||row.id])],f[key+'_ref']||'');
            const ref=panel.querySelector('select');
            if(f[key+'_ref']&&!earlier.some(row=>row.id===f[key+'_ref']))ref.append(new Option('Missing axis (reselect)',f[key+'_ref']));
            ref.value=f[key+'_ref']||'';
            const button=document.createElement('button');button.type='button';button.id='pattern_pick_'+key;button.textContent='Pick construction axis in viewport';panel.append(button);
            const edge=document.createElement('button');edge.type='button';edge.id='pattern_pick_'+key+'_edge';edge.textContent='Pick straight solid edge';
            const cylinder=document.createElement('button');cylinder.type='button';cylinder.id='pattern_pick_'+key+'_cylinder';cylinder.textContent='Pick cylindrical face';
            const selectedNote=document.createElement('p');selectedNote.id='pattern_'+key+'_geometry_note';
            const clear=document.createElement('button');clear.type='button';clear.textContent='Clear solid reference';clear.id='pattern_clear_'+key+'_geometry';
            const reverse=document.createElement('button');reverse.type='button';reverse.id='pattern_reverse_'+key;reverse.textContent='Reverse direction';
            reverse.onclick=()=>{
                const input=$(key==='second_axis'?'pattern_second_spacing':f.type==='circular_pattern'?'f_angle':'f_spacing');
                if(!input||input.disabled)return;
                const raw=input.value.trim();
                if(raw.startsWith('=')){
                    if(!raw.slice(1).trim())return;
                    input.value='=-('+raw.slice(1)+')';
                }else{
                    const n=input.dataset.length==='1'?parseLength(raw):Number(raw);
                    if(!raw||!Number.isFinite(n)||n===0){status('Enter a valid nonzero pattern distance or angle',true);return}
                    input.value=String(Number((input.dataset.length==='1'?-n/lengthScale():-n).toPrecision(14)));
                }
                input.dispatchEvent(new Event('input',{bubbles:true}));draw();
            };
            panel.append(edge,cylinder,selectedNote,clear,reverse);
            label.after(panel);
            const sync=()=>{
                const enabled=key==='axis'||!!$('pattern_second_direction')?.checked;
                panel.hidden=!enabled;ref.disabled=!enabled;button.disabled=!enabled||!rows(f).length;
                const geometry=f[key+'_geometry'];
                edge.disabled=cylinder.disabled=!enabled||!committedGeometry().properties;
                selectedNote.textContent=geometry?(geometry.kind==='edge'?'Straight edge selected':'Cylindrical face selected'):'';
                selectedNote.hidden=clear.hidden=!geometry;
                field.disabled=!enabled||!!ref.value||!!geometry;
                label.hidden=!enabled||!!ref.value||!!geometry;
            };
            ref.oninput=()=>{delete f[key+'_geometry'];if(ref.value)f[key+'_ref']=ref.value;else delete f[key+'_ref'];sync();draw()};
            clear.onclick=()=>{delete f[key+'_geometry'];sync();$('form').dispatchEvent(new Event('input',{bubbles:true}));draw()};
            button.onclick=()=>{session={f,base:model,key,ref,kind:'datum'};hover=null;status('Click a displayed construction axis');draw()};
            async function beginSolid(kind){
                const base=model;session=hover=null;
                if(model.features.some(row=>row.id===f.id)&&!hasSelectionInput()){
                    if(!await loadSelectionInput(f))return;
                }
                if(draft!==f||model!==base||!panel.isConnected||(key==='second_axis'&&!$('pattern_second_direction')?.checked))return;
                session={f,base,key,ref,kind,data:selectionGeometry(),sync};
                status(kind==='edge'?'Click a visible straight edge':'Click a visible cylindrical face');draw();
            }
            edge.onclick=()=>beginSolid('edge');cylinder.onclick=()=>beginSolid('face');
            if(key==='second_axis')$('pattern_second_direction')?.addEventListener('input',()=>{if(!$('pattern_second_direction').checked&&session?.key===key){session=hover=null}sync();draw()});
            sync();
        }
    };
    window.addEventListener('pointerdown',e=>{
        press=active()&&e.target===c&&e.button===0&&!keyMode&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey?loc(e):null;
    },true);
    window.addEventListener('pointermove',e=>{
        if(!active()||e.target!==c||e.buttons||keyMode)return;
        const hit=session.kind==='datum'?nearest(loc(e)):solidHit(loc(e));
        if((typeof hit==='string'?hit:hit?.i)!==(typeof hover==='string'?hover:hover?.i)){hover=hit;draw()}
    },true);
    c.addEventListener('pointerleave',()=>{if(hover){hover=null;draw()}});
    c.addEventListener('pointercancel',()=>press=null);
    window.addEventListener('click',e=>{
        const p=press;press=null;
        if(!p||!active()||e.target!==c||e.button!==0||keyMode||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey)return;
        const q=loc(e);if(Math.hypot(q[0]-p[0],q[1]-p[1])>4)return;
        e.preventDefault();e.stopImmediatePropagation();
        if(session.kind!=='datum'){
            const hit=solidHit(q);if(!hit){status('Pick an unambiguous visible edge or cylindrical face',true);return}
            const {f,key,ref,sync}=session;session=hover=null;
            delete f[key+'_ref'];f[key+'_geometry']={kind:hit.kind,ref:copy(hit.ref)};
            ref.value='';sync();$('form').dispatchEvent(new Event('input',{bubbles:true}));status('Solid pattern axis selected');draw();return;
        }
        const id=nearest(q);if(!id){status('Pick an unambiguous construction axis or use the reference list',true);return}
        const ref=session.ref;session=hover=null;ref.value=id;ref.dispatchEvent(new Event('input',{bubbles:true}));status('Pattern axis selected');draw();
    },true);
    const drawBefore=draw;draw=function(){
        drawBefore();if(!active())return;
        ctx.save();try{
            for(const g of guides())line(g.a,g.b,g.id===hover?'#ffffff':'#69c4ed',g.id===hover?3:2);
            if(hover?.kind==='edge'){const pts=hover.path.map(p=>project(p));for(let i=1;i<pts.length;i++)line(pts[i-1],pts[i],'#ffffff',3)}
            if(hover?.kind==='face'){
                const f=hover.face;ctx.fillStyle='#69c4ed55';
                for(const t of f.triangles){ctx.beginPath();t.forEach((i,j)=>{const p=project(f.vertices[i]);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.fill()}
                const {origin,direction}=f.pattern_axis,span=Math.max(25.4,...(selectionGeometry().properties?.bounds||[]));
                const ends=[-span,span].map(t=>project(origin.map((v,i)=>v+t*direction[i])));line(ends[0],ends[1],'#ffffff',2);
            }
        }finally{ctx.restore()}
    };
})();

// Reuse the sketch editor's curve samplers; this is selection geometry only.
function nativeSectionOutlines(sk){
    const x=sk.x||0,y=sk.y||0,w=sk.w,h=sk.h,rotation=(sk.rotation||0)*Math.PI/180;
    const transform=p=>[x+p[0]*Math.cos(rotation)-p[1]*Math.sin(rotation),y+p[0]*Math.sin(rotation)+p[1]*Math.cos(rotation)];
    let paths=[];
    if(sk.kind==='rectangle'&&w>0&&h>0)paths=[[[x-w/2,y-h/2],[x+w/2,y-h/2],[x+w/2,y+h/2],[x-w/2,y+h/2]]];
    else if(sk.kind==='circle'&&sk.r>0)paths=[sampledRegionLoop({circle:[x,y,sk.r]})];
    else if(sk.kind==='ellipse'&&w>0&&h>0)paths=[sampledRegionLoop({ellipse:[x,y,w/2,h/2,sk.rotation||0]})];
    else if(sk.kind==='slot'&&w>h&&h>0){
        const r=h/2,c=(w-h)/2,p=[];
        for(let i=0;i<=32;i++){const a=-Math.PI/2+i*Math.PI/32;p.push([c+r*Math.cos(a),r*Math.sin(a)])}
        for(let i=0;i<=32;i++){const a=Math.PI/2+i*Math.PI/32;p.push([-c+r*Math.cos(a),r*Math.sin(a)])}
        paths=[p.map(transform)];
    }else if(sk.kind==='spline'&&sk.spline_poles?.length>=4)paths=[samplePeriodicSpline(sk.spline_poles)];
    else if(sk.kind==='polygon'&&sk.points?.length>=3)paths=[sk.points,...(sk.holes||[])];
    else if(sk.kind==='regions'){
        for(const row of sk.regions||[])for(const loop of [row.outer,...(row.holes||[])]){
            try{if(loop)paths.push(sampledRegionLoop(loop))}catch{}
        }
    }
    return paths.filter(p=>Array.isArray(p)&&p.length>=3&&p.every(q=>Array.isArray(q)&&q.length===2&&q.every(Number.isFinite)));
}
// Graphical section selection uses the existing native sketch IDs and
// resolved frame receipts. The projected outlines are only hit affordances.
(()=>{
    let session=null,hover=null,press=null;
    const active=()=>session&&session.f===draft&&session.base===model&&mode==='model'&&session.field.isConnected;
    function outlines(){
        if(!active())return [];
        const data=committedGeometry(),eligible=new Set(earlierFeatures(draft).filter(x=>x.type==='sketch').map(x=>x.id));
        const rows=[];
        for(const opt of session.field.options){
            if(!eligible.has(opt.value)||!opt.value)continue;
            const raw=model.features.find(x=>x.id===opt.value),resolved=data.sketch_frames?.[raw.id],sk={...raw,...(resolved||{})};
            const frame=resolved?.origin&&resolved.normal?resolved:currentConstructionFrame(raw);
            if(!frame?.origin||!frame.x_dir||!frame.y_dir)continue;
            const paths=nativeSectionOutlines(sk);
            for(const path of paths){const pts=path.concat([path[0]]).map(p=>project(frame.origin.map((v,i)=>v+p[0]*frame.x_dir[i]+p[1]*frame.y_dir[i])));rows.push({id:raw.id,pts})}
        }
        return rows;
    }
    function nearest(p){
        const best=new Map();
        for(const row of outlines())for(let i=1;i<row.pts.length;i++){
            const a=row.pts[i-1],b=row.pts[i],dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;if(n<1e-8)continue;
            const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n));
            const d=Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);
            if(d<=9&&d<(best.get(row.id)??Infinity))best.set(row.id,d);
        }
        const hits=[...best].sort((a,b)=>a[1]-b[1]);
        return hits.length&&(!hits[1]||hits[1][1]-hits[0][1]>1)?hits[0][0]:null;
    }
    const prior=renderForm;renderForm=function(){
        prior();session=hover=press=null;
        if(!draft||!['sweep','loft'].includes(draft.type))return;
        const f=draft,ids=f.type==='sweep'?['f_sketch']:['f_section_a','f_section_b','f_section_c'];
        for(const id of ids){
            const field=$(id);if(!field)continue;
            const b=document.createElement('button');b.type='button';b.id='native_pick_'+id;b.textContent=id==='f_sketch'?'Pick sweep profile':'Pick section '+id.at(-1).toUpperCase();
            b.onclick=()=>{session={f,base:model,field};hover=null;status('Click a displayed sketch outline');draw()};field.closest('.field').after(b);
        }
    };
    window.addEventListener('pointerdown',e=>{press=active()&&e.target===c&&e.button===0&&!keyMode&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey?loc(e):null},true);
    window.addEventListener('pointermove',e=>{if(active()&&e.target===c&&!e.buttons&&!keyMode){const h=nearest(loc(e));if(h!==hover){hover=h;draw()}}},true);
    c.addEventListener('pointerleave',()=>{if(hover){hover=null;draw()}});
    c.addEventListener('pointercancel',()=>press=null);
    window.addEventListener('click',e=>{
        const start=press;press=null;if(!start||!active()||e.target!==c||e.button!==0||keyMode||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey)return;
        const p=loc(e);if(Math.hypot(p[0]-start[0],p[1]-start[1])>4)return;
        e.preventDefault();e.stopImmediatePropagation();
        const id=nearest(p);if(!id){status('Select an unambiguous sketch outline or use the list',true);return}
        const field=session.field;
        if(draft.type==='loft'&&['f_section_a','f_section_b','f_section_c'].some(k=>k!==field.id&&$(k)?.value===id)){status('Loft sections must be distinct',true);return}
        session=hover=null;field.value=id;field.dispatchEvent(new Event('input',{bubbles:true}));status('Profile selected');draw();
    },true);
    const drawBefore=draw;draw=function(){
        drawBefore();if(!active())return;ctx.save();try{for(const row of outlines())for(let i=1;i<row.pts.length;i++)line(row.pts[i-1],row.pts[i],hover===row.id?'#ffffff':session.field.value===row.id?'#bcf36b':'#69c4ed',hover===row.id?3:2)}finally{ctx.restore()}
    };
})();

// Pick the actual construction point rather than entering endpoint coordinates.
(()=>{
  let pick=null,hover=null,press=null;
  const active=()=>mode==='model'&&draft?.type==='loft'&&draft===pick;
  const points=()=>{const options=new Set([...($('f_loft_point')?.options||[])].map(o=>o.value));return (mesh.construction||[]).filter(x=>x.kind==='point'&&options.has(x.id))};
  const hit=e=>{
    const p=loc(e),matches=points().map(row=>{const q=project(row.position);return {row,d:Math.hypot(q[0]-p[0],q[1]-p[1])}}).filter(x=>x.d<=10).sort((a,b)=>a.d-b.d);
    return matches.length&&!(matches[1]&&Math.abs(matches[1].d-matches[0].d)<1)?matches[0].row:null;
  };
  const render=renderForm;renderForm=function(){
    render();
    if(pick!==draft){pick=hover=press=null}
    if(draft?.type!=='loft'||!$('f_loft_point'))return;
    const f=draft,b=document.createElement('button');b.type='button';b.id='loft_pick_point';b.textContent='Pick end point in viewport';
    b.disabled=!points().length;
    b.onclick=()=>{pick=f;hover=null;status('Click a construction point to terminate the loft');draw()};
    $('f_loft_point').closest('.field').after(b);
  };
  c.addEventListener('pointerdown',e=>{press=active()&&e.button===0&&!keyMode&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey?loc(e):null},true);
  c.addEventListener('pointermove',e=>{if(active()&&!e.buttons&&!keyMode){const h=hit(e);if(h!==hover){hover=h;draw()}}},true);
  c.addEventListener('pointerleave',()=>{if(hover){hover=null;draw()}});
  c.addEventListener('pointercancel',()=>press=null);
  c.addEventListener('click',e=>{
    const p=press;press=null;if(!p||!active()||keyMode||e.button!==0||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey)return;
    const q=loc(e);if(Math.hypot(q[0]-p[0],q[1]-p[1])>4)return;
    const row=hit(e);if(!row)return;
    e.preventDefault();e.stopImmediatePropagation();
    const field=$('f_loft_point');field.value=row.id;pick=hover=null;
    field.dispatchEvent(new Event('input',{bubbles:true}));status('Loft end point selected');draw();
  },true);
  const prior=draw;draw=function(){
    prior();if(!active())return;
    ctx.save();try{for(const row of points()){
      const [x,y]=project(row.position);
      ctx.fillStyle=hover?.id===row.id?'#ffffff':'#bcf36b';ctx.beginPath();ctx.arc(x,y,6,0,2*Math.PI);ctx.fill();
    }}finally{ctx.restore()}
  };
})();


// Native open line: use the established sketch plane and transaction, not a closed polygon.
(()=>{
    const active=()=>mode==='sketch'&&draft?.type==='sketch'&&draft.kind==='open_line';
    for(const id of ['open_line_ax','open_line_ay','open_line_bx','open_line_by'])lengthFieldIds.add(id);
    const original=renderForm;
    renderForm=function(){
        original();
        if(active()){
            const f=draft,host=$('form'),p=f.points||[];
            host.innerHTML='<h3>'+escape(f.name)+'</h3><p>Open line for Rib. Click two endpoints; then drag either endpoint or edit its coordinates.</p>'+
                ['a','b'].map((name,i)=>['x','y'].map((axis,j)=>field('Endpoint '+name.toUpperCase()+' '+axis.toUpperCase(),'open_line_'+name+axis,p[i]?.[j]??0)).join('')).join('')+
                '<div class="actions"><button class="primary" id="apply">Finish Sketch</button><button id="cancel">Cancel</button></div>';
            const refresh=()=>{$('finish_sketch').disabled=$('apply').disabled=(f.points?.length!==2||Math.hypot(f.points[0][0]-f.points[1][0],f.points[0][1]-f.points[1][1])<1e-7)};
            host.querySelectorAll('input').forEach(el=>el.onchange=()=>{
                const next=['a','b'].map(name=>['x','y'].map(axis=>readNumeric('open_line_'+name+axis)));
                if(next.flat().every(Number.isFinite)){f.points=next;refresh();draw()}
            });
            $('apply').onclick=()=>{if(!$('apply').disabled)apply(copy(f))};$('cancel').onclick=cancel;refresh();return;
        }
        if(draft?.type==='rib'){
            const f=draft,host=$('form'),earlier=earlierFeatures(f).filter(x=>x.type==='sketch'&&x.kind==='open_line');
            const options=[['','Manual legacy endpoints'],...earlier.map(x=>[x.id,x.name])];
            if(f.sketch&&!earlier.some(x=>x.id===f.sketch))options.push([f.sketch,'Missing open sketch (reselect)']);
            const existing=model.features.some(row=>row.id===f.id);
            const initial=f.sketch??(existing?'':earlier.find(x=>x.id===selected)?.id??earlier.at(-1)?.id??'');
            host.insertAdjacentHTML('afterbegin',select('Open sketch','reinforce_sketch',options,initial));
            function sync(){
                const id=$('reinforce_sketch').value;
                f.sketch=id;
                for(const key of ['reinforce_plane','reinforce_datum','f_offset','reinforce_segments']){
                    const el=$(key);if(el){el.disabled=!!id;el.closest('.field').hidden=!!id}
                }
                draw();
            }
            $('reinforce_sketch').oninput=sync;sync();
        }
    };
    const start=startSketch;startSketch=function(kind){
        if(kind!=='open_line')return start(kind);
        if(draft?.type!=='sketch'||mode!=='sketch'){status('Select a sketch plane first',true);return}
        if(draft.kind&&draft.kind!=='open_line'&&!confirm('Replace the current sketch profile?'))return;
        if(draft.kind==='open_line')return;
        draft={...draft,kind:'open_line',points:[]};points=[];cursor=null;renderForm();draw();
    };
    const old=drawSketch;drawSketch=function(){
        if(!active())return old();
        const f=draft;draft=null;try{old()}finally{draft=f}
        const ps=f.points.map(sketchProject);
        if(ps.length===2)line(ps[0],ps[1],'#bcf36b',2);
        for(const p of ps){ctx.fillStyle='#bcf36b';ctx.fillRect(p[0]-4,p[1]-4,8,8)}
    };
    let gesture=null;
    window.addEventListener('pointerdown',e=>{
        if(!active()||e.target!==c||e.button!==0||keyMode||e.shiftKey||e.ctrlKey||e.metaKey||e.altKey)return;
        e.preventDefault();e.stopImmediatePropagation();c.focus();
        const p=loc(e),f=draft;
        if(f.points.length===2){
            const index=f.points.findIndex(row=>{const q=sketchProject(row);return Math.hypot(q[0]-p[0],q[1]-p[1])<=10});
            if(index>=0){gesture={f,index,id:e.pointerId,old:copy(f.points)};c.setPointerCapture(e.pointerId)}
        }else{f.points.push(sketchUnproject(...p));renderForm();draw()}
    },true);
    window.addEventListener('pointermove',e=>{
        if(!gesture||gesture.f!==draft||gesture.id!==e.pointerId)return;
        e.stopImmediatePropagation();draft.points[gesture.index]=sketchUnproject(...loc(e));draw()
    },true);
    for(const event of ['pointerup','pointercancel'])window.addEventListener(event,e=>{
        if(!gesture||gesture.id!==e.pointerId)return;
        e.stopImmediatePropagation();const g=gesture;gesture=null;
        if(draft===g.f){if(event==='pointercancel')draft.points=g.old;renderForm();draw()}
    },true);
})();


// Native sweep guide selection. All guides are in the selected profile's local
// frame, matching the same transform used by sweep_profile in the kernel.
(()=>{
    let session=null,hover=null,press=null;
    const active=()=>session&&session.f===draft&&session.base===model&&mode==='model'&&draft.type==='sweep';
    function guides(){
        if(!active())return [];
        const f=session.f,sk=model.features.find(x=>x.id===f.sketch);
        if(!sk)return [];
        const resolved=session.frames?.[sk.id],frame=resolved?.origin?resolved:currentConstructionFrame(sk);
        if(!frame?.origin||!frame.x_dir||!frame.y_dir||!frame.normal)return [];
        const profile={...sk,...resolved};
        const centered=['rectangle','circle','ellipse','slot'].includes(profile.kind);
        const ox=centered?profile.x||0:0,oy=centered?profile.y||0:0;
        const world=p=>frame.origin.map((v,i)=>v+(p[0]+ox)*frame.x_dir[i]+(p[1]+oy)*frame.y_dir[i]+p[2]*frame.normal[i]);
        return session.rows.map(row=>({id:row.id,points:row.points.map(p=>project(world(p)))}));
    }
    function nearest(p){
        const hits=[];
        for(const row of guides()){
            let d=Infinity;
            for(let i=1;i<row.points.length;i++){
                const a=row.points[i-1],b=row.points[i],dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
                if(n<1e-8)continue;
                const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n));
                d=Math.min(d,Math.hypot(p[0]-a[0]-dx*t,p[1]-a[1]-dy*t));
            }
            if(d<=9)hits.push({id:row.id,d});
        }
        hits.sort((a,b)=>a.d-b.d);
        return hits.length&&!(hits[1]&&Math.abs(hits[1].d-hits[0].d)<1)?hits[0].id:null;
    }
    const render=renderForm;renderForm=function(){
        render();
        if(!active()){session=null;hover=null;press=null}
        if(draft?.type!=='sweep'||!$('f_path_id'))return;
        const f=draft,field=$('f_path_id'),earlier=earlierFeatures(f).filter(row=>row.type==='path');
        field.replaceChildren(new Option('Inline coordinates',''),...earlier.map(row=>new Option(row.name||row.id,row.id)));
        if(f.path_id&&!earlier.some(row=>row.id===f.path_id))field.append(new Option('Missing path (reselect)',f.path_id));
        field.value=f.path_id||'';
        const button=document.createElement('button');button.id='sweep_pick_path';button.type='button';button.textContent='Pick sweep path in viewport';
        button.disabled=!earlier.length;
        button.onclick=()=>{
            session={f,base:model,frames:mesh.sketch_frames,rows:earlier.filter(row=>mesh.path_guides?.[row.id]).map(row=>({id:row.id,points:mesh.path_guides[row.id]}))};
            hover=null;status('Click a displayed path away from overlapping guide segments');draw();
        };
        field.closest('.field').after(button);
        function sync(){
            for(const id of ['f_path','f_curve']){const el=$(id);if(el){el.disabled=!!field.value;el.closest('.field').hidden=!!field.value}}
        }
        field.addEventListener('input',sync);sync();
    };
    window.addEventListener('pointerdown',e=>{press=active()&&e.target===c&&e.button===0&&!keyMode&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey?loc(e):null},true);
    window.addEventListener('pointermove',e=>{
        if(!active()||e.target!==c||e.buttons||keyMode)return;
        const id=nearest(loc(e));if(id!==hover){hover=id;draw()}
    },true);
    c.addEventListener('pointerleave',()=>{if(hover){hover=null;draw()}});
    c.addEventListener('pointercancel',()=>press=null);
    window.addEventListener('click',e=>{
        const p=press;press=null;
        if(!p||!active()||e.target!==c||e.button!==0||keyMode||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey)return;
        const q=loc(e);if(Math.hypot(p[0]-q[0],p[1]-q[1])>4)return;
        const id=nearest(q);if(!id){status('Select an unambiguous guide segment or use the path list',true);return}
        e.preventDefault();e.stopImmediatePropagation();
        const field=$('f_path_id');field.value=id;session=hover=null;field.dispatchEvent(new Event('input',{bubbles:true}));status('Sweep path selected');draw();
    },true);
    const prior=draw;draw=function(){
        prior();if(!active())return;
        ctx.save();try{for(const row of guides()){
            const color=hover===row.id?'#ffffff':draft.path_id===row.id?'#bcf36b':'#69c4ed';
            for(let i=1;i<row.points.length;i++)line(row.points[i-1],row.points[i],color,hover===row.id?3:2);
        }}finally{ctx.restore()}
    };
})();

// Command-local selection through solid geometry. Native edge references,
// not tessellation indices, are persisted. Screen samples are hit targets only.
(()=>{
  let hover=null,press=null,menu=null,menuDraft=null;
  const active=()=>mode==='model'&&['fillet','chamfer','shell'].includes(draft?.type);
  // Missing entries inherit the default; an explicitly invalid entry must not.
  const radiusAt=(f,i)=>Object.hasOwn(f.edge_radii||[],i)?f.edge_radii[i]:f.size;
  const canPick=()=>active()&&(!model.features.some(f=>f.id===draft.id)||hasSelectionInput());
  // Navigation must not auto-arm its fallback edge handler for these commands.
  // An explicitly armed navigation tool (Look At / Zoom Selected) remains free
  // to consume its own gesture; only automatic feature picking is exclusive.
  window.ezcadOwnsFeatureEdgePick=()=>active()&&['fillet','chamfer'].includes(draft.type);

  const notify=()=> $('form').dispatchEvent(new Event('input',{bubbles:true}));
  function closeMenu(){menu?.remove();menu=null;menuDraft=null}
  // Cache projected edges and face bounds until the geometry or camera changes.
  let cache=null;
  const bounds=pts=>pts.reduce((b,p)=>[Math.min(b[0],p[0]),Math.min(b[1],p[1]),Math.max(b[2],p[0]),Math.max(b[3],p[1])],[Infinity,Infinity,-Infinity,-Infinity]);
  const contains=(b,x,y,m=0)=>x>=b[0]-m&&x<=b[2]+m&&y>=b[1]-m&&y<=b[3]+m;
  function projectedIndex(data){
    const key=JSON.stringify([W(),H(),view.zoom,view.px,view.py,view.center,basis()]);
    if(cache?.data===data&&cache.key===key)return cache;
    const b=basis(),edges=(data.edges||[]).map((path,i)=>{
      const points=path.slice(),meta=data.edge_curve_samples?.[i],fractions=meta?.fractions?.slice()||[];
      if(meta?.closed&&points.length>1&&Math.hypot(...sub(points[0],points.at(-1)))>1e-9){
        points.push(points[0]);fractions.push(1);
      }
      const pts=points.map(p=>project(p,b));return {i,pts,box:bounds(pts),fractions,points};
    });
    const faces=(data.face_meshes||[]).map((face,i)=>{
      const pts=face.vertices.map(p=>project(p,b));
      return {i,face,box:bounds(pts),triangles:face.triangles.map(t=>t.map(i=>pts[i]))};
    });
    return cache={data,key,edges,faces};
  }
  function frontDepth(index,x,y){
    let z=-Infinity;
    for(const face of index.faces){
      if(!contains(face.box,x,y,.5))continue;
      for(const t of face.triangles)z=Math.max(z,bary(...t,x,y));
    }
    return z;
  }
  function openingFace(p,data){
    let z=-Infinity,hit=null;
    for(const row of projectedIndex(data).faces){
      if(!contains(row.box,p[0],p[1],.5))continue;
      for(const t of row.triangles){const d=bary(...t,p[0],p[1]);if(d>z){z=d;hit=row.face}}
    }
    return hit;
  }
  function candidates(p,data,through=true,tolerance=9){
    const hits=[],index=projectedIndex(data);
    for(const {i,pts,box,fractions,points} of index.edges){
      if(!contains(box,p[0],p[1],tolerance))continue;
      let best=null;
      for(let j=1;j<pts.length;j++){
        const a=pts[j-1],b=pts[j],dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
        if(n<1e-8)continue;
        const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n));
        const x=a[0]+t*dx,y=a[1]+t*dy,d=Math.hypot(p[0]-x,p[1]-y),z=a[2]+t*(b[2]-a[2]);
        if(d<=tolerance&&(!best||d<best.d)){
          best={i,d,z,x,y};
          if(fractions.length===pts.length)best.fraction=fractions[j-1]+t*(fractions[j]-fractions[j-1]);
        }
      }
      if(!best||!data.edge_refs?.[i])continue;
      best.hidden=best.z<frontDepth(index,best.x,best.y)-Math.max(.2,1/view.zoom);
      best.path=points;best.data=data;best.ref=data.edge_refs[i];
      if(through||!best.hidden)hits.push(best);
    }
    // Sort by a stable distance band, then visibility and depth.
    return hits.sort((a,b)=>Math.floor(a.d)-Math.floor(b.d)||Number(a.hidden)-Number(b.hidden)||b.z-a.z||a.d-b.d||a.i-b.i);
  }
  // Shared screen-hit service: native references always come from the
  // source receipt supplied by the calling command, never from a preview.
  window.ezcadNativePickIndex=Object.freeze({
    edges:(p,data=selectionGeometry(),options={})=>candidates(p,data,options.through!==false,options.tolerance??9),
    faces:(p,data=selectionGeometry())=>{
      const hits=[];
      for(const row of projectedIndex(data).faces){
        if(!contains(row.box,p[0],p[1],.5))continue;
        let z=-Infinity;for(const t of row.triangles)z=Math.max(z,bary(...t,...p));
        if(Number.isFinite(z))hits.push({i:row.i,face:row.face,z,data});
      }
      return hits.sort((a,b)=>b.z-a.z||a.i-b.i);
    },
    depth:(p,data=selectionGeometry())=>frontDepth(projectedIndex(data),...p)
  });
  function refresh(){
    if(!active())return;
    const f=draft,n=$('selection_hint');
    if(n)n.textContent=f.type==='shell'?(f.face_refs?.length??(f.face_ref?1:0))+' opening faces selected':(f.edge_refs?.length||0)+' edges selected';
    if($('shell_multi_note'))$('shell_multi_note').textContent='Click faces to toggle openings; clear selection to restore the default opening.';
    const box=$('individual_radii');
    if(box){
      box.replaceChildren();box.hidden=f.fillet_mode!=='individual';
      if(!box.hidden){
        f.edge_radii=(f.edge_refs||[]).map((_,i)=>radiusAt(f,i));
        (f.edge_refs||[]).forEach((r,i)=>{
          const row=document.createElement('div'),id='individual_radius_'+i;lengthFieldIds.add(id);row.innerHTML=field('Edge '+(i+1)+' radius',id,f.edge_radii[i]??0);
          const input=row.querySelector('input');input.dataset.length='1';input.value=f.edge_radii[i]===null?'':displayLength(f.edge_radii[i]);
          input.oninput=()=>{const v=input.value.trim()?parseLength(input.value):NaN;f.edge_radii[i]=Number.isFinite(v)&&v>0?v:null;input.setAttribute('aria-invalid',String(f.edge_radii[i]===null))};
          input.setAttribute('aria-invalid',String(f.edge_radii[i]===null));
          row.onpointerenter=()=>{const data=selectionGeometry(),idx=data.edge_refs.findIndex(x=>same(x,r));if(idx>=0){hover={i:idx,hidden:false};draw()}};
          row.onpointerleave=()=>{hover=null;draw()};box.append(row);
        });
      }
    }
    const faceBox=$('chamfer_adjacent_faces');
    if(faceBox){
      faceBox.replaceChildren();faceBox.hidden=f.chamfer_mode!=='two_distance';
      if(!faceBox.hidden){
        const data=selectionGeometry(),idx=f.edge_refs?.length===1?data.edge_refs?.findIndex(r=>same(r,f.edge_refs[0])):-1;
        const adjacent=(data.face_meshes||[]).filter(row=>row.ref.kind==='PLANE'&&row.edge_indices?.includes(idx));
        adjacent.forEach((row,i)=>{
          const b=document.createElement('button');b.type='button';b.textContent='Reference face '+(i+1)+' · '+row.ref.center.map(v=>Number((v/lengthScale()).toPrecision(4))).join(', ');
          b.setAttribute('aria-pressed',String(same(row.ref,f.chamfer_face)));
          b.onpointerenter=b.onfocus=()=>{hover={face:row};draw()};b.onpointerleave=b.onblur=()=>{hover=null;draw()};
          b.onclick=()=>{f.chamfer_face=copy(row.ref);hover=null;$('chamfer_face_note').textContent='Reference face selected';refresh();notify();draw()};
          faceBox.append(b);
        });
        if(adjacent.length!==2)faceBox.append(document.createTextNode(' Select one edge with two planar adjacent faces.'));
      }
    }
  }
  function toggleEdge(hit){
    const f=draft,data=selectionGeometry();if(hit.data!==data){closeMenu();hover=null;draw();return}const r=data.edge_refs[hit.i];if(!r)return;
    const refs=f.edge_refs||[],radii=refs.map((_,i)=>radiusAt(f,i)),i=refs.findIndex(x=>same(x,r));
    const chain=f.select_tangent_chain&&f.fillet_mode!=='variable'&&f.chamfer_mode!=='two_distance'?(data.tangent_edge_groups||[]).find(g=>g.includes(hit.i))||[hit.i]:[hit.i];
    const members=chain.map(k=>data.edge_refs[k]).filter(Boolean);
    if(i>=0){for(const ref of members){const k=refs.findIndex(x=>same(x,ref));if(k>=0){refs.splice(k,1);radii.splice(k,1)}}}
    else for(const ref of members){if(!refs.some(x=>same(x,ref))){refs.push(copy(ref));radii.push(f.size)}}
    f.edge_refs=refs;f.edge_radii=radii;
    if(f.type==='chamfer')delete f.chamfer_face;
    closeMenu();refresh();notify();draw();return true;
  }
  // If a shared selection menu supplies an edge, route the mutation through
  // this same handler instead of directly modifying edge_refs. The parallel
  // radius array, chamfer reference and exact-preview notification stay atomic.
  window.ezcadToggleFeatureEdge=(data,index)=>{
    if(!window.ezcadOwnsFeatureEdgePick()||!canPick()||data!==selectionGeometry()||!Number.isInteger(index)||!data.edge_refs?.[index])return false;
    return toggleEdge({data,i:index})===true;
  };
  function showMenu(e,hits){
    closeMenu();menuDraft=draft;menu=document.createElement('div');menu.id='edge_select_other';
    menu.style.cssText='position:fixed;z-index:10005;background:#20272c;border:1px solid #62747e;border-radius:5px;padding:6px;display:grid;gap:3px;max-height:45vh;overflow:auto;color:#dce5e8';
    menu.setAttribute('role','group');menu.setAttribute('aria-label','Select Other edge');
    const heading=document.createElement('small');heading.textContent='Select Other · edges under cursor';menu.append(heading);
    hits.forEach((hit,i)=>{
      const b=document.createElement('button');b.type='button';b.dataset.edgeIndex=String(hit.i);
      b.textContent=(hit.hidden?'Hidden':'Visible')+' edge '+(i+1)+' · '+selectionGeometry().edge_refs[hit.i].kind;
      b.onpointerenter=b.onfocus=()=>{hover=hit;draw()};
      b.onclick=()=>{if(canPick()&&menuDraft===draft)toggleEdge(hit)};
      menu.append(b);
    });
    document.body.append(menu);
    menu.style.left=Math.max(4,Math.min(e.clientX+12,innerWidth-menu.offsetWidth-8))+'px';
    menu.style.top=Math.max(4,Math.min(e.clientY+12,innerHeight-menu.offsetHeight-8))+'px';
    menu.addEventListener('keydown',e=>{
      const choices=[...menu.querySelectorAll('button')],i=choices.indexOf(document.activeElement);
      if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){
        e.preventDefault();e.stopPropagation();
        choices[e.key==='Home'?0:e.key==='End'?choices.length-1:(i+(e.key==='ArrowDown'?1:-1)+choices.length)%choices.length]?.focus();
      }
    });
    hover=hits[0];menu.querySelector('button')?.focus();draw();
  }
  const priorRender=renderForm;renderForm=function(){
    closeMenu();hover=null;priorRender();if(!active())return;
    const f=draft,host=$('form');
    if(f.type!=='shell'){
      const label=document.createElement('label');label.innerHTML='<input type="checkbox" id="edge_select_through"> Select hidden edges';
      host.insertBefore(label,$('selection_hint')||host.firstChild);
      $('edge_select_through').checked=f.select_through!==false;
      $('edge_select_through').oninput=()=>{f.select_through=$('edge_select_through').checked;hover=null;draw()};
      const tangent=document.createElement('label');tangent.innerHTML='<input type="checkbox" id="edge_tangent_chain"> Select tangent chain';label.after(tangent);
      const toggle=$('edge_tangent_chain');toggle.checked=!!f.select_tangent_chain;
      const syncTangent=()=>{toggle.disabled=f.fillet_mode==='variable'||f.chamfer_mode==='two_distance';tangent.title=toggle.disabled?'Single-edge mode requires one edge':'Expand a picked edge to its native tangent contour'};
      toggle.oninput=()=>{f.select_tangent_chain=toggle.checked;draw()};
      $('fillet_mode')?.addEventListener('change',syncTangent);$('chamfer_mode')?.addEventListener('change',syncTangent);syncTangent();
      if(f.type==='fillet'){
        const box=document.createElement('div');box.id='individual_radii';$('fillet_mode').closest('.field').after(box);
        const stations=document.createElement('div');stations.id='fillet_stations';$('f_end_radius').closest('.field').after(stations);
        function renderStations(){
          stations.replaceChildren();stations.hidden=f.fillet_mode!=='variable';if(stations.hidden)return;
          const title=document.createElement('small');title.textContent='Intermediate radius stations · % along contour';stations.append(title);
          const rows=f.radius_stations||[];
          rows.forEach((row,i)=>{const div=document.createElement('div'),id='fillet_station_radius_'+i;lengthFieldIds.add(id);div.innerHTML=field('Position (%)','fillet_station_position_'+i,row.position==null?'':row.position*100)+field('Radius',id,row.radius);const a=div.querySelector('input'),b=div.querySelectorAll('input')[1];
            a.oninput=()=>{const n=a.value.trim()?Number(a.value)/100:NaN;row.position=Number.isFinite(n)?n:null};b.oninput=()=>{const n=parseLength(b.value);row.radius=Number.isFinite(n)?n:null};
            const remove=document.createElement('button');remove.type='button';remove.textContent='Remove station';remove.onclick=()=>{rows.splice(i,1);renderStations();notify();draw()};div.append(remove);stations.append(div)});
          const add=document.createElement('button');add.type='button';add.id='fillet_add_station';add.textContent='Add radius station';add.disabled=rows.length>=16;add.onclick=()=>{const last=rows.at(-1)?.position??0;f.radius_stations=rows;rows.push({position:(1+last)/2,radius:f.size});renderStations();notify();draw()};stations.append(add);
        }
        $('fillet_mode').addEventListener('change',renderStations);renderStations();
        $('fillet_mode').addEventListener('change',()=>{refresh();notify()});
      }else{
        const box=document.createElement('div');box.id='chamfer_adjacent_faces';$('chamfer_face_note').after(box);
        $('chamfer_mode').addEventListener('change',refresh);
      }
    }
    const clear=$('clear_refs');if(clear){const old=clear.onclick;clear.onclick=()=>{delete f.edge_radii;delete f.chamfer_face;old()}}
    const oldApply=$('apply').onclick;$('apply').onclick=()=>{
      if(f.type!=='shell'&&Array.isArray(f.edge_refs)&&!f.edge_refs.length){status('Select an edge or Clear picked geometry to restore the default selector',true);return}
      if(f.type==='shell'&&Array.isArray(f.face_refs)&&!f.face_refs.length){status('Select an opening face or Clear picked geometry to use default',true);return}
      if(f.type==='fillet'&&f.fillet_mode==='individual'&&(!f.edge_refs?.length||f.edge_radii?.length!==f.edge_refs.length||f.edge_radii.some(v=>!Number.isFinite(v)||v<=0))){status('Select edges and enter positive individual radii',true);return}
      if(f.type==='fillet'&&f.fillet_mode==='variable'&&(f.radius_stations||[]).some((r,i,a)=>!Number.isFinite(r.position)||r.position<=0||r.position>=1||(i&&r.position<=a[i-1].position)||!Number.isFinite(r.radius)||r.radius<=0)){status('Enter increasing station positions between 0 and 100 percent and positive radii',true);return}
      oldApply();
    };
    refresh();
  };
  const priorLoadSelection=loadSelectionInput;loadSelectionInput=async function(f){
    const loaded=await priorLoadSelection(f);
    if(loaded&&active()&&draft===f){closeMenu();hover=null;refresh();draw()}
    return loaded;
  };
  window.addEventListener('pointerdown',e=>{
    if(menu&&!menu.contains(e.target)){closeMenu();hover=null;draw()}
    press=canPick()&&e.target===c&&e.button===0&&!keyMode&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey?loc(e):null;
  },true);
  window.addEventListener('pointermove',e=>{
    if(!canPick()||e.target!==c||e.buttons||keyMode||menu)return;
    if(draft.type==='shell'){
      const face=openingFace(loc(e),selectionGeometry());
      if(face!==(hover?.face||null)){hover=face?{face}:null;draw()}
      return;
    }
    const next=candidates(loc(e),selectionGeometry(),$('edge_select_through')?.checked!==false)[0]||null;
    if(next?.data!==hover?.data||next?.i!==hover?.i||next?.hidden!==hover?.hidden){hover=next;draw()}
  },true);
  c.addEventListener('pointerleave',()=>{if(!menu&&hover){hover=null;draw()}});
  c.addEventListener('pointercancel',()=>press=null);
  window.addEventListener('keydown',e=>{if(menu&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();closeMenu();hover=null;draw()}},true);
  c.addEventListener('click',e=>{
    const p=press;press=null;
    if(!active()||e.button!==0||keyMode||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey)return;
    if(!canPick()){status('Use Reselect on input body first',true);return}
    if(!p)return;
    const q=loc(e);if(Math.hypot(p[0]-q[0],p[1]-q[1])>4)return;
    e.preventDefault();e.stopImmediatePropagation();
    const data=selectionGeometry();
    if(draft.type==='shell'){
      const hit=openingFace(q,data);if(!hit)return;
      const refs=draft.face_refs||[...(draft.face_ref?[draft.face_ref]:[])],i=refs.findIndex(r=>same(r,hit.ref));
      if(i>=0)refs.splice(i,1);else refs.push(copy(hit.ref));
      draft.face_refs=refs;delete draft.face_ref;refresh();notify();draw();return;
    }
    const hits=candidates(q,data,$('edge_select_through')?.checked!==false);
    if(hits.length===1)toggleEdge(hits[0]);else if(hits.length>1)showMenu(e,hits);
  },true);
  const priorDraw=draw;draw=function(){
    priorDraw();if(!active())return;
    const face=hover?.face||(draft.type==='chamfer'&&draft.chamfer_mode==='two_distance'?(selectionGeometry().face_meshes||[]).find(row=>same(row.ref,draft.chamfer_face)):null);
    if(face){ctx.save();try{ctx.fillStyle='#69c4ed55';for(const t of face.triangles){ctx.beginPath();t.forEach((i,j)=>{const p=project(face.vertices[i]);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.fill()}}finally{ctx.restore()}}
    if(!hover||hover.face)return;
    const path=hover.path||selectionGeometry().edges?.[hover.i];if(!path)return;
    ctx.save();try{
      ctx.strokeStyle=hover.hidden?'#ffc76b':'#ffffff';ctx.lineWidth=3;
      if(hover.hidden)ctx.setLineDash([5,3]);
      ctx.beginPath();path.map(v=>project(v)).forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.stroke();
    }finally{ctx.restore()}
  };
})();


// Physical properties are independent of the displayed part color. Assignments
// use the ordinary document transaction, preserving native save and undo/redo.
(()=>{
  const stats=$('ez_geometry_stats')||document.querySelector('.stats');
  if(!stats)return;
  const panel=document.createElement('div');panel.id='native_part_material';
  const button=document.createElement('button');button.type='button';button.id='part_material_edit';button.textContent='Material / Appearance';
  const summary=document.createElement('p');summary.id='part_material_summary';summary.style.cssText='font-size:11px;color:var(--muted);margin:6px 0';
  panel.append(button,summary);stats.append(panel);
  const densityFactor=.45359237/(.0254**3);
  const fmtValue=n=>Number(n.toPrecision(7));
  const supported=()=>!mesh.hybrid&&!mesh.surface_document&&!model.features.some(f=>!f.suppressed&&['component','mesh_body','faceted_brep'].includes(f.type));
  function refresh(){
    const p=mesh.part_properties,material=p?.material,imperial=lengthUnit()==='in';
    button.disabled=!!draft||!supported()||!p;
    if(!supported()){summary.textContent='Physical mass unavailable for this document type';return}
    if(!material){summary.textContent='Material unassigned · mass not calculated';return}
    let label=material.name+' · '+fmtValue(material.density_kg_m3/(imperial?densityFactor:1))+' '+(imperial?'lb/in³':'kg/m³');
    if(Number.isFinite(p.mass_kg))label+=' · Mass '+fmtValue(p.mass_kg/(imperial?.45359237:1))+' '+(imperial?'lb':'kg');
    if(p.center_of_mass_mm)label+=' · COM ('+p.center_of_mass_mm.map(x=>fmtValue(x/lengthScale())).join(', ')+') '+lengthUnit();
    summary.textContent=label;
  }
  button.onclick=()=>{
    if(draft||!supported())return;
    const base=model,props=mesh.part_properties||{},presets=mesh.material_presets||{},imperial=lengthUnit()==='in';
    const factor=imperial?densityFactor:1,unit=imperial?'lb/in³':'kg/m³';
    const dialog=document.createElement('dialog');dialog.id='part_material_dialog';
    dialog.style.cssText='color:#e1e7e9;background:#20272c;border:1px solid #52666e;border-radius:8px;width:min(430px,90vw);padding:16px';
    dialog.innerHTML='<h3>Part properties</h3><p>Material determines calculated mass. Appearance changes only the viewport color.</p>'+
      '<div class="field"><label for="part_material_preset">Physical material</label><select id="part_material_preset"></select></div>'+
      '<div class="field"><label for="part_material_name">Material name</label><input id="part_material_name" maxlength="100"></div>'+
      '<div class="field"><label for="part_material_density">Density ('+unit+')</label><input id="part_material_density" type="number" step="any" min="0"></div>'+
      '<p style="font-size:11px">Presets are nominal densities; enter an actual density if required.</p>'+
      '<label><input id="part_appearance_enabled" type="checkbox"> Override viewport color</label>'+
      '<div class="field"><label for="part_appearance_color">Appearance color</label><input id="part_appearance_color" type="color"></div>'+
      '<p id="part_material_error" role="status" style="color:#ffb7a9"></p>'+
      '<div class="actions"><button type="button" class="primary" id="part_material_apply">Apply</button><button type="button" id="part_material_cancel">Cancel</button></div>';
    document.body.append(dialog);
    const q=id=>dialog.querySelector('#'+id),preset=q('part_material_preset'),name=q('part_material_name'),density=q('part_material_density'),enabled=q('part_appearance_enabled'),color=q('part_appearance_color');
    preset.append(new Option('Unassigned',''),new Option('Custom','custom'),...Object.entries(presets).map(([id,row])=>new Option(row[0],id)));
    const current=props.material;
    preset.value=current?'custom':'';
    if(current){name.value=current.name;density.value=String(current.density_kg_m3/factor)}
    enabled.checked=!!props.appearance;color.value='#'+(props.appearance?.color||[154,179,188]).map(v=>v.toString(16).padStart(2,'0')).join('');
    function sync(){name.disabled=density.disabled=!preset.value;color.disabled=!enabled.checked}
    preset.onchange=()=>{const p=presets[preset.value];if(p){name.value=p[0];density.value=String(p[1]/factor)}sync()};
    enabled.onchange=sync;sync();
    q('part_material_cancel').onclick=()=>dialog.close();
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    q('part_material_apply').onclick=async()=>{
      const error=q('part_material_error'),applyButton=q('part_material_apply');
      if(model!==base||draft){error.textContent='Document changed; close and reopen part properties.';return}
      const next=copy(base);
      if(preset.value){
        const d=Number(density.value)*factor;
        if(!name.value.trim()||!Number.isFinite(d)||d<=0||d>100000){error.textContent='Enter a material name and positive density.';return}
        next.material={name:name.value.trim(),density_kg_m3:d};
      }else delete next.material;
      if(enabled.checked)next.appearance={color:color.value.slice(1).match(/../g).map(v=>parseInt(v,16))};else delete next.appearance;
      applyButton.disabled=true;
      if(await commit(next,selected)){dialog.close()}else{applyButton.disabled=false;error.textContent=$('status').textContent}
    };
    dialog.showModal();
  };
  const prior=showMesh;showMesh=function(data,doFit=false){prior(data,doFit);refresh()};
  const render=renderForm;renderForm=function(){const result=render();refresh();return result};
  refresh();
})();

// The ordinary Properties fields and focused canvas share the native feature
// transaction. Do not intercept sketch commands, popup menus, or the separate
// in-canvas dimension editor supplied by the shared preview controller.
(()=>{
    const commands=new Set(['extrude','revolve','hole','fillet','chamfer','shell','loft','sweep','rib','linear_pattern','circular_pattern','split_body','press_pull','offset_face']);
    window.addEventListener('keydown',e=>{
        if(e.defaultPrevented||e.isComposing||e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.shiftKey||mode!=='model'||!commands.has(draft?.type))return;
        const target=e.target,field=$('form').contains(target)&&target.tagName==='INPUT'&&['text','number','search'].includes(target.type);
        const canvas=target===c;
        if(!field&&!canvas)return;
        if(e.key!=='Enter'&&e.key!=='Escape')return;
        const button=$(e.key==='Enter'?'apply':'cancel');
        if(!button||button.disabled)return;
        e.preventDefault();e.stopImmediatePropagation();button.click();
    });
})();

// Additional graphical dimension handles for the shared native preview.
// One-sided extrusion remains owned by the existing #76 controller.
// These handles only update ordinary Properties inputs, never rebuild or commit.
function nativeExtentHandleSpecs(extent){
    if(extent==='symmetric')return [
        {id:'forward',field:'f_distance',sign:1,factor:2},
        {id:'reverse',field:'f_distance',sign:-1,factor:2}];
    if(extent==='two_sided')return [
        {id:'forward',field:'f_distance',sign:1,factor:1},
        {id:'reverse',field:'f_back_distance',sign:-1,factor:1}];
    return [];
}
function nativeAngleCoordinates(p,center,u,v){
    const det=u[0]*v[1]-u[1]*v[0];
    if(Math.abs(det)<4)return null;
    const x=p[0]-center[0],y=p[1]-center[1];
    const a=(x*v[1]-y*v[0])/det,b=(u[0]*y-u[1]*x)/det;
    if(Math.hypot(a,b)<.15)return null;
    return Math.atan2(b,a)*180/Math.PI;
}
function nativeAngleDelta(previous,next){return ((next-previous+540)%360)-180}
(()=>{
    const host=c.closest('.viewport');if(!host)return;
    let command=null,handles=[],gesture=null;
    const active=()=>mode==='model'&&draft&&['extrude','revolve','linear_pattern','circular_pattern'].includes(draft.type);
    function source(){
        if(!active())return null;
        const sk=model.features.find(x=>x.id===draft.sketch&&!x.suppressed);if(!sk)return null;
        const data=committedGeometry(),resolved=data.sketch_frames?.[sk.id];
        const frame=resolved?.normal&&resolved?.origin&&resolved?.x_dir&&resolved?.y_dir?resolved:currentConstructionFrame(sk);
        if(!frame?.normal||!frame?.origin||!frame?.x_dir||!frame?.y_dir)return null;
        return {sk:{...sk,...(resolved||{})},frame};
    }
    function world(frame,p){return frame.origin.map((x,i)=>x+p[0]*frame.x_dir[i]+p[1]*frame.y_dir[i])}
    function extrusion(spec){
        const src=source();if(!src)return null;
        const {sk,frame}=src,origin=world(frame,[sk.x||0,sk.y||0]);
        return nativeSignedAxis(origin,frame.normal.map(v=>v*spec.sign));
    }
    function revolution(){
        const src=source();if(!src)return null;
        const {sk,frame}=src,ref=draft.axis_ref;
        let a=[0,0],b=[0,1];
        if(ref){
            let rows=ref.kind==='construction'?sk.region_construction:ref.kind==='entity'?sk.region_entities:null;
            if(ref.kind==='polygon'&&sk.points?.length)rows=sk.points.map((p,i)=>[p,sk.points[(i+1)%sk.points.length]]);
            const row=rows?.[ref.index];if(!Array.isArray(row)||row.length!==2||!row.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))return null;
            [a,b]=row;
        }
        const dx=b[0]-a[0],dy=b[1]-a[1],n=Math.hypot(dx,dy);if(n<1e-7)return null;
        const axis=[dx/n,dy/n],radial=[axis[1],-axis[0]],p=[sk.x||0,sk.y||0];
        const t=(p[0]-a[0])*axis[0]+(p[1]-a[1])*axis[1];
        const centerWorld=world(frame,[a[0]+t*axis[0],a[1]+t*axis[1]]);
        const radius=55/Math.max(.02,view.zoom),center=project(centerWorld);
        const u=project(centerWorld.map((x,i)=>x+radius*(radial[0]*frame.x_dir[i]+radial[1]*frame.y_dir[i])));
        const v=project(centerWorld.map((x,i)=>x-radius*frame.normal[i]));
        const U=[u[0]-center[0],u[1]-center[1]],V=[v[0]-center[0],v[1]-center[1]];
        if(Math.abs(U[0]*V[1]-U[1]*V[0])<80)return null;
        return {center,u:U,v:V};
    }
    function patternAxis(key){
        const f=draft,data=selectionGeometry(),pick=f[key+'_geometry'],ref=f[key+'_ref'];
        if(model.features.some(x=>x.id===f.id)&&pick&&!hasSelectionInput())return null;
        if(pick?.kind==='face'){
            return data.face_meshes?.find(x=>same(x.ref,pick.ref))?.pattern_axis||null;
        }
        if(pick?.kind==='edge'){
            const i=data.edge_refs?.findIndex(x=>same(x,pick.ref)),path=data.edges?.[i];
            if(!path||path.length<2)return null;
            let d=sub(path.at(-1),path[0]),n=Math.hypot(...d);if(n<1e-9)return null;
            d=d.map(x=>x/n);if(d.find(x=>Math.abs(x)>1e-8)<0)d=d.map(x=>-x);
            return {origin:pick.ref.center,direction:d};
        }
        if(ref)return data.construction?.find(x=>x.kind==='axis'&&x.id===ref)||null;
        const direction={X:[1,0,0],Y:[0,1,0],Z:[0,0,1]}[f[key]||(key==='second_axis'?'Y':'X')];
        return direction?{origin:[0,0,0],direction}:null;
    }
    function patternGuide(spec){
        const a=patternAxis(spec.key);if(!a?.origin||!a.direction)return null;
        if(!spec.angular){
            const center=committedGeometry().properties?.center||a.origin;
            return nativeSignedAxis(center,a.direction);
        }
        const n=a.direction,seed=Math.abs(n[0])<.8?[1,0,0]:[0,1,0];
        let u=seed.map((x,i)=>x-dot(seed,n)*n[i]);const len=Math.hypot(...u);if(len<1e-8)return null;u=u.map(x=>x/len);
        const v=[n[1]*u[2]-n[2]*u[1],n[2]*u[0]-n[0]*u[2],n[0]*u[1]-n[1]*u[0]];
        const r=55/Math.max(.02,view.zoom),center=project(a.origin);
        const U=project(a.origin.map((x,i)=>x+r*u[i])).map((x,i)=>x-center[i]);
        const V=project(a.origin.map((x,i)=>x+r*v[i])).map((x,i)=>x-center[i]);
        if(Math.abs(U[0]*V[1]-U[1]*V[0])<80)return null;
        return {center,u:U,v:V};
    }
    function geometry(spec){return spec.pattern?patternGuide(spec):spec.angular?revolution():extrusion(spec)}
    function read(spec){const field=$(spec.field);if(!field||field.disabled)return NaN;const raw=field.value.trim();return raw.startsWith('=')?NaN:spec.angular?Number(raw):parseLength(raw)}
    function write(spec,value){
        const field=$(spec.field);if(!field)return;
        field.value=String(Number((spec.angular?value:value/lengthScale()).toPrecision(12)));
        field.dispatchEvent(new Event('input',{bubbles:true}));
    }
    function desired(){
        if(!active())return [];
        if(draft.type==='revolve')return [{id:'angle',field:'f_angle',angular:true}];
        if(draft.type==='circular_pattern')return [{id:'pattern_angle',field:'f_angle',key:'axis',angular:true,pattern:true}];
        if(draft.type==='linear_pattern')return [{id:'pattern_primary',field:'f_spacing',key:'axis',pattern:true,factor:1},...($('pattern_second_direction')?.checked?[{id:'pattern_secondary',field:'pattern_second_spacing',key:'second_axis',pattern:true,factor:1}]:[])];
        return nativeExtentHandleSpecs($('f_extent')?.value||draft.extent||'one_side');
    }
    function position(){
        for(const {spec,node} of handles){
            const n=read(spec),g=geometry(spec);
            let p=null;
            if(g&&Number.isFinite(n)&&(spec.pattern?n!==0:n>0)&&!pendingDocumentCommit){
                if(spec.angular){
                    const rad=n*Math.PI/180;p=[g.center[0]+Math.cos(rad)*g.u[0]+Math.sin(rad)*g.v[0],g.center[1]+Math.cos(rad)*g.u[1]+Math.sin(rad)*g.v[1]];
                }else if(g.n>=.0025)p=[g.a[0]+n/spec.factor*g.dx,g.a[1]+n/spec.factor*g.dy];
            }
            node.hidden=!p||(!gesture&&(p[0]<20||p[0]>W()-20||p[1]<14||p[1]>H()-14));node.style.display=node.hidden?'none':'block';
            if(node.hidden)continue;
            node.style.left=Math.max(20,Math.min(W()-20,p[0]))+'px';node.style.top=Math.max(14,Math.min(H()-14,p[1]))+'px';
            node.textContent=spec.angular?Number(n.toPrecision(9))+'°':(spec.pattern?'':spec.id==='reverse'?'− ':'+ ')+Number((n/spec.factor/lengthScale()).toPrecision(9))+' '+lengthUnit();
            node.title=spec.angular?'Revolution angle: '+n+' degrees':spec.factor===2?'Symmetric total thickness: '+Number((n/lengthScale()).toPrecision(12))+' '+lengthUnit():'Independent '+spec.id+' distance: '+Number((n/lengthScale()).toPrecision(12))+' '+lengthUnit();
            if(spec.angular){
                let old=null;for(let i=0;i<=72;i++){const t=i*Math.PI/36,q=[g.center[0]+Math.cos(t)*g.u[0]+Math.sin(t)*g.v[0],g.center[1]+Math.cos(t)*g.u[1]+Math.sin(t)*g.v[1]];if(old)line(old,q,'#69c4ed',1);old=q}
                line(g.center,p,'#bcf36b',2);
            }else line(g.a,p,'#bcf36b',1.5);
        }
    }
    function reset(){gesture=null;for(const h of handles)h.node.remove();handles=[];command=null}
    function sync(){
        const specs=desired(),signature=specs.map(x=>x.id+':'+x.factor).join(',');
        if(command?.f===draft&&command?.signature===signature)return;
        reset();if(!specs.length)return;command={f:draft,signature};
        for(const spec of specs){
            const node=document.createElement('button');node.type='button';node.id='native_extent_'+spec.id+'_handle';
            node.setAttribute('aria-label',spec.pattern?(spec.angular?'Drag circular pattern angle':'Drag pattern spacing'):spec.angular?'Drag revolution angle':'Drag '+spec.id+' extrusion extent');
            node.title=spec.angular?'Drag angle; enter exact degrees in Properties':'Drag extent; enter exact distance in Properties';
            node.style.cssText='position:absolute;z-index:13;transform:translate(-50%,-50%);padding:4px 7px;border-radius:12px;background:#bcf36b;color:#172021;border:1px solid #e3ffbd;cursor:grab;touch-action:none;white-space:nowrap;font-size:11px';
            host.append(node);handles.push({spec,node});
            node.addEventListener('pointerdown',e=>{
                const g=geometry(spec),start=read(spec);if(e.button!==0||!g||!Number.isFinite(start)||(spec.pattern?start===0:start<=0)||pendingDocumentCommit)return;
                if(!spec.angular&&g.n<.0025)return;
                const angle=spec.angular?nativeAngleCoordinates(loc(e),g.center,g.u,g.v):null;if(spec.angular&&angle===null)return;
                e.preventDefault();e.stopPropagation();node.focus({preventScroll:true});gesture={f:draft,id:e.pointerId,g,start,raw:$(spec.field).value,x:e.clientX,y:e.clientY,angle,total:start};
                node.setPointerCapture(e.pointerId);node.style.cursor='grabbing';
            });
            node.addEventListener('pointermove',e=>{
                const h=gesture;if(!h||h.id!==e.pointerId||h.f!==draft)return;
                e.preventDefault();e.stopPropagation();
                if(spec.angular){
                    const a=nativeAngleCoordinates(loc(e),h.g.center,h.g.u,h.g.v);if(a===null)return;
                    h.total=Math.max(spec.pattern?-360:.001,Math.min(360,h.total+nativeAngleDelta(h.angle,a)));h.angle=a;write(spec,spec.pattern&&Math.abs(h.total)<.001?(h.total<0?-.001:.001):h.total);
                }else{
                    const n=nativeSignedDragDistance(h.g,h.start/spec.factor,e.clientX-h.x,e.clientY-h.y);
                    if(n!==null)write(spec,spec.pattern?(Math.abs(n)<.00001?(n<0?-.00001:.00001):n):Math.max(.00001,n*spec.factor));
                }
            });
            function end(e,cancelled=false){
                const h=gesture;if(!h||h.id!==e.pointerId)return;
                gesture=null;node.style.cursor='grab';
                if(cancelled&&draft===h.f){const field=$(spec.field);field.value=h.raw;field.dispatchEvent(new Event('input',{bubbles:true}))}
                draw();
            }
            node.addEventListener('pointerup',e=>end(e));node.addEventListener('pointercancel',e=>end(e,true));node.addEventListener('lostpointercapture',e=>end(e,true));
            node.addEventListener('keydown',e=>{
                if(e.key==='Escape'&&gesture){e.preventDefault();e.stopPropagation();end({pointerId:gesture.id},true)}
                else if(e.key==='Escape'||e.key==='Enter'){e.preventDefault();e.stopPropagation();$(e.key==='Enter'?'apply':'cancel')?.click()}
            });
        }
    }
    const before=renderForm;renderForm=function(){const result=before();sync();return result};
    const oldDraw=draw;draw=function(){oldDraw();sync();position()};
})();

// Drag intermediate radius-law stations along the exact straight contour.
function nativeStationPosition(start,delta,axis,flip,lower,upper){
    if(!axis||axis.n<4||!Number.isFinite(start)||!delta.every(Number.isFinite))return null;
    const u=start+(flip?-1:1)*(delta[0]*axis.dx+delta[1]*axis.dy)/axis.n;
    if(!Number.isFinite(u)||upper-lower<=.0002)return null;
    return Math.max(lower+.0001,Math.min(upper-.0001,u));
}
function nativeStationRadius(start,delta,normal,zoom){
    if(!Number.isFinite(start)||!Number.isFinite(zoom)||zoom<=0||!delta.every(Number.isFinite)||!normal.every(Number.isFinite))return null;
    const r=start+(delta[0]*normal[0]+delta[1]*normal[1])/zoom;
    return Number.isFinite(r)?Math.max(.0001,Math.min(1e6,r)):null;
}
(()=>{
    const host=c.closest('.viewport');if(!host)return;
    let command=null,nodes=[],radiusNodes=[],gesture=null;
    const active=()=>mode==='model'&&draft?.type==='fillet'&&draft.fillet_mode==='variable'&&draft.edge_refs?.length===1;
    function axis(){
        if(!active()||pendingDocumentCommit)return null;
        if(model.features.some(f=>f.id===draft.id)&&!hasSelectionInput())return null;
        const data=selectionGeometry(),idx=data.edge_refs?.findIndex(r=>same(r,draft.edge_refs[0]));
        const ends=data.fillet_station_axes?.[idx];if(!ends||ends.length!==2)return null;
        const a=project(ends[0]),b=project(ends[1]),dx=b[0]-a[0],dy=b[1]-a[1];
        return {a,b,dx,dy,n:dx*dx+dy*dy,data};
    }
    function write(i,u){
        const input=$('fillet_station_position_'+i);if(!input)return;
        input.value=String(Number((u*100).toPrecision(12)));input.dispatchEvent(new Event('input',{bubbles:true}));draw();
    }
    function writeRadius(i,r){const input=$('fillet_station_radius_'+i);if(!input)return;input.value=String(Number((r/lengthScale()).toPrecision(12)));input.dispatchEvent(new Event('input',{bubbles:true}));draw()}
    function reset(){gesture=null;[...nodes,...radiusNodes].forEach(n=>n.remove());nodes=[];radiusNodes=[];command=null}
    function sync(){
        const rows=active()?draft.radius_stations||[]:[];
        if(!rows.length){reset();return}
        if(command!==draft||nodes.length!==rows.length){
            reset();command=draft;
            rows.forEach((row,i)=>{
                const n=document.createElement('button');n.type='button';n.id='native_fillet_station_'+i;
                n.setAttribute('aria-label','Drag radius station '+(i+1));n.style.cssText='position:absolute;z-index:14;transform:translate(-50%,-50%);padding:3px 6px;border-radius:9px;background:#bcf36b;color:#172021;border:1px solid #e3ffbd;font-size:11px;cursor:grab;touch-action:none;white-space:nowrap';
                host.append(n);nodes.push(n);
                const radius=document.createElement('button');radius.type='button';radius.id='native_fillet_radius_'+i;radius.setAttribute('aria-label','Drag radius magnitude '+(i+1));radius.style.cssText=n.style.cssText+';background:#69c4ed';host.append(radius);radiusNodes.push(radius);
                radius.addEventListener('pointerdown',e=>{
                    const a=axis(),row=draft?.radius_stations?.[i];if(e.button!==0||!a||a.n<4||!Number.isFinite(row?.radius)||row.radius<=0)return;
                    const len=Math.sqrt(a.n);e.preventDefault();e.stopPropagation();radius.focus({preventScroll:true});
                    gesture={f:draft,id:e.pointerId,i,a,x:e.clientX,y:e.clientY,start:row.radius,normal:[-a.dy/len,a.dx/len],zoom:view.zoom,radius:true};radius.setPointerCapture(e.pointerId);
                });
                radius.addEventListener('pointermove',e=>{const g=gesture;if(!g?.radius||g.id!==e.pointerId||g.f!==draft||g.a.data!==selectionGeometry())return;e.preventDefault();e.stopPropagation();const v=nativeStationRadius(g.start,[e.clientX-g.x,e.clientY-g.y],g.normal,g.zoom);if(v!==null)writeRadius(i,v)});
                const endRadius=(e,restore=false)=>{const g=gesture;if(!g?.radius||g.id!==e.pointerId)return;gesture=null;if(restore&&draft===g.f)writeRadius(i,g.start);draw()};
                radius.addEventListener('pointerup',e=>endRadius(e));radius.addEventListener('pointercancel',e=>endRadius(e,true));radius.addEventListener('lostpointercapture',e=>endRadius(e,true));radius.addEventListener('keydown',e=>{if(e.key==='Escape'&&gesture?.radius){e.preventDefault();e.stopPropagation();endRadius({pointerId:gesture.id},true)}else if(e.key==='Enter'||e.key==='Escape'){e.preventDefault();e.stopPropagation();$(e.key==='Enter'?'apply':'cancel')?.click()}});
                n.addEventListener('pointerdown',e=>{
                    const a=axis(),r=draft?.radius_stations?.[i];if(e.button!==0||!a||a.n<4||!Number.isFinite(r?.position))return;
                    e.preventDefault();e.stopPropagation();n.focus({preventScroll:true});
                    gesture={f:draft,id:e.pointerId,i,a,x:e.clientX,y:e.clientY,start:r.position,flip:!!draft.flip_radius,lower:draft.radius_stations[i-1]?.position??0,upper:draft.radius_stations[i+1]?.position??1};
                    n.setPointerCapture(e.pointerId);
                });
                n.addEventListener('pointermove',e=>{
                    const g=gesture;if(!g||g.radius||g.id!==e.pointerId||g.f!==draft||g.a.data!==selectionGeometry())return;
                    e.preventDefault();e.stopPropagation();
                    const u=nativeStationPosition(g.start,[e.clientX-g.x,e.clientY-g.y],g.a,g.flip,g.lower,g.upper);if(u!==null)write(i,u);
                });
                const end=(e,restore=false)=>{const g=gesture;if(!g||g.id!==e.pointerId)return;gesture=null;if(restore&&draft===g.f)write(i,g.start);draw()};
                n.addEventListener('pointerup',e=>end(e));n.addEventListener('pointercancel',e=>end(e,true));n.addEventListener('lostpointercapture',e=>end(e,true));
                n.addEventListener('keydown',e=>{if(e.key==='Escape'&&gesture){e.preventDefault();e.stopPropagation();end({pointerId:gesture.id},true)}else if(e.key==='Enter'||e.key==='Escape'){e.preventDefault();e.stopPropagation();$(e.key==='Enter'?'apply':'cancel')?.click()}});
            });
        }
        const a=axis();
        nodes.forEach((n,i)=>{
            const r=rows[i],u=draft.flip_radius?1-r.position:r.position;
            const valid=a&&a.n>=4&&Number.isFinite(r.position)&&r.position>0&&r.position<1;
            n.hidden=!valid;n.style.display=valid?'block':'none';const rn=radiusNodes[i],rv=valid&&Number.isFinite(r.radius)&&r.radius>0;rn.hidden=!rv;rn.style.display=rv?'block':'none';if(!valid)return;
            const x=a.a[0]+a.dx*u,y=a.a[1]+a.dy*u;
            n.style.left=x+'px';n.style.top=y+'px';
            n.textContent=Number((r.position*100).toPrecision(5))+'% · '+(Number.isFinite(r.radius)?Number((r.radius/lengthScale()).toPrecision(6))+' '+lengthUnit():'Invalid radius');
            n.title='Drag position along the edge';
            if(rv){const len=Math.sqrt(a.n),d=26+r.radius*view.zoom,q=[x-a.dy/len*d,y+a.dx/len*d];rn.style.left=q[0]+'px';rn.style.top=q[1]+'px';rn.textContent='R '+Number((r.radius/lengthScale()).toPrecision(7))+' '+lengthUnit();rn.title='Drag radius magnitude on screen-normal gauge; exact radius in Properties';line([x,y],q,'#69c4ed',1.5)}
        });
    }
    const previous=draw;draw=function(){previous();sync()};
})();

// Local sweep-path editing: the same persisted points used by the kernel.
// First point remains origin; second point can move only along local Z.
(()=>{
    const host=c.closest('.viewport');if(!host)return;
    let command=null,pointIndex=1,markers=[],axes=[],gesture=null;
    const active=()=>mode==='model'&&draft&&((draft.type==='path')||(draft.type==='sweep'&&!$('f_path_id')?.value))&&$('f_path')&&!$('f_path').disabled;
    function frame(){
        if(draft.type==='path')return {origin:[0,0,0],x_dir:[1,0,0],y_dir:[0,1,0],normal:[0,0,1]};
        const sk=model.features.find(x=>x.id===draft.sketch),resolved=committedGeometry().sketch_frames?.[sk?.id];
        if(!sk)return null;
        const f=resolved?.origin&&resolved.normal?resolved:currentConstructionFrame(sk);
        if(!f?.origin||!f.x_dir||!f.y_dir||!f.normal)return null;
        const p={...sk,...resolved},centered=['rectangle','circle','ellipse','slot'].includes(p.kind),x=centered?p.x||0:0,y=centered?p.y||0:0;
        return {...f,origin:f.origin.map((v,i)=>v+x*f.x_dir[i]+y*f.y_dir[i])};
    }
    const dirs=f=>[f.x_dir,f.y_dir,f.normal];
    function world(f,p){const d=dirs(f);return f.origin.map((v,i)=>v+p.reduce((sum,q,j)=>sum+q*d[j][i],0))}
    function update(path){
        const input=$('f_path');if(!input)return;
        input.value=displayPath(path);input.dispatchEvent(new Event('input',{bubbles:true}));draw();
    }
    function clear(){gesture=null;markers.forEach(n=>n.remove());axes.forEach(n=>n.remove());markers=[];axes=[];command=null}
    function label(text,id,color){
        const n=document.createElement('button');n.type='button';n.id=id;n.textContent=text;
        n.style.cssText='position:absolute;z-index:13;transform:translate(-50%,-50%);padding:2px 5px;border-radius:6px;background:'+color+';color:#172021;border:1px solid #c5d5da;font-size:11px;touch-action:none;white-space:nowrap';host.append(n);return n;
    }
    function sync(){
        if(!active()||!Array.isArray(draft.path)||draft.path.length<2||draft.path.length>100){clear();return}
        const f=draft,path=f.path,frm=frame();if(!frm){clear();return}
        if(command!==f||markers.length!==path.length){
            const sameCommand=command===f;clear();command=f;pointIndex=Math.max(1,Math.min(path.length-1,sameCommand?pointIndex:1));
            path.forEach((_,i)=>{
                const n=label(String(i+1),'native_path_point_'+i,i===0?'#8c9da5':'#69c4ed');
                n.disabled=i===0;n.title=i===0?'Fixed sweep origin':'Select control point '+(i+1);
                n.onclick=()=>{pointIndex=i;draw()};markers.push(n);
            });
            for(let j=0;j<3;j++){
                const n=label(['X','Y','Z'][j],'native_path_axis_'+j,['#ed947e','#91d88b','#7ac4ff'][j]);axes.push(n);
                n.style.cursor='grab';n.title='Drag local '+['X','Y','Z'][j]+' coordinate';
                n.addEventListener('pointerdown',e=>{
                    const frm=frame(),p=draft?.path?.[pointIndex];if(e.button!==0||!frm||!p||pointIndex===0||(pointIndex===1&&j!==2)||pendingDocumentCommit)return;
                    const a=nativeSignedAxis(world(frm,p),dirs(frm)[j]);if(a.n<.0025)return;
                    e.preventDefault();e.stopPropagation();n.focus({preventScroll:true});
                    gesture={f:draft,id:e.pointerId,i:pointIndex,j,a,x:e.clientX,y:e.clientY,old:copy(draft.path),start:p[j]};
                    n.setPointerCapture(e.pointerId);
                });
                n.addEventListener('pointermove',e=>{
                    const g=gesture;if(!g||g.id!==e.pointerId||draft!==g.f)return;
                    e.preventDefault();e.stopPropagation();const v=nativeSignedDragDistance(g.a,g.start,e.clientX-g.x,e.clientY-g.y);
                    if(v===null)return;
                    const path=copy(g.old);path[g.i][g.j]=g.i===1?Math.max(.0001,v):v;update(path);
                });
                const end=(e,restore=false)=>{const g=gesture;if(!g||g.id!==e.pointerId)return;gesture=null;if(restore&&draft===g.f)update(g.old);draw()};
                n.addEventListener('pointerup',e=>end(e));n.addEventListener('pointercancel',e=>end(e,true));n.addEventListener('lostpointercapture',e=>end(e,true));
                n.addEventListener('keydown',e=>{if(e.key==='Escape'&&gesture){e.preventDefault();e.stopPropagation();end({pointerId:gesture.id},true)}else if(e.key==='Escape'||e.key==='Enter'){e.preventDefault();e.stopPropagation();$(e.key==='Enter'?'apply':'cancel')?.click()}});
            }
        }
        const ps=path.map(p=>project(world(frm,p)));
        for(let i=1;i<ps.length;i++)line(ps[i-1],ps[i],'#69c4ed',2);
        function place(n,p,visible){n.hidden=!visible;n.style.display=visible?'block':'none';if(visible){n.style.left=p[0]+'px';n.style.top=p[1]+'px'}}
        markers.forEach((n,i)=>{n.style.background=i===pointIndex?'#bcf36b':i===0?'#8c9da5':'#69c4ed';place(n,ps[i],true)});
        const p=world(frm,path[pointIndex]);
        axes.forEach((n,j)=>{
            const a=nativeSignedAxis(p,dirs(frm)[j]),allowed=pointIndex!==1||j===2,visible=allowed&&a.n>=.0025;
            const k=visible?45/Math.sqrt(a.n):0,q=[a.a[0]+a.dx*k,a.a[1]+a.dy*k];place(n,q,visible);
            if(visible){line(a.a,q,['#ed947e','#91d88b','#7ac4ff'][j],2);n.textContent=['X','Y','Z'][j]+' '+Number((path[pointIndex][j]/lengthScale()).toPrecision(7))+' '+lengthUnit()}
        });
    }
    const before=renderForm;renderForm=function(){
        const result=before();
        if(!draft&&mode==='model'){
            const f=model.features.find(x=>x.id===selected&&!x.suppressed);
            if(f&&['loft','sweep'].includes(f.type)){
                const ids=f.type==='loft'?f.sections||[]:[f.sketch,f.path_id].filter(Boolean);
                for(const id of ids){
                    const source=model.features.find(x=>x.id===id&&!x.suppressed);if(!source)continue;
                    const b=document.createElement('button');b.type='button';b.textContent='Edit '+source.name;b.dataset.nativeSourceEdit=id;
                    b.onclick=()=>{if(draft||pendingDocumentCommit)return;selected=source.id;edit(source)};
                    $('form').append(b);
                }
            }
        }
        return result;
    };
    const prev=draw;draw=function(){prev();sync()};
})();

// Reuse the face-operation exact preview scheduler for commands not covered
// by the #76 inline controller. No parallel scheduler or document commits.
(()=>{
    const active=()=>mode==='model'&&extendedPreviewOps.includes(draft?.type);
    const preferences=new WeakMap();
    const previous=renderForm;renderForm=function(){
        const result=previous();if(!active())return result;
        const f=draft,form=$('form'),row=document.createElement('div');
        row.innerHTML='<label><input id="live_native_preview" type="checkbox" checked> Exact live preview</label><p id="native_preview_note" role="status" aria-live="polite"></p>';
        form.append(row);
        $('live_native_preview').checked=preferences.get(f)!==false;
        $('live_native_preview').oninput=()=>{preferences.set(f,$('live_native_preview').checked)};
        requestNativePreview();return result;
    };
    document.addEventListener('input',e=>{
        if(active()&&$('form').contains(e.target)&&$('native_preview_note'))requestNativePreview();
    });
    document.addEventListener('ezcad:feature-input-ready',e=>{
        if(!active()||e.detail?.featureId!==draft.id)return;
        clearTimeout(previewTimer);nativePreviewWaiting=null;++previewEpoch;nativePreview=null;
        const note=$('native_preview_note');if(note)note.textContent='Pick input geometry';draw();
    });
})();

// Primitive loft sections can be resized within the command. Changes are
// staged on the draft, never written into the committed source sketch.
function nativeLoftEditableFields(base,id){
    const sk=base.features.find(x=>x.id===id&&!x.suppressed&&x.type==='sketch');
    if(!sk||sk.profile_ref||sk.projection_profile||sk.region_edge_source||sk.constraints?.length||sk.region_constraints?.length)return [];
    const fields=sk.kind==='circle'?['r']:['rectangle','ellipse'].includes(sk.kind)?['w','h']:[];
    return fields.filter(k=>!Object.values(base.parameters||{}).some(p=>p.feature===id&&p.field===k&&String(p.expression||'').trim()));
}
function nativeStagedFeatureDocument(base,candidate){
    const next=copy(base),staged=candidate._loft_section_edits;
    delete candidate._loft_section_edits;
    if(staged){
        if(candidate.type!=='loft')throw Error('Staged source edits require a loft');
        for(const [id,fields] of Object.entries(staged)){
            const row=next.features.find(x=>x.id===id),allowed=nativeLoftEditableFields(base,id);
            if(!row||!candidate.sections?.includes(id))throw Error('Reselect the edited loft section or reset staged edits');
            for(const [k,v] of Object.entries(fields)){
                if(!allowed.includes(k)||!Number.isFinite(v)||v<=0||v>1e6)throw Error('Invalid or equation-driven loft section dimension');
                row[k]=v;
            }
        }
    }
    const i=next.features.findIndex(x=>x.id===candidate.id);
    if(i<0)next.features.push(candidate);else next.features[i]=candidate;
    return next;
}
(()=>{
    const host=c.closest('.viewport');if(!host)return;
    let command=null,section=null,nodes=[],gesture=null;
    const active=()=>mode==='model'&&draft?.type==='loft'&&$('loft_resize_section');
    const priorApply=apply;apply=function(f){
        if(f.type!=='loft'||!f._loft_section_edits)return priorApply(f);
        if(pendingDocumentCommit)return;
        try{const next=nativeStagedFeatureDocument(model,f);return commit(next,f.id)}catch(e){status(e.message,true)}
    };
    function source(){
        if(!active())return null;
        const id=$('loft_resize_section').value,sk=model.features.find(x=>x.id===id);
        if(!sk)return null;
        const receipt=committedGeometry().sketch_frames?.[id],frame=receipt?.normal&&receipt?.origin?receipt:currentConstructionFrame(sk);
        if(!frame?.origin||!frame?.x_dir||!frame?.y_dir||!frame?.normal)return null;
        return {id,sk:{...sk,...(draft._loft_section_edits?.[id]||{})},frame,fields:nativeLoftEditableFields(model,id)};
    }
    function update(id,key,v){
        const el=$('loft_resize_'+key);if(!el)return;
        el.value=String(Number((v/lengthScale()).toPrecision(12)));el.dispatchEvent(new Event('input',{bubbles:true}));draw();
    }
    function rebuildFields(){
        const area=$('loft_resize_fields');if(!area)return;
        area.replaceChildren();
        const src=source();if(!src)return;
        for(const k of src.fields){
            const id='loft_resize_'+k;lengthFieldIds.add(id);const row=document.createElement('div');
            row.innerHTML=field(({r:'Radius',w:'Width',h:'Height'})[k],id,src.sk[k]);
            const el=row.querySelector('input');el.oninput=()=>{
                const value=el.value.trim()?parseLength(el.value):NaN;
                draft._loft_section_edits??={};draft._loft_section_edits[src.id]??={};
                draft._loft_section_edits[src.id][k]=Number.isFinite(value)?value:null;
                el.setCustomValidity(Number.isFinite(value)&&value>0&&value<=1e6?'':'Enter a positive section dimension');
            };area.append(row);
        }
    }
    function refreshSections(){
        const sel=$('loft_resize_section');if(!sel)return;
        const id=sel.value,ids=[...new Set(['f_section_a','f_section_b','f_section_c'].map(k=>$(k)?.value).filter(Boolean))];
        sel.replaceChildren(new Option('Choose section to resize',''),...ids.filter(id=>nativeLoftEditableFields(model,id).length).map(id=>new Option(model.features.find(x=>x.id===id).name,id)));
        sel.value=[...sel.options].some(o=>o.value===id)?id:'';
        rebuildFields();draw();
    }
    const beforeRender=renderForm;renderForm=function(){
        const result=beforeRender();if(draft?.type!=='loft')return result;
        const f=draft,box=document.createElement('fieldset');
        box.innerHTML='<legend>Resize native section</legend><p>Stages source sketch changes; Apply regenerates all dependent features. Equation-driven and linked profiles are protected.</p><select id="loft_resize_section"></select><div id="loft_resize_fields"></div><button type="button" id="loft_resize_reset">Reset staged section edits</button>';
        $('form').append(box);
        $('loft_resize_section').oninput=()=>{rebuildFields();draw()};
        $('loft_resize_reset').onclick=()=>{delete f._loft_section_edits;rebuildFields();$('form').dispatchEvent(new Event('input',{bubbles:true}));draw()};
        for(const k of ['f_section_a','f_section_b','f_section_c'])$(k)?.addEventListener('input',refreshSections);
        refreshSections();return result;
    };
    function clear(){gesture=null;nodes.forEach(n=>n.remove());nodes=[];command=section=null}
    function geometry(src,key){
        const {sk,frame}=src,t=(sk.rotation||0)*Math.PI/180;
        const local=key==='h'?[-Math.sin(t),Math.cos(t)]:[Math.cos(t),Math.sin(t)];
        const n=frame.x_dir.map((v,i)=>v*local[0]+frame.y_dir[i]*local[1]);
        const o=frame.origin.map((v,i)=>v+(sk.x||0)*frame.x_dir[i]+(sk.y||0)*frame.y_dir[i]);
        return nativeSignedAxis(o,n);
    }
    function sync(){
        const src=source();if(!src||!src.fields.length){clear();return}
        if(command!==draft||section!==src.id||nodes.length!==src.fields.length){
            clear();command=draft;section=src.id;
            for(const key of src.fields){
                const n=document.createElement('button');n.type='button';n.id='native_loft_resize_'+key;n.dataset.key=key;n.title='Drag section dimension; exact entry in Properties';
                n.style.cssText='position:absolute;z-index:14;transform:translate(-50%,-50%);padding:4px 6px;border-radius:9px;background:#bcf36b;color:#172021;border:1px solid #e3ffbd;cursor:grab;touch-action:none;font-size:11px;white-space:nowrap';
                host.append(n);nodes.push(n);
                n.addEventListener('pointerdown',e=>{
                    const src=source();if(e.button!==0||!src||pendingDocumentCommit)return;
                    const a=geometry(src,key),start=src.sk[key],factor=key==='r'?1:2;if(a.n<.0025||!Number.isFinite(start)||start<=0)return;
                    e.preventDefault();e.stopPropagation();n.focus({preventScroll:true});
                    gesture={f:draft,section:src.id,key,a,start,factor,id:e.pointerId,x:e.clientX,y:e.clientY};n.setPointerCapture(e.pointerId);
                });
                n.addEventListener('pointermove',e=>{const g=gesture;if(!g||g.id!==e.pointerId||g.f!==draft||source()?.id!==g.section)return;e.preventDefault();e.stopPropagation();const v=nativeSignedDragDistance(g.a,g.start/g.factor,e.clientX-g.x,e.clientY-g.y);if(v!==null)update(g.section,key,Math.max(.0001,v*g.factor))});
                const end=(e,restore=false)=>{const g=gesture;if(!g||g.id!==e.pointerId)return;gesture=null;if(restore&&g.f===draft&&source()?.id===g.section)update(g.section,key,g.start);draw()};
                n.addEventListener('pointerup',e=>end(e));n.addEventListener('pointercancel',e=>end(e,true));n.addEventListener('lostpointercapture',e=>end(e,true));
                n.addEventListener('keydown',e=>{if(e.key==='Escape'&&gesture){e.preventDefault();e.stopPropagation();end({pointerId:gesture.id},true)}else if(e.key==='Enter'||e.key==='Escape'){e.preventDefault();e.stopPropagation();$(e.key==='Enter'?'apply':'cancel')?.click()}});
            }
        }
        for(const n of nodes){
            const k=n.dataset.key,a=geometry(src,k),v=src.sk[k],factor=k==='r'?1:2,ok=Number.isFinite(v)&&v>0&&a.n>=.0025;
            n.hidden=!ok;n.style.display=ok?'block':'none';if(!ok)continue;
            const p=[a.a[0]+a.dx*v/factor,a.a[1]+a.dy*v/factor];
            n.style.left=p[0]+'px';n.style.top=p[1]+'px';n.textContent=k.toUpperCase()+' '+Number((v/lengthScale()).toPrecision(8))+' '+lengthUnit();line(a.a,p,'#bcf36b',1.5);
        }
    }
    const prev=draw;draw=function(){prev();sync()};
})();
