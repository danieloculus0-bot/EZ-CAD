// Face-based assembly constraints: preview is transient until native commit succeeds.
let assemblyMateSession=null;
function mateSessionActive(s){return assemblyMateSession===s&&model===s.base&&$('mate_panel')===s.panel&&!draft}
function closeAssemblyMates(s,restore=true){if(assemblyMateSession!==s)return;assemblyMateSession=null;s.serial++;if(restore&&model===s.base){showMesh(s.original);if(!draft)renderForm();draw()}}
function assemblyMateOptions(a,b){if(a.kind==='CIRCLE'||b.kind==='CIRCLE')return a.kind===b.kind?[['insert','Insert']]:[];if(a.kind==='PLANE'&&b.kind==='PLANE')return [['mate','Mate'],['flush','Flush'],['parallel','Parallel'],['perpendicular','Perpendicular']];if(a.kind==='CYLINDER'&&b.kind==='CYLINDER')return [['coaxial','Coaxial'],['parallel','Parallel'],['perpendicular','Perpendicular']];return [['parallel','Parallel'],['perpendicular','Perpendicular']]}
function renderAssemblyMatePicks(s){
    const label=f=>f?((s.parts.find(p=>p.id===f.component)?.name||f.component)+' · '+f.kind):($('mate_pick_mode').value==='rim'?'Click a circular rim':'Click a visible face');
    $('mate_a').textContent=label(s.picks[0]);$('mate_b').textContent=label(s.picks[1]);
    const choices=$('mate_kind'),previous=s.preferredKind||choices.value;choices.replaceChildren();
    if(s.picks.length===2)for(const [v,l] of assemblyMateOptions(...s.picks)){const o=document.createElement('option');o.value=v;o.textContent=l;choices.append(o)}
    if([...choices.options].some(o=>o.value===previous))choices.value=previous;
    for(const b of s.panel.querySelectorAll('[data-mate-command]')){b.disabled=s.busy||!!s.next;b.setAttribute('aria-pressed',String(b.dataset.mateCommand===(s.preferredKind||choices.value)));}
    $('mate_pick_mode').disabled=s.busy||!!s.next;
    updateMateOrientation(s);
    $('mate_add').disabled=s.picks.length!==2||!choices.value||s.busy||!!s.next;
    $('mate_quick_preview').disabled=$('mate_add').disabled;
    draw();
}
function updateMateOrientation(s){
    const kind=$('mate_kind').value,locked=s.busy||!!s.next;
    $('mate_offset').disabled=locked||!['mate','flush','insert'].includes(kind);
    const flip=$('mate_flip');
    flip.disabled=locked||!['mate','flush','insert'].includes(kind);
    flip.textContent=kind==='insert'?(s.flip?'Orientation: Opposed':'Orientation: Aligned'):(kind==='flush'?'Orientation: Flush':'Orientation: Mate');
    flip.setAttribute('aria-pressed',String(kind==='insert'?!!s.flip:kind==='flush'));
}
function matePartName(s,id){return s.parts.find(p=>p.id===id)?.name||id}
function renderAssemblyMateRows(s){
    const list=$('mate_rows');list.replaceChildren();s.rows.forEach((r,i)=>{
        const line=document.createElement('div');line.className='field';
        const label=document.createElement('label');label.textContent=matePartName(s,r.a)+' / '+matePartName(s,r.b);
        const type=document.createElement('select');type.setAttribute('aria-label','Constraint '+(i+1)+' type');
        const a=r.datum_a?.face_ref||r.datum_a?.edge_ref,b=r.datum_b?.face_ref||r.datum_b?.edge_ref;
        const options=a&&b?assemblyMateOptions(a,b):[[r.kind,r.kind]];
        for(const [value,name] of options){const o=document.createElement('option');o.value=value;o.textContent=name;type.append(o)}
        type.value=r.kind;type.disabled=s.busy||!!s.next;
        type.onchange=()=>{r.kind=type.value;if(!['mate','flush','insert'].includes(r.kind))r.offset_mm=0;if(r.kind!=='insert')delete r.flip;renderAssemblyMateRows(s)};
        line.append(label,type);
        if(['mate','flush','insert'].includes(r.kind)){
            const flip=document.createElement('button');flip.type='button';flip.textContent=r.kind==='insert'?(r.flip?'Opposed':'Aligned'):(r.kind==='mate'?'Mate':'Flush');
            flip.setAttribute('aria-label','Flip constraint '+(i+1)+' orientation');flip.disabled=s.busy||!!s.next;
            flip.onclick=()=>{if(r.kind==='insert')r.flip=!r.flip;else r.kind=r.kind==='mate'?'flush':'mate';renderAssemblyMateRows(s)};line.append(flip);
            const offset=document.createElement('input');offset.type='text';offset.value=String(r.offset_mm/lengthScale());offset.title='Decimal, fraction or explicit in/mm units';offset.setAttribute('aria-label','Constraint '+(i+1)+' offset ('+lengthUnit()+')');offset.disabled=s.busy||!!s.next;
            offset.onchange=()=>{const value=parseLength(offset.value);if(offset.value.trim()&&Number.isFinite(value))r.offset_mm=value;else offset.value=String(r.offset_mm/lengthScale())};line.append(offset);
        }
        const remove=document.createElement('button');remove.textContent='Remove';remove.disabled=s.busy||!!s.next;remove.onclick=()=>{s.rows.splice(i,1);renderAssemblyMateRows(s)};line.append(remove);list.append(line);
    });$('mate_preview').disabled=(!s.rows.length&&!s.hadRows)||s.busy||!!s.next;
}
function assemblyMateDocument(s){const next=copy(s.base),rel=next.mechanical_relationships||{axes:[],dimensions:[]};if(rel.placements?.length)throw Error('Remove directed placements before using simultaneous constraints');const grounded=[...s.panel.querySelectorAll('[data-mate-ground]:checked')].map(e=>e.value);if(next.document_kind==='assembly')for(const f of next.features)if(f.type==='component'&&!f.suppressed)f.grounded=grounded.includes(f.id);if(s.rows.length){if(!grounded.length)throw Error('Ground at least one component');rel.simultaneous={grounded,constraints:copy(s.rows)}}else delete rel.simultaneous;next.mechanical_relationships=rel;return next}
function showMateDiagnostics(s,d){
    const receipt=d.relationship_receipts.find(r=>r.kind==='simultaneous_placement');s.mobility=receipt?.component_mobility||[];s.interferences=d.interferences||[];
    const panel=$('mate_diagnostics');panel.replaceChildren();
    for(const m of s.mobility){const p=document.createElement('p');p.textContent=matePartName(s,m.component)+' · '+(m.state==='grounded'?'Grounded':m.state==='outside_network'?'Outside constraint network':m.local_dof+' local DOF · T'+m.translation_directions.length+' / R'+m.rotation_axes.length);panel.append(p)}
    const h=document.createElement('p');h.textContent=s.interferences.length?s.interferences.length+' interfering pair(s)':'No solid interference detected';h.style.color=s.interferences.length?'#ff8a80':'var(--accent)';panel.append(h);
    for(const hit of s.interferences){const p=document.createElement('p');p.textContent=matePartName(s,hit.a)+' / '+matePartName(s,hit.b)+' · '+Number((hit.volume_mm3/lengthScale()**3).toPrecision(6))+' '+lengthUnit()+'³ overlap';panel.append(p)}
    draw();
}
async function openAssemblyMates(){
    if(draft||assemblyMateSession){status('Finish or cancel the active command first',true);return}
    const parts=model.features.filter(f=>!f.suppressed);if(parts.length<2||parts.some(f=>f.type!=='component'||f.parent||(f.joint?.kind||'fixed')!=='fixed')){status('Select an assembly with at least two fixed root components',true);return}
    if(model.mechanical_relationships?.placements?.length){status('Directed placements must be removed before simultaneous constraints',true);return}
    const base=model,original=mesh,previous=base.mechanical_relationships?.simultaneous;
    $('form').innerHTML='<section id="mate_panel"><h3>Assembly constraints</h3><p>Ground a component, pick two faces or circular rims, add a relationship, then preview.</p><div id="mate_grounds"></div><div class="actions" role="group" aria-label="Graphical constraint type"><button type="button" data-mate-command="mate">Mate</button><button type="button" data-mate-command="flush">Flush</button><button type="button" data-mate-command="insert">Insert</button></div><label for="mate_pick_mode">Select geometry</label><select id="mate_pick_mode"><option value="face">Faces / cylindrical axes</option><option value="rim">Circular rims (Insert)</option></select><p>Selection 1: <b id="mate_a"></b></p><p>Selection 2: <b id="mate_b"></b></p><label for="mate_kind">Constraint</label><select id="mate_kind"></select><button id="mate_flip" type="button" disabled>Flip orientation</button><label for="mate_offset">Offset ('+lengthUnit()+')</label><input id="mate_offset" type="text" value="0" title="Decimal, fraction or explicit in/mm units"><div class="actions"><button id="mate_quick_preview" class="primary" disabled>Preview constraint</button><button id="mate_add">Add constraint</button><button id="mate_clear">Clear picks</button></div><div id="mate_rows"></div><p id="mate_result" role="status">Loading native faces…</p><div id="mate_diagnostics"></div><div id="mate_motion" hidden></div><div class="actions"><button id="mate_preview">Preview</button><button id="mate_reset" disabled>Reset preview</button></div><div class="actions"><button id="mate_apply" class="primary" disabled>Apply constraints</button><button id="mate_cancel">Cancel</button></div></section>';
    const s={base,original,parts,panel:$('mate_panel'),rows:copy(previous?.constraints||[]),picks:[],faces:[],rims:[],flip:false,next:null,serial:0,busy:true,hadRows:!!previous?.constraints?.length,mobility:[],interferences:[],baseFaces:[],previewFaces:[],motionDrag:null};assemblyMateSession=s;
    for(const f of parts){const label=document.createElement('label'),cb=document.createElement('input');cb.type='checkbox';cb.dataset.mateGround='';cb.value=f.id;cb.checked=(previous?.grounded||(base.document_kind==='assembly'?parts.filter(p=>p.grounded).map(p=>p.id):[parts[0].id])).includes(f.id);label.append(cb,document.createTextNode(' Ground '+(f.name||f.id)));$('mate_grounds').append(label,document.createElement('br'))}
    $('mate_pick_mode').onchange=()=>{if(s.busy||s.next)return;s.picks=[];s.rimHover=null;s.hover=null;s.preferredKind=null;s.flip=false;renderAssemblyMatePicks(s);$('mate_result').textContent=$('mate_pick_mode').value==='rim'?'Pick two visible circular rims on different components':'Pick two faces on separate components'};
    for(const b of s.panel.querySelectorAll('[data-mate-command]'))b.onclick=()=>{if(s.busy||s.next)return;const kind=b.dataset.mateCommand;$('mate_pick_mode').value=kind==='insert'?'rim':'face';$('mate_pick_mode').onchange();s.preferredKind=kind;renderAssemblyMatePicks(s);$('mate_result').textContent=kind==='insert'?'Pick the two circular mating rims on separate components':'Pick the two planar mating faces on separate components';};
    $('mate_kind').onchange=()=>{s.preferredKind=$('mate_kind').value;s.flip=false;renderAssemblyMatePicks(s)};
    $('mate_flip').onclick=()=>{const k=$('mate_kind');if(k.value==='insert')s.flip=!s.flip;else if(k.value==='mate'||k.value==='flush'){k.value=k.value==='mate'?'flush':'mate';s.preferredKind=k.value}renderAssemblyMatePicks(s)};
    $('mate_offset').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();e.stopPropagation();$('mate_add').click();c.focus()}});
    $('mate_clear').onclick=()=>{if(s.busy||s.next)return;s.picks=[];s.flip=false;renderAssemblyMatePicks(s)};
    $('mate_add').onclick=()=>{if(s.busy||s.next||s.picks.length!==2)return;const [a,b]=s.picks,kind=$('mate_kind').value,offset=['mate','flush','insert'].includes(kind)?parseLength($('mate_offset').value):0;if(!Number.isFinite(offset)||(['mate','flush','insert'].includes(kind)&&!$('mate_offset').value.trim())||!$('mate_kind').value){status('Enter a valid offset and constraint',true);return}s.rows.push({kind,a:a.component,b:b.component,datum_a:copy(a.datum),datum_b:copy(b.datum),offset_mm:offset,...(kind==='insert'?{flip:!!s.flip}:{})});s.picks=[];s.flip=false;renderAssemblyMatePicks(s);renderAssemblyMateRows(s)};
    $('mate_quick_preview').onclick=()=>{if($('mate_add').disabled)return;const count=s.rows.length;$('mate_add').click();if(s.rows.length===count+1)$('mate_preview').click()};
    $('mate_cancel').onclick=()=>closeAssemblyMates(s);
    $('mate_preview').onclick=async()=>{if(s.busy||s.next)return;try{const next=assemblyMateDocument(s);s.busy=true;s.panel.querySelectorAll('[data-mate-ground]').forEach(e=>e.disabled=true);renderAssemblyMateRows(s);renderAssemblyMatePicks(s);const serial=++s.serial;$('mate_result').textContent='Solving constraints…';const d=await generationCall({operation:'mechanical_assembly_mate_preview',model:next});if(!mateSessionActive(s)||s.serial!==serial)return;s.next=next;s.previewFaces=d.face_meshes;showMesh(d.mesh);showMateDiagnostics(s,d);renderMateMotion(s,d);const receipt=d.relationship_receipts.find(r=>r.kind==='simultaneous_placement');$('mate_result').textContent=receipt?'Remaining DOF: '+receipt.remaining_dof+' · rank '+receipt.jacobian_rank:'Solved placement';$('mate_apply').disabled=false;$('mate_reset').disabled=false;s.panel.querySelectorAll('[data-mate-ground]').forEach(e=>e.disabled=true)}catch(e){if(mateSessionActive(s))$('mate_result').textContent=e.message}finally{if(mateSessionActive(s)){s.busy=false;if(!s.next)s.panel.querySelectorAll('[data-mate-ground]').forEach(e=>e.disabled=false);renderAssemblyMatePicks(s);renderAssemblyMateRows(s)}}};
    $('mate_reset').onclick=()=>{if(s.busy)return;s.next=null;s.motionDrag=null;s.previewFaces=[];$('mate_motion').hidden=true;s.mobility=[];s.interferences=[];$('mate_diagnostics').replaceChildren();showMesh(s.original);$('mate_apply').disabled=true;$('mate_reset').disabled=true;s.panel.querySelectorAll('[data-mate-ground]').forEach(e=>e.disabled=false);$('mate_result').textContent='Preview reset';renderAssemblyMatePicks(s);renderAssemblyMateRows(s)};
    $('mate_apply').onclick=async()=>{if(s.busy||!s.next||!mateSessionActive(s))return;s.busy=true;$('mate_apply').disabled=true;$('mate_cancel').disabled=true;const ok=await commit(copy(s.next),null);if(ok){assemblyMateSession=null;return}if(mateSessionActive(s)){s.busy=false;$('mate_apply').disabled=false;$('mate_cancel').disabled=false}};
    renderAssemblyMatePicks(s);renderAssemblyMateRows(s);
    try{const d=await generationCall({operation:'mechanical_assembly_mate_preview',model:copy(base)});if(!mateSessionActive(s))return;s.faces=d.face_meshes;s.baseFaces=d.face_meshes;s.rims=d.circular_rims||[];showMateDiagnostics(s,d);$('mate_result').textContent='Pick two faces on separate components';s.busy=false;renderAssemblyMatePicks(s);renderAssemblyMateRows(s)}catch(e){if(mateSessionActive(s)){s.busy=false;renderAssemblyMatePicks(s);renderAssemblyMateRows(s);$('mate_result').textContent=e.message;status(e.message,true)}}
}
function pickAssemblyRim(s,x,y){
    let best=null,bestDistance=9,bestDepth=-Infinity;
    for(const rim of s.rims){
        if(s.picks.length===1&&s.picks[0]?.component===rim.component)continue;
        const points=rim.points.map(p=>project(p));
        for(let i=1;i<points.length;i++){
            const a=points[i-1],b=points[i],dx=b[0]-a[0],dy=b[1]-a[1],den=dx*dx+dy*dy;
            if(den<1e-10)continue;
            const t=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/den));
            const px=a[0]+t*dx,py=a[1]+t*dy,z=a[2]+t*(b[2]-a[2]);
            const distance=Math.hypot(x-px,y-py);
            if(distance>bestDistance||distance===bestDistance&&z<=bestDepth)continue;
            // Reject occluded rim segments using the existing face depth test.
            const front=frontFace(px,py,{face_meshes:s.faces});
            if(front.z>z+Math.max(.15,1/view.zoom))continue;
            best=rim;bestDistance=distance;bestDepth=z;
        }
    }
    return best;
}
c.addEventListener('pointerdown',e=>{const s=assemblyMateSession;if(!s||!mateSessionActive(s)||e.button!==0||keyMode)return;e.stopImmediatePropagation();if(s.busy)return;if(s.next){startMateDrag(s,e);return}const rimMode=$('mate_pick_mode').value==='rim';const hit=rimMode?pickAssemblyRim(s,...loc(e)):frontFace(...loc(e),{face_meshes:s.faces}).hit;if(!hit?.datum){status(rimMode?'Select a visible circular rim':'Select a visible planar or cylindrical face',true);return}if(s.picks.length===2)s.picks=[];if(s.picks[0]?.component===hit.component){status('Choose a face on a different component',true);return}if(['mate','flush'].includes(s.preferredKind)&&hit.kind!=='PLANE'){status('Choose a planar face for '+s.preferredKind,true);return}s.picks.push(hit);s.rimHover=null;s.hover=null;renderAssemblyMatePicks(s);if(s.picks.length===2&&!$('mate_offset').disabled){$('mate_offset').focus();$('mate_offset').select()}},true);
c.addEventListener('pointermove',e=>{
    const s=assemblyMateSession;if(!s||!mateSessionActive(s)||s.busy||s.next||keyMode||drag||e.buttons)return;
    const rimMode=$('mate_pick_mode').value==='rim',hit=rimMode?pickAssemblyRim(s,...loc(e)):frontFace(...loc(e),{face_meshes:s.faces}).hit;
    const allowed=hit?.datum&&hit.component!==s.picks[0]?.component&&(!['mate','flush'].includes(s.preferredKind)||hit.kind==='PLANE');
    const rim=rimMode&&allowed?hit:null,face=!rimMode&&allowed?hit:null;
    if(rim!==s.rimHover||face!==s.hover){s.rimHover=rim;s.hover=face;draw()}
},true);
c.addEventListener('pointerleave',()=>{const s=assemblyMateSession;if(s&&(s.rimHover||s.hover)){s.rimHover=null;s.hover=null;draw()}},true);
function renderMateMotion(s,d){
    const panel=$('mate_motion');panel.replaceChildren();panel.hidden=true;
    const receipt=d.relationship_receipts.find(r=>r.kind==='simultaneous_placement');
    if(!s.next||!receipt||receipt.grounded.length!==1||receipt.solved_components.length!==1)return;
    const m=receipt.component_mobility.find(v=>v.component===receipt.solved_components[0]);if(!m)return;
    const modes=[];
    if(m.translation_directions.length===1)modes.push(['translation','Translate ('+lengthUnit()+')']);
    if(m.rotation_axes.length===1)modes.push(['rotation','Rotate (degrees)']);
    if(!modes.length&&!d.joint_candidate)return;
    panel.hidden=false;const title=document.createElement('h3');title.textContent=modes.length?'Sampled motion preview':'Rigid placement';panel.append(title);
    const pick=document.createElement('select');pick.id='mate_motion_kind';pick.setAttribute('aria-label','Motion type');
    for(const [k,label] of modes){const o=document.createElement('option');o.value=k;o.textContent=label;pick.append(o)}
    const amount=document.createElement('input');amount.id='mate_motion_amount';amount.type='number';amount.step='any';amount.value='0';amount.setAttribute('aria-label','Motion amount');
    const run=document.createElement('button');run.id='mate_motion_run';run.textContent='Preview motion';run.onclick=()=>{if(amount.value.trim())requestMateMotion(s,m.component,pick.value,Number(amount.value)*(pick.value==='translation'?lengthScale():1))};
    const hint=document.createElement('p');hint.textContent='Drag a movable component along its visible translation direction, or enter a movement. Motion is solved at sampled poses, not continuously collision-certified.';
    const result=document.createElement('p');result.id='mate_motion_result';result.setAttribute('role','status');
    if(d.motion)result.textContent=d.motion.interfering_samples+' of '+d.motion.frames.length+' sampled poses interfere';
    if(modes.length)panel.append(pick,amount,run,hint);
    panel.append(result);
    const joint=d.joint_candidate;
    if(!joint)return;
    const note=document.createElement('p');note.textContent='Detected joint candidate: '+(joint.kind==='fixed'?'Rigid':joint.kind);panel.append(note);
    if(!joint.convertible)return;
    const rel=s.next.mechanical_relationships;
    if(s.next.features.length!==2||s.next.parameters&&Object.keys(s.next.parameters).length||rel?.axes?.length||rel?.dimensions?.length||rel?.placements?.length)return;
    const rigid=joint.kind==='fixed',cylindrical=joint.kind==='cylindrical',unit=joint.kind==='slider'?lengthUnit():'degrees';
    const labels=rigid?[]:cylindrical?['Translation minimum ('+lengthUnit()+')','Translation maximum ('+lengthUnit()+')','Rotation minimum (degrees)','Rotation maximum (degrees)']:['Minimum ('+unit+')','Maximum ('+unit+')'];
    const bounds=labels.map(label=>{const input=document.createElement('input');input.type='number';input.step='any';input.placeholder=label;input.setAttribute('aria-label','Joint '+label.toLowerCase());panel.append(input);return input});
    const convert=document.createElement('button');convert.id='mate_convert_joint';convert.textContent='Preview native '+(rigid?'rigid':joint.kind)+' joint';
    const warning=document.createElement('p');warning.textContent='Conversion replaces the active mate constraints with a native joint at this zero pose. '+(rigid?'Rigid placement has no remaining travel. ':'Enter travel limits containing zero. ')+'Applying is explicit.';
    convert.onclick=async()=>{
        if(!mateSessionActive(s)||s.busy||!s.next||bounds.some(b=>!b.value.trim()))return;
        const factor=joint.kind==='slider'||cylindrical?lengthScale():1;
        const lo=rigid?0:cylindrical?{translation_mm:Number(bounds[0].value)*factor,rotation_deg:Number(bounds[2].value)}:Number(bounds[0].value)*factor,hi=rigid?0:cylindrical?{translation_mm:Number(bounds[1].value)*factor,rotation_deg:Number(bounds[3].value)}:Number(bounds[1].value)*factor;
        s.busy=true;const serial=++s.serial;convert.disabled=true;run.disabled=true;$('mate_apply').disabled=true;$('mate_reset').disabled=true;
        result.textContent='Checking joint conversion…';
        try{
            const data=await generationCall({operation:'mechanical_joint_conversion',model:copy(s.next),joint:{kind:joint.kind,min:lo,max:hi,samples:rigid?1:cylindrical?3:11}});
            if(!mateSessionActive(s)||serial!==s.serial)return;
            s.next=data.model;s.previewFaces=[];s.mobility=[];s.interferences=[];showMesh(data.mesh);
            $('mate_diagnostics').replaceChildren();panel.replaceChildren();const summary=document.createElement('p');
            summary.textContent='Native '+data.conversion.kind+' joint · '+data.conversion.interfering_samples+' of '+data.conversion.frames.length+' sampled poses interfere. Apply to replace constraints, or reset.';
            panel.append(summary);$('mate_result').textContent='Native joint conversion preview';
        }catch(e){if(mateSessionActive(s))result.textContent=e.message}
        finally{if(mateSessionActive(s)&&serial===s.serial){s.busy=false;convert.disabled=false;run.disabled=false;$('mate_apply').disabled=false;$('mate_reset').disabled=false}}
    };
    panel.append(convert,warning);
}
async function requestMateMotion(s,component,kind,amount){
    if(!mateSessionActive(s)||!s.next||s.busy||!Number.isFinite(amount))return;
    s.busy=true;const serial=++s.serial;const run=$('mate_motion_run');run.disabled=true;$('mate_apply').disabled=true;$('mate_reset').disabled=true;
    $('mate_motion_result').textContent='Checking motion at 11 poses…';
    try{
        const d=await generationCall({operation:'mechanical_assembly_motion_preview',model:copy(s.next),motion:{component,kind,amount,samples:11}});
        if(!mateSessionActive(s)||serial!==s.serial)return;
        s.next=d.model;s.previewFaces=d.face_meshes;showMesh(d.mesh);showMateDiagnostics(s,d);renderMateMotion(s,d);
        const receipt=d.relationship_receipts.find(r=>r.kind==='simultaneous_placement');
        $('mate_result').textContent='Remaining DOF: '+receipt.remaining_dof+' · sampled motion preview';
    }catch(e){if(mateSessionActive(s))$('mate_motion_result').textContent=e.message}
    finally{if(mateSessionActive(s)&&serial===s.serial){s.busy=false;$('mate_apply').disabled=false;$('mate_reset').disabled=false;const b=$('mate_motion_run');if(b)b.disabled=false}}
}
function startMateDrag(s,e){
    if($('mate_motion').hidden)return;
    const hit=frontFace(...loc(e),{face_meshes:s.previewFaces}).hit;
    const m=s.mobility.find(v=>v.component===hit?.component&&v.state==='constrained');
    if(!m||m.translation_directions.length!==1){status('Select a component with a unique translation direction',true);return}
    const d=m.translation_directions[0].slice(),index=d.reduce((best,v,i)=>Math.abs(v)>Math.abs(d[best])?i:best,0);
    if(d[index]<0)for(let i=0;i<3;i++)d[i]=-d[i];
    const p=project(m.origin_mm),q=project(m.origin_mm.map((v,i)=>v+d[i]));
    const dx=q[0]-p[0],dy=q[1]-p[1],den=dx*dx+dy*dy;
    if(den<.01){status('Orbit to expose the translation direction or enter a numerical movement',true);return}
    s.motionDrag={id:e.pointerId,component:m.component,start:loc(e),dx,dy,den};c.setPointerCapture(e.pointerId);
}
c.addEventListener('pointerup',e=>{
    const s=assemblyMateSession,d=s?.motionDrag;if(!d||d.id!==e.pointerId)return;
    s.motionDrag=null;if(c.hasPointerCapture(e.pointerId))c.releasePointerCapture(e.pointerId);
    if(!mateSessionActive(s))return;e.stopImmediatePropagation();
    const p=loc(e),amount=((p[0]-d.start[0])*d.dx+(p[1]-d.start[1])*d.dy)/d.den;
    if(Math.hypot(p[0]-d.start[0],p[1]-d.start[1])>=3)requestMateMotion(s,d.component,'translation',amount);
},true);
c.addEventListener('pointercancel',()=>{if(assemblyMateSession)assemblyMateSession.motionDrag=null},true);
const assemblyMateDraw=draw;draw=function(){assemblyMateDraw();const s=assemblyMateSession;if(!s||!mateSessionActive(s))return;ctx.save();if(s.next){drawMateMobility(s);ctx.restore();return}if(s.hover&&!s.picks.includes(s.hover)){ctx.fillStyle='#6cddbf44';for(const t of s.hover.triangles){ctx.beginPath();t.forEach((j,k)=>{const p=project(s.hover.vertices[j]);k?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.fill()}}if(s.rimHover&&$('mate_pick_mode').value==='rim'&&!s.picks.includes(s.rimHover)){ctx.strokeStyle='#6cddbf';ctx.lineWidth=3;ctx.beginPath();s.rimHover.points.forEach((v,j)=>{const p=project(v);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.stroke()}for(const [i,f] of s.picks.entries()){ctx.strokeStyle=i?'#62c9ff':'#bcf36b';ctx.lineWidth=1.4;if(f.points){ctx.lineWidth=3;ctx.beginPath();f.points.forEach((v,j)=>{const p=project(v);j?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.stroke();continue}for(const t of f.triangles){ctx.beginPath();t.forEach((j,k)=>{const p=project(f.vertices[j]);k?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.closePath();ctx.stroke()}}ctx.restore()};
function drawMateMobility(s){
    const length=Math.max(.001,Math.min(50,34/view.zoom));
    const bad=new Set(s.interferences.flatMap(h=>[h.a,h.b]));
    for(const m of s.mobility){
        const p=project(m.origin_mm);ctx.font='11px sans-serif';ctx.fillStyle=bad.has(m.component)?'#ff8a80':'#e6e6e6';ctx.fillText(matePartName(s,m.component)+' · '+(m.state==='grounded'?'G':m.local_dof+' DOF'),p[0]+7,p[1]-7);
        for(const [axes,rotation] of [[m.translation_directions,false],[m.rotation_axes,true]])for(const d of axes){
            const a=project(m.origin_mm.map((v,i)=>v-d[i]*length)),b=project(m.origin_mm.map((v,i)=>v+d[i]*length));
            ctx.strokeStyle=rotation?'#62c9ff':'#bcf36b';ctx.lineWidth=2;ctx.setLineDash(rotation?[4,3]:[]);ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);ctx.stroke();ctx.setLineDash([]);
            ctx.fillStyle=ctx.strokeStyle;ctx.fillText(rotation?'R':'T',b[0]+3,b[1]);
        }
        if(!m.local_dof){ctx.fillStyle='#bcf36b';ctx.fillRect(p[0]-3,p[1]-3,6,6)}
    }
}
new MutationObserver(()=>{const s=assemblyMateSession;if(s&&!mateSessionActive(s))closeAssemblyMates(s,model===s.base)}).observe($('form'),{childList:true});
document.addEventListener('keydown',e=>{const s=assemblyMateSession;if(s&&mateSessionActive(s)&&e.key==='Escape'&&!s.busy){e.preventDefault();e.stopImmediatePropagation();closeAssemblyMates(s)}},true);
$('assembly_mates').onclick=openAssemblyMates;

// Cylindrical joint positions are edited independently; scalar joint controls do not reinterpret objects.
const cylinderRenderForm=renderForm;
renderForm=function(){
    cylinderRenderForm();
    if(draft?.type!=='component'||draft.joint?.kind!=='cylindrical')return;
    const f=draft,j=f.joint;
    const kind=$('joint_kind');
    if(!kind)return;
    const opt=document.createElement('option');opt.value='cylindrical';opt.textContent='Cylindrical (translation + rotation)';kind.append(opt);kind.value='cylindrical';kind.disabled=true;
    for(const id of ['joint_min','joint_max','joint_value','c_kind','c_source','c_driver_teeth','c_driven_teeth','c_pitch_radius','c_lead','c_ratio','c_sign','c_offset']){
        const input=$(id);if(input)input.closest('.field')?.setAttribute('hidden','');
    }
    const actions=$('form').querySelector('.actions'),box=document.createElement('div');box.id='cylindrical_coordinates';
    const inputs={};
    for(const [k,label,factor] of [['translation_mm','Translation ('+lengthUnit()+')',lengthScale()],['rotation_deg','Rotation (degrees)',1]]){
        for(const [key,title] of [['min','Minimum'],['max','Maximum'],['value','Position']]){
            const line=document.createElement('label');line.textContent=label+' '+title;
            const input=document.createElement('input');input.type='number';input.step='any';input.value=String(j[key][k]/factor);input.setAttribute('aria-label',label+' '+title);line.append(input);box.append(line);
            inputs[key+'_'+k]={input,factor};
        }
    }
    actions.before(box);
    $('apply').onclick=()=>{
        try{
            formValues();f.parent=$('joint_parent').value||null;
            const joint={kind:'cylindrical',axis:JSON.parse($('joint_axis').value),pivot:JSON.parse($('joint_pivot').value)};
            for(const key of ['min','max','value']){
                joint[key]={};
                for(const k of ['translation_mm','rotation_deg']){const {input,factor}=inputs[key+'_'+k];if(!input.value.trim()||!Number.isFinite(Number(input.value)))throw Error('Enter finite cylindrical coordinates');joint[key][k]=Number(input.value)*factor}
            }
            f.joint=joint;apply(copy(f));
        }catch(e){status(e.message,true)}
    };
};

// Synchronized native motion program: edits and playback remain transient until Apply.
let sequenceSession=null;
function sequenceActive(s){return sequenceSession===s&&model===s.base&&$('sequence_panel')===s.panel&&!draft}
function sequenceClose(s,restore=true){if(sequenceSession!==s)return;sequenceSession=null;s.serial++;s.play=false;s.playToken=(s.playToken||0)+1;if(restore&&model===s.base){showMesh(s.original);if(!draft)renderForm()}}
function sequenceChannels(parts){return parts.flatMap(f=>f.joint.kind==='cylindrical'?[{id:f.id,key:'translation_mm',linear:true},{id:f.id,key:'rotation_deg',linear:false}]:[{id:f.id,key:null,linear:f.joint.kind==='slider'}])}
function sequenceDocument(base,joints,program){const next=copy(base);for(const [id,value] of Object.entries(joints)){const f=next.features.find(x=>x.id===id);if(!f||f.suppressed||!f.joint||f.joint.coupling)throw Error('Stale motion joint');f.joint.value=copy(value)}if(program)next.motion_program=copy(program);return next}
function sequenceInvalidate(s){s.serial++;s.play=false;s.playToken=(s.playToken||0)+1;s.report=null;s.index=null;s.busy=false;showMesh(s.original);$('seq_status').textContent='Edit keyframes, then check motion';sequenceButtons(s);draw()}
function sequenceButtons(s){const ready=!!s.report&&!s.busy;$('seq_check').disabled=s.busy;$('seq_scrub').disabled=!ready;$('seq_play').disabled=!ready;$('seq_play').textContent=s.play?'Stop':s.report?.profile?.startsWith('quintic_')?'Play timed':'Play samples';$('seq_save').disabled=!ready||!!s.report&&!s.report.passed&&s.requireClear;$('seq_apply').disabled=$('seq_save').disabled||s.index===null;$('seq_add').disabled=s.busy||s.rows.length>=20;$('seq_samples').disabled=s.busy||!!$('seq_timed')?.checked;for(const e of $('seq_timing_controls')?.querySelectorAll('input')||[])e.disabled=s.busy||s.timingUnsupported;for(const e of $('seq_route_controls')?.querySelectorAll('input,select,button')||[])e.disabled=s.busy;for(const e of $('seq_rows').querySelectorAll('input,button'))e.disabled=s.busy||(e.tagName==='BUTTON'&&s.rows.length<=2)}
function sequenceRows(s){const table=$('seq_rows');table.replaceChildren();for(const [i,row] of s.rows.entries()){const div=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent='Keyframe '+(i+1);div.append(legend);function input(label,v,factor,set){const l=document.createElement('label');l.textContent=label;const el=document.createElement('input');el.type='number';el.step='any';el.value=v===null?'':String(v/factor);el.setAttribute('aria-label','Keyframe '+(i+1)+' '+label);el.oninput=()=>{set(el.value.trim()&&Number.isFinite(Number(el.value))?Number(el.value)*factor:null);sequenceInvalidate(s)};l.append(el);div.append(l)}input('Time (s)',row.time,1,v=>row.time=v);for(const ch of s.channels){const f=s.parts.find(p=>p.id===ch.id),label=(f.name||f.id)+(ch.key?' '+(ch.linear?'translation':'rotation'):'')+' ('+(ch.linear?lengthUnit():'deg')+')';input(label,ch.key?row.joints[ch.id][ch.key]:row.joints[ch.id],ch.linear?lengthScale():1,v=>{if(ch.key)row.joints[ch.id][ch.key]=v;else row.joints[ch.id]=v})}const del=document.createElement('button');del.textContent='Remove keyframe';del.onclick=()=>{if(s.rows.length>2){s.rows.splice(i,1);sequenceInvalidate(s);sequenceRows(s)}};div.append(del);table.append(div)}sequenceButtons(s)}
function sequenceProgram(s){const samples=Number($('seq_samples').value);if(!Number.isInteger(samples)||samples<2||samples>101)throw Error('Choose 2–101 samples per segment');if(s.rows.some((r,i)=>!Number.isFinite(r.time)||(i&&r.time<=s.rows[i-1].time)||s.channels.some(ch=>!Number.isFinite(ch.key?r.joints[ch.id][ch.key]:r.joints[ch.id]))))throw Error('Enter finite coordinates and strictly increasing times');const program={keyframes:copy(s.rows),samples_per_segment:samples,...sequenceClearance(s)};if($('seq_timed')?.checked)program.timing=sequenceTimingSettings(s);return program}
async function sequenceFrame(s,index){if(!sequenceActive(s)||!s.report)return false;const serial=++s.serial;const frame=s.report.frames[index];s.index=null;$('seq_apply').disabled=true;try{const data=await build(sequenceDocument(s.base,frame.joints));if(!sequenceActive(s)||serial!==s.serial)return false;s.index=index;showMesh(data);$('seq_scrub').value=String(index);$('seq_frame').textContent='t = '+Number(frame.time.toPrecision(6))+' s · '+(frame.interferences.length?frame.interferences.map(h=>h.a+' / '+h.b+' ('+Number((h.volume_mm3/lengthScale()**3).toPrecision(5))+' '+lengthUnit()+'³)').join('; '):'No interference at this pose');$('seq_frame').textContent+=(frame.minimum_clearance_mm==null?'':' · clearance '+Number((frame.minimum_clearance_mm/lengthScale()).toPrecision(5))+' '+lengthUnit())+(frame.clearance_violations?.length?' · minimum clearance violated':'');if(frame.velocity)$('seq_frame').textContent+=' · '+sequenceDerivatives(s,frame);$('seq_apply').disabled=s.busy||!!s.requireClear&&!s.report.passed;draw();return true}catch(e){if(sequenceActive(s)&&serial===s.serial)$('seq_status').textContent=e.message;return false}}
async function openMotionSequence(){
    if(draft||assemblyMateSession){status('Finish or cancel the current command first',true);return}if(sequenceSession)sequenceClose(sequenceSession);closeMotion();
    const parts=model.features.filter(f=>!f.suppressed&&f.type==='component'&&['slider','revolute','cylindrical'].includes(f.joint?.kind)&&!f.joint.coupling&&!model.loop_closure?.passive_joints.includes(f.id));if(!parts.length||parts.length>12){status('Select one to twelve independent moving joints',true);return}
    const base=model,original=mesh,initial=Object.fromEntries(parts.map(f=>[f.id,copy(f.joint.value??0)]));let rows=[{time:0,joints:copy(initial)},{time:1,joints:copy(initial)}],samples=5;
    if(base.motion_program){const p=base.motion_program;if(p.timing&&(base.loop_closure||base.features.some(f=>!f.suppressed&&f.joint?.coupling))){status('Saved timed program is incompatible with this assembly',true);return}if(p.clearance_pairs?.length>1){status('This program monitors multiple clearance pairs; edit through the headless API to preserve them',true);return}if(!Array.isArray(p.keyframes)||p.keyframes.length<2||p.keyframes.length>20||p.keyframes.some(r=>!r.joints||JSON.stringify(Object.keys(r.joints).sort())!==JSON.stringify(Object.keys(initial).sort())||parts.some(f=>f.joint.kind==='cylindrical'?(!r.joints[f.id]||!Number.isFinite(r.joints[f.id].translation_mm)||!Number.isFinite(r.joints[f.id].rotation_deg)):!Number.isFinite(r.joints[f.id])))){status('Saved motion program has stale joint references; repair or remove it before editing',true);return}rows=copy(p.keyframes);samples=p.samples_per_segment}
    $('form').innerHTML='<section id="sequence_panel"><h3>Motion sequence</h3><p>Edit synchronized keyframes. Preview and playback do not change the document.</p><div id="seq_rows"></div><div id="seq_route_controls"></div><div id="seq_timing_controls"></div><button id="seq_add">Add keyframe</button><label for="seq_samples">Samples per segment</label><input id="seq_samples" type="number" min="2" max="101"><button id="seq_check" class="primary">Check motion</button><p id="seq_status" role="status">Edit keyframes, then check motion</p><input id="seq_scrub" type="range" min="0" max="0" value="0" step="1" aria-label="Sampled motion frame"><p id="seq_frame"></p><button id="seq_play">Play samples</button><div class="actions"><button id="seq_save">Save program</button><button id="seq_apply">Apply frame + program</button><button id="seq_close">Cancel</button></div><p>Interference checks cover sampled poses only. Timed playback follows calculated timestamps when rendering permits; ordinary playback follows sample order.</p></section>';
    const s={base,original,parts,channels:sequenceChannels(parts),panel:$('sequence_panel'),rows,serial:0,report:null,index:null,busy:false,play:false};sequenceSession=s;$('seq_samples').value=samples;
    $('seq_add').onclick=()=>{if(s.rows.length>=20)return;const last=s.rows.at(-1);s.rows.push({time:Number.isFinite(last.time)?last.time+1:s.rows.length,joints:copy(last.joints)});sequenceInvalidate(s);sequenceRows(s)};
    $('seq_samples').oninput=()=>sequenceInvalidate(s);$('seq_close').onclick=()=>sequenceClose(s);
    $('seq_check').onclick=async()=>{if(s.busy)return;try{const program=sequenceProgram(s);s.requireClear=s.requireClear||program.minimum_clearance_mm>0||!!program.timing;s.busy=true;s.play=false;s.playToken=(s.playToken||0)+1;s.report=null;s.index=null;const serial=++s.serial;sequenceButtons(s);$('seq_status').textContent='Checking native solid intersections…';const r=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(sequenceMotionRequest(s.base,program))});const data=await r.json();if(!sequenceActive(s)||serial!==s.serial)return;if(!r.ok)throw Error(data.error);if(program.timing){if(!data.passed)throw Error('Timed trajectory rejected: '+data.failure_reason);if(!Array.isArray(data.frames)||!data.frames.length)throw Error('No verified timed poses');data.frames=data.frames.map(f=>({...f,time:f.time_s}));}s.report=data;s.program=program;s.busy=false;$('seq_scrub').max=String(data.frames.length-1);$('seq_status').textContent=data.frames.filter(f=>f.interferences.length).length+' / '+data.frames.length+' sampled poses interfere'+(data.frames.some(f=>f.clearance_violations?.length)?' · '+data.frames.filter(f=>f.clearance_violations?.length).length+' clearance violations':'')+(program.timing?' · '+Number(data.duration_s.toPrecision(6))+' s synchronized duration':'');sequenceButtons(s);await sequenceFrame(s,0)}catch(e){if(sequenceActive(s)){s.busy=false;$('seq_status').textContent=e.message;sequenceButtons(s)}}};
    $('seq_scrub').oninput=()=>{s.play=false;s.playToken=(s.playToken||0)+1;sequenceButtons(s);sequenceFrame(s,Number($('seq_scrub').value))};
    $('seq_play').onclick=()=>playSequence(s);
    async function save(frame){if(s.busy||!s.report||s.requireClear&&!s.report.passed||frame&&s.index===null)return;s.play=false;s.playToken=(s.playToken||0)+1;s.busy=true;s.serial++;sequenceButtons(s);const next=sequenceDocument(s.base,frame?s.report.frames[s.index].joints:{},s.program);const ok=await commit(next,null);if(ok)sequenceClose(s,false);else if(sequenceActive(s)){s.busy=false;sequenceButtons(s)}}
    $('seq_save').onclick=()=>save(false);$('seq_apply').onclick=()=>save(true);installSequenceRoute(s);installSequenceTiming(s);sequenceRows(s);
}
new MutationObserver(()=>{const s=sequenceSession;if(s&&!sequenceActive(s))sequenceClose(s,model===s.base)}).observe($('form'),{childList:true});
document.addEventListener('keydown',e=>{const s=sequenceSession;if(s&&sequenceActive(s)&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();sequenceClose(s)}},true);
$('motion_sequence_editor').onclick=openMotionSequence;


// Route planning uses the same headless operation and native sequence verifier.
function sequenceClearance(s){
    const amount=$('seq_clearance'),minimum=amount?Number(amount.value)*lengthScale():0;
    if(amount&&!amount.value.trim()||!Number.isFinite(minimum)||minimum<0)throw Error('Enter nonnegative clearance');
    const a=$('seq_clear_a')?.value,b=$('seq_clear_b')?.value;
    if((a||b)&&(!a||!b||a===b))throw Error('Select two different clearance components');
    if(minimum>0&&(!a||!b))throw Error('Select a monitored clearance pair');
    return {minimum_clearance_mm:minimum,clearance_pairs:a&&b?[[a,b]]:[],trace_component:$('seq_trace')?.value||null};
}
function installSequenceRoute(s){
    const host=$('seq_route_controls'),saved=s.base.motion_program||{},parts=s.base.features.filter(f=>f.type==='component'&&!f.suppressed);
    function selectPart(id,label,value){
        const l=document.createElement('label');l.textContent=label;const e=document.createElement('select');e.id=id;e.setAttribute('aria-label',label);
        for(const f of [{id:'',name:'None'},...parts]){const o=document.createElement('option');o.value=f.id;o.textContent=f.name||f.id;e.append(o)}
        e.value=value||'';l.append(e);host.append(l);e.onchange=()=>sequenceInvalidate(s);return e
    }
    const title=document.createElement('h3');title.textContent='Plan route and clearance';host.append(title);
    const l=document.createElement('label');l.textContent='Minimum clearance ('+lengthUnit()+')';const amount=document.createElement('input');amount.id='seq_clearance';amount.type='number';amount.step='any';amount.min='0';amount.value=String((saved.minimum_clearance_mm||0)/lengthScale());l.append(amount);host.append(l);amount.oninput=()=>sequenceInvalidate(s);
    selectPart('seq_clear_a','Clearance component A',saved.clearance_pairs?.[0]?.[0]);
    selectPart('seq_clear_b','Clearance component B',saved.clearance_pairs?.[0]?.[1]);
    selectPart('seq_trace','Trace component center',saved.trace_component||s.parts.at(-1)?.id);
    const resolutions=[];
    for(const ch of s.channels){
        const f=s.parts.find(p=>p.id===ch.id),factor=ch.linear?lengthScale():1,label='Search step '+(f.name||f.id)+(ch.key?' '+(ch.linear?'translation':'rotation'):'')+' ('+(ch.linear?lengthUnit():'deg')+')';
        const l=document.createElement('label');l.textContent=label;const e=document.createElement('input');e.type='number';e.step='any';e.min='0';e.value=String(ch.linear?2/factor:5);e.setAttribute('aria-label',label);l.append(e);host.append(l);resolutions.push({ch,e,factor});
    }
    const button=document.createElement('button');button.id='seq_plan';button.textContent='Plan to last keyframe';host.append(button);
    const hint=document.createElement('p');hint.textContent='Plans from the saved assembly pose to the last keyframe. Replaces editable keyframes only after a successful search. Selected pair clearance is sampled; all solid overlaps are checked.';host.append(hint);
    s.requireClear=!!saved.minimum_clearance_mm;
    button.onclick=async()=>{
        if(s.busy||!sequenceActive(s))return;
        try{
            const clearance=sequenceClearance(s),goal=copy(s.rows.at(-1).joints),resolution={};
            for(const {ch,e,factor} of resolutions){const v=Number(e.value)*factor;if(!e.value.trim()||!Number.isFinite(v)||v<=0)throw Error('Enter positive search steps');if(ch.key)(resolution[ch.id]??={})[ch.key]=v;else resolution[ch.id]=v}
            s.serial++;s.play=false;s.playToken=(s.playToken||0)+1;s.report=null;s.index=null;s.busy=true;const serial=s.serial;sequenceButtons(s);$('seq_status').textContent='Searching native joint space…';
            const res=await fetch('/api/motion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,operation:'trajectory_plan',model:s.base,parameters:{goal,resolution,...clearance,max_checks:1200}})}),data=await res.json();
            if(!sequenceActive(s)||serial!==s.serial)return;
            if(!res.ok)throw Error(data.error);
            if(!data.passed)throw Error('Route not found: '+data.failure_reason+' ('+data.pose_checks+' poses checked)');
            const count=data.keyframes.length,samples=data.samples_per_segment;
            if(count<2||count>20||samples>101||(count-1)*(samples-1)+1>201)throw Error('Route exceeds the editable sequence budget; refine the search');
            s.rows=data.keyframes.map((q,i)=>({time:i,joints:copy(q)}));$('seq_samples').value=String(samples);s.requireClear=true;s.busy=false;
            sequenceRows(s);$('seq_status').textContent='Route found; rechecking imported motion…';
            await $('seq_check').onclick();
        }catch(e){if(sequenceActive(s)){s.busy=false;$('seq_status').textContent=e.message;sequenceButtons(s)}}
    };
}
const sequenceTraceDraw=draw;
draw=function(){
    sequenceTraceDraw();const s=sequenceSession;
    if(!s||!sequenceActive(s)||!s.report)return;
    const frames=s.report.frames.filter(f=>Array.isArray(f.trace_mm));if(!frames.length)return;
    ctx.save();ctx.strokeStyle='#62c9ff';ctx.lineWidth=2;ctx.setLineDash([5,3]);ctx.beginPath();
    frames.forEach((f,i)=>{const p=project(f.trace_mm);i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});ctx.stroke();ctx.setLineDash([]);
    frames.forEach(f=>{const p=project(f.trace_mm);ctx.fillStyle=f.interferences.length||f.clearance_violations?.length?'#ff8a80':'#62c9ff';ctx.fillRect(p[0]-2,p[1]-2,4,4)});
    ctx.restore();
};


function sequenceMotionRequest(base,program){
    if(!program.timing)return {version:1,operation:'motion_sequence',model:base,parameters:program};
    const {timing,keyframes,samples_per_segment,...clearance}=program;
    return {version:1,operation:'timed_trajectory',model:sequenceDocument(base,keyframes[0].joints),parameters:{waypoints:keyframes.map(f=>copy(f.joints)),...copy(timing),...clearance}};
}
function sequenceTimingSettings(s){
    const out={velocity_limits:{},acceleration_limits:{},resolution:{},max_dt_s:0,clearance_refine_mm:0,max_samples:1000};
    function read(input,factor,positive=true){
        const v=Number(input.value)*factor;
        if(!input.value.trim()||!Number.isFinite(v)||(positive?v<=0:v<0))throw Error('Enter valid '+input.getAttribute('aria-label'));
        return v;
    }
    const jerk=s.timingInputs.filter(x=>x.kind==='jerk_limits');
    if(jerk.some(x=>x.input.value.trim()))out.jerk_limits={};
    for(const {channel,kind,input,factor} of s.timingInputs){
        if(kind==='jerk_limits'&&!out.jerk_limits)continue;
        const v=read(input,factor);
        if(channel.key)(out[kind][channel.id]??={})[channel.key]=v;
        else out[kind][channel.id]=v;
    }
    out.max_dt_s=read($('seq_max_dt'),1);
    out.clearance_refine_mm=read($('seq_refine'),lengthScale(),false);
    out.blend_fraction=read($('seq_blend'),.01,false);if(out.blend_fraction>.25)throw Error('Corner trim must be 0–25%');
    return out;
}
function sequenceDelay(previous,next,timed){return timed?Math.max(0,(next.time-previous.time)*1000):80}

function sequenceDerivatives(s,frame){
    return s.channels.map(ch=>{
        const f=s.parts.find(p=>p.id===ch.id),factor=ch.linear?lengthScale():1,unit=ch.linear?lengthUnit():'deg';
        const v=ch.key?frame.velocity[ch.id][ch.key]:frame.velocity[ch.id],a=ch.key?frame.acceleration[ch.id][ch.key]:frame.acceleration[ch.id];
        return (f.name||f.id)+(ch.key?(ch.linear?' translation':' rotation'):'')+': '+Number((v/factor).toPrecision(4))+' '+unit+'/s, '+Number((a/factor).toPrecision(4))+' '+unit+'/s²'+(frame.jerk?', '+Number(((ch.key?frame.jerk[ch.id][ch.key]:frame.jerk[ch.id])/factor).toPrecision(4))+' '+unit+'/s³':'')
    }).join(' · ');
}
function installSequenceTiming(s){
    const host=$('seq_timing_controls'),saved=s.base.motion_program?.timing;
    s.timingUnsupported=!!s.base.loop_closure||s.base.features.some(f=>!f.suppressed&&f.joint?.coupling);
    const heading=document.createElement('h3');heading.textContent='Motion timing';host.append(heading);
    const label=document.createElement('label'),toggle=document.createElement('input');toggle.type='checkbox';toggle.id='seq_timed';toggle.checked=!!saved;label.append(toggle,document.createTextNode(' Use velocity and acceleration limits'));host.append(label);
    const fields=document.createElement('div');fields.id='seq_timing_fields';host.append(fields);s.timingInputs=[];
    function input(id,labelText,value){
        const label=document.createElement('label');label.textContent=labelText;const el=document.createElement('input');if(id)el.id=id;el.type='number';el.step='any';el.value=value==null?'':String(value);el.setAttribute('aria-label',labelText);label.append(el);fields.append(label);el.oninput=()=>sequenceInvalidate(s);return el
    }
    for(const ch of s.channels){
        const f=s.parts.find(p=>p.id===ch.id),factor=ch.linear?lengthScale():1,unit=ch.linear?lengthUnit():'deg',name=(f.name||f.id)+(ch.key?(ch.linear?' translation':' rotation'):'');
        for(const [kind,labelText,defaultValue] of [['velocity_limits','Maximum velocity ('+unit+'/s)',null],['acceleration_limits','Maximum acceleration ('+unit+'/s²)',null],['jerk_limits','Maximum jerk ('+unit+'/s³), optional',null],['resolution','Maximum sample step ('+unit+')',ch.linear?1:5]]){
            const raw=ch.key?saved?.[kind]?.[ch.id]?.[ch.key]:saved?.[kind]?.[ch.id],value=raw??defaultValue;
            s.timingInputs.push({channel:ch,kind,input:input(null,name+' '+labelText,value==null?null:value/factor),factor});
        }
    }
    input('seq_max_dt','Maximum sample interval (s)',saved?.max_dt_s??.1);
    input('seq_refine','Extra clearance refinement band ('+lengthUnit()+')',(saved?.clearance_refine_mm??0)/lengthScale());
    input('seq_blend','Corner trim (%)',100*(saved?.blend_fraction??0));
    const hint=document.createElement('p');hint.textContent='Enter actual per-coordinate limits. The solver ignores entered keyframe times and calculates synchronized durations from the displayed first pose. Optional jerk limits must cover every coordinate. Corner trim 0% stops at waypoints; up to 25% permits rounded corners, subject to fresh sampled clearance checks. Preview does not change the saved assembly. No hardware commands are sent.';fields.append(hint);
    if(s.timingUnsupported){const p=document.createElement('p');p.textContent='Timing requires independent open-chain joints.';host.append(p)}
    toggle.onchange=()=>{fields.hidden=!toggle.checked;sequenceInvalidate(s)};
    fields.hidden=!toggle.checked;
}
async function playSequence(s){
    if(s.play){s.play=false;s.playToken=(s.playToken||0)+1;sequenceButtons(s);return}
    if(!s.report||s.busy)return;
    const token=s.playToken=(s.playToken||0)+1,report=s.report,timed=!!report.profile?.startsWith('quintic_');
    s.play=true;sequenceButtons(s);
    const active=()=>sequenceActive(s)&&s.play&&s.playToken===token&&s.report===report;
    let shownAt=0;
    for(let i=0;i<report.frames.length&&active();i++){
        if(i){const deadline=shownAt+sequenceDelay(report.frames[i-1],report.frames[i],timed);while(active()&&performance.now()<deadline)await new Promise(r=>setTimeout(r,Math.min(50,Math.max(1,deadline-performance.now()))))}
        if(!active()||!await sequenceFrame(s,i))break;
        shownAt=performance.now();
    }
    if(sequenceActive(s)&&s.playToken===token){s.play=false;sequenceButtons(s)}
}

// Direct occurrence translation in the ordinary assembly workspace. Reuse
// the existing depth-aware hit test and camera basis; no new navigation mode.
(()=>{
'use strict';
let gesture=null;
function normalWorkspace(){
    return model.document_kind==='assembly'&&mode==='model'&&!draft&&!keyMode&&!drag
        &&!window.EZWorkspace?.active&&!motionSession&&!assemblyMateSession
        &&!mateViewportSession?.active?.()&&!constrainedDragSession?.active?.()
        &&!!($('edit')||$('start'))&&$('status').textContent!=='Regenerating geometry…';
}
function freeReason(f){
    if(f.pattern_owner)return 'Edit the component pattern or move its seed.';
    if(f.grounded)return 'Component is grounded. Right-click it in the model browser to release Grounded.';
    if(f.parent||(f.joint?.kind||'fixed')!=='fixed'||model.features.some(x=>!x.suppressed&&x.parent===f.id))
        return 'Use the joint or constraint motion tools for this component.';
    const rel=model.mechanical_relationships;
    if(model.closed_loop||model.loop_closure||model.assembly_mates?.length||model.hardware_mates?.length
       ||rel?.simultaneous||rel?.placements?.length||rel?.axes?.length||rel?.dimensions?.length)
        return 'Use assembly constraint motion tools when relationships are active.';
    if(Object.values(model.parameters||{}).some(p=>p.feature===f.id&&['tx','ty','tz'].includes(p.field)))
        return 'Edit the named placement parameters before dragging this component.';
    return null;
}
function stable(g){
    return model===g.base&&mesh===g.original&&!draft&&mode==='model'
        &&view.zoom===g.zoom&&view.yaw===g.yaw&&view.pitch===g.pitch
        &&view.px===g.px&&view.py===g.py
        &&JSON.stringify(view.center)===g.center;
}
function offset(g,p){
    const dx=(p[0]-g.start[0])/g.zoom,dy=-(p[1]-g.start[1])/g.zoom;
    return g.right.map((v,i)=>v*dx+g.up[i]*dy);
}
function temporaryMesh(g){
    const vertices=[],triangles=[],colors=[];
    for(const part of g.original.occurrence_meshes){
        const start=vertices.length,moving=part.component===g.component;
        for(const v of part.vertices)vertices.push(moving?v.map((n,i)=>n+g.delta[i]):v);
        for(const t of part.triangles){triangles.push(t.map(i=>i+start));colors.push(moving?[139,208,148]:[154,179,188]);}
    }
    return {...g.original,vertices,triangles,face_colors:colors,edges:[],edge_refs:[],face_meshes:[]};
}
function finish(g){
    if(gesture!==g)return;
    gesture=null;
    if(c.hasPointerCapture(g.pointer))c.releasePointerCapture(g.pointer);
    c.style.cursor=g.cursor;
}
function cancelGesture(){
    const g=gesture;if(!g)return;
    finish(g);draw();
}
const normalDraw=draw;
draw=function(){
    const g=gesture;
    if(!g?.moved||!stable(g)){normalDraw();return}
    // The transient tessellation never enters model/history or the exact
    // measurement receipts. Restore the committed mesh even on render errors.
    const original=mesh;mesh=temporaryMesh(g);
    try{normalDraw()}finally{mesh=original}
};
c.addEventListener('pointerdown',e=>{
    if(e.button!==0||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey||!normalWorkspace()||gesture)return;
    const parts=mesh.occurrence_meshes;if(!parts?.length)return;
    const hit=frontFace(...loc(e),{face_meshes:parts}).hit;
    const f=model.features.find(x=>x.id===hit?.component&&!x.suppressed);if(!f)return;
    e.preventDefault();e.stopImmediatePropagation();c.focus();
    selected=f.id;renderTree();renderForm();draw();
    const reason=freeReason(f);
    if(reason){status(reason);return}
    const b=basis(),p=loc(e);
    gesture={base:model,original:mesh,component:f.id,pointer:e.pointerId,start:p,
        right:b[0].slice(),up:b[1].slice(),zoom:view.zoom,yaw:view.yaw,pitch:view.pitch,
        px:view.px,py:view.py,center:JSON.stringify(view.center),delta:[0,0,0],
        moved:false,cursor:c.style.cursor};
    c.style.cursor='grabbing';c.setPointerCapture(e.pointerId);
},true);
c.addEventListener('pointermove',e=>{
    const g=gesture;if(!g||g.pointer!==e.pointerId)return;
    e.preventDefault();e.stopImmediatePropagation();
    if(!stable(g)){cancelGesture();return}
    const p=loc(e);
    if(!g.moved&&Math.hypot(p[0]-g.start[0],p[1]-g.start[1])<3)return;
    g.moved=true;g.delta=offset(g,p);draw();
},true);
c.addEventListener('pointerup',async e=>{
    const g=gesture;if(!g||g.pointer!==e.pointerId)return;
    e.preventDefault();e.stopImmediatePropagation();
    const p=loc(e),valid=stable(g),delta=offset(g,p);
    finish(g);draw();
    if(!valid||Math.hypot(p[0]-g.start[0],p[1]-g.start[1])<3)return;
    const f=model.features.find(x=>x.id===g.component);
    if(!f||freeReason(f))return;
    const next=copy(model),moving=next.features.find(x=>x.id===g.component);
    for(const [i,k] of ['tx','ty','tz'].entries())moving[k]=Number(moving[k]||0)+delta[i];
    await commit(next,g.component);
},true);
c.addEventListener('pointercancel',cancelGesture,true);
c.addEventListener('lostpointercapture',e=>{if(gesture?.pointer===e.pointerId)cancelGesture()});
c.addEventListener('wheel',cancelGesture,{capture:true,passive:true});
window.addEventListener('blur',cancelGesture);
window.addEventListener('keydown',e=>{
    if(!gesture)return;
    if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelGesture();status('Component drag cancelled')}
    else if(['F2','F3','F4'].includes(e.key))cancelGesture();
},true);
})();
