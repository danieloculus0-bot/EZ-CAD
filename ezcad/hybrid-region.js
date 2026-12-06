/* Body-local region picking. The backend validates every edit transaction. */
(function () {
    'use strict';
    function frontTriangle(vertices, triangles, x, y) {
        let best = null, depth = -Infinity;
        for (let i = 0; i < triangles.length; i++) {
            const [a,b,c] = triangles[i].map(j => vertices[j]);
            const den = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
            if (Math.abs(den) < 1e-10) continue;
            const u = ((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/den;
            const v = ((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/den;
            const w = 1-u-v;
            if (Math.min(u,v,w) < -1e-8) continue;
            const z = u*a[2]+v*b[2]+w*c[2];
            if (z > depth) { depth=z; best=i; }
        }
        return best;
    }
    function pick(vertices, triangles, record, kind, x, y) {
        if (!record.editable) return null;
        const i = frontTriangle(vertices, triangles, x, y);
        if (i === null || i < record.face_start || i >= record.face_start+record.face_count) return null;
        if (kind === 'face') return i-record.face_start;
        const ids = triangles[i];
        if (ids.some(j => j < record.vertex_start || j >= record.vertex_start+record.vertex_count)) return null;
        const dist = j => Math.hypot(vertices[j][0]-x,vertices[j][1]-y);
        if (kind === 'vertex') {
            const j = ids.reduce((a,b)=>dist(a)<=dist(b)?a:b);
            return dist(j)<=14 ? j-record.vertex_start : null;
        }
        if (kind !== 'edge') return null;
        function segment(a,b) {
            const p=vertices[a],q=vertices[b],dx=q[0]-p[0],dy=q[1]-p[1];
            const t=Math.max(0,Math.min(1,((x-p[0])*dx+(y-p[1])*dy)/(dx*dx+dy*dy||1)));
            return Math.hypot(x-p[0]-t*dx,y-p[1]-t*dy);
        }
        const pairs=[[ids[0],ids[1]],[ids[1],ids[2]],[ids[2],ids[0]]];
        const edge=pairs.reduce((a,b)=>segment(...a)<=segment(...b)?a:b);
        return segment(...edge)<=14?edge.map(j=>j-record.vertex_start).sort((a,b)=>a-b):null;
    }
    // Native face/edge selection must also respect visible mesh occluders.
    function meshOcclusion(vertices, triangles, bodies, x, y, initial) {
        let depth=initial;
        for (const body of bodies) {
            const end=body.face_start+body.face_count;
            for(let i=body.face_start;i<end;i++){
                const [a,b,c]=triangles[i].map(j=>vertices[j]);
                const den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
                if(Math.abs(den)<1e-10)continue;
                const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/den;
                const v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/den;
                const w=1-u-v;
                if(Math.min(u,v,w)>=-1e-8)depth=Math.max(depth,u*a[2]+v*b[2]+w*c[2]);
            }
        }
        return depth;
    }
    if (typeof module !== 'undefined' && module.exports) {
        module.exports={frontTriangle,pick,meshOcclusion};
        return;
    }

    let session=null;
    const originalRender=renderForm, originalDraw=draw;
    const nativeFrontFace=frontFace;
    frontFace=function(x,y,data){
        // Callers with their own pick geometry (assembly mates) must keep it;
        // dropping it hit-tested the plain viewport mesh, which has no
        // component identities, so mate face picking always failed.
        if(data!==undefined)return nativeFrontFace(x,y,data);
        const hit=nativeFrontFace(x,y);
        if(!mesh.hybrid?.bodies?.length || (mesh.hybrid.combined && !mesh.hybrid.targeted))return hit;
        const b=basis(),depth=meshOcclusion(mesh.vertices.map(v=>project(v,b)),
            mesh.triangles,mesh.hybrid.bodies,x,y,hit.z);
        return depth>hit.z+1e-6?{z:depth,hit:null}:hit;
    };
    const active=()=>session && session.model===model && session.mesh===mesh &&
        !draft && mode==='model' && selected===session.record.id && $('region_apply');
    renderForm=function(){
        session=null;
        originalRender();
        const body=model.features.find(f=>f.id===selected && f.type==='mesh_body' && !f.suppressed);
        if (draft || mode!=='model') return;
        const converted=model.features.find(f=>f.id===selected && f.type==='faceted_brep');
        if(converted){
            const p=document.createElement('p');
            p.textContent=converted.conversion_mode==='cylinder'?'Analytic cylinder fit; original mesh retained.':converted.conversion_mode==='planar'?'Planar B-rep: coplanar triangles consolidated into native planar faces. Original mesh retained.':'Faceted B-rep: planar triangle faces, not fitted analytic surfaces. Original mesh retained.';
            p.textContent='EXPERIMENTAL · '+p.textContent;
            $('form').append(p);
            const receipt=mesh.conversions?.find(x=>x.id===converted.id);
            if(receipt){const q=document.createElement('p');q.textContent='Native faces: '+receipt.native_faces+' / '+receipt.original_faces+'; maximum bounds deviation: '+receipt.max_bounds_deviation_mm.toExponential(3)+' mm';$('form').append(q);}
            return;
        }
        if (!body) return;
        const note=document.createElement('p');
        note.textContent='EXPERIMENTAL · Mesh editing and conversion. Native CAD modeling remains the primary beta workflow.';
        $('form').append(note);
        const record=mesh.hybrid?.bodies?.find(x=>x.id===body.id);
        const button=document.createElement('button');
        button.textContent='Edit mesh region (Experimental)'; button.id='region_open';
        button.disabled=!record?.editable||!record.topology||(body.mesh_edits||[]).length>=64;
        if(button.disabled)button.title='Separate the body and ensure fewer than 64 existing mesh edits';
        button.onclick=()=>open(body.id);
        $('form').append(button);
        const tools=model.features.filter(f=>f.id!==body.id&&f.type==='mesh_body'&&f.format==='stl'&&!f.suppressed&&!(f.mesh_edits||[]).length&&(f.mesh_operation||'separate')==='separate'&&mesh.hybrid?.bodies?.some(r=>r.id===f.id&&r.editable&&r.face_count<=2000));
        if(body.format==='stl'&&record?.editable&&record.topology&&record.face_count<=2000&&tools.length&&(body.mesh_edits||[]).length<64){
            const embossButton=document.createElement('button');
            embossButton.id='region_emboss';embossButton.textContent='Emboss (Experimental)';
            const base=model,snapshot=mesh;
            embossButton.onclick=()=>{
                if(model!==base||mesh!==snapshot||draft||selected!==body.id)return;
                $('form').innerHTML='<h3>Emboss · Experimental</h3><p>Position the separate STL tool so it overlaps the target before applying. Raised adds material; recessed subtracts it. Both source bodies are retained, and the tool position is captured in the feature.</p>'+
                    select('Mode','emboss_mode',[['raised','Raised'],['recessed','Recessed']],'recessed')+
                    '<div class="field"><label for="emboss_tool">Tool body</label><select id="emboss_tool"></select></div>'+
                    select('Tool after operation','emboss_keep',[['hide','Suppress tool'],['keep','Keep visible']],'hide')+
                    '<div class="actions"><button class="primary" id="emboss_apply">Apply</button><button id="emboss_cancel">Cancel</button></div>';
                for(const f of tools){const option=document.createElement('option');option.value=f.id;option.textContent=f.name||f.id;$('emboss_tool').append(option)}
                $('emboss_cancel').onclick=renderForm;
                const applyButton=$('emboss_apply');
                applyButton.onclick=async()=>{
                    if(model!==base||mesh!==snapshot||draft||selected!==body.id||$('emboss_apply')!==applyButton)return;
                    const tool=tools.find(f=>f.id===$('emboss_tool').value),kind=$('emboss_mode').value;
                    if(!tool||!['raised','recessed'].includes(kind)){status('Choose a valid Emboss tool and mode',true);return;}
                    const next=copy(model),f=next.features.find(x=>x.id===body.id);
                    (f.mesh_edits??=[]).push({type:'emboss',mode:kind,tool:copy(tool),topology:record.topology});
                    if($('emboss_keep').value==='hide')next.features.find(x=>x.id===tool.id).suppressed=true;
                    if(new Blob([JSON.stringify(next)]).size>12000000){status('Emboss exceeds document size budget; simplify the STL first',true);return;}
                    applyButton.disabled=true;
                    if(!await commit(next,f.id)&&model===base)applyButton.disabled=false;
                };
            };
            $('form').append(embossButton);
        }
        if(body.format==='stl'&&record?.editable&&record.topology&&record.face_count<=5000&&(body.mesh_edits||[]).length<64){
            const reduce=document.createElement('button');
            reduce.id='region_reduce';reduce.textContent='Reduce planar triangles (Experimental)';
            const base=model,snapshot=mesh;
            reduce.onclick=()=>{
                if(model!==base||mesh!==snapshot||draft||selected!==body.id)return;
                $('form').innerHTML='<h3>Reduce planar triangles · Experimental</h3><p>Remove redundant vertices only from planar interiors. Sharp edges and curved regions stay unchanged. Closed-volume, area and bounds checks reject unsafe changes. Original STL is retained.</p>'+
                    field('Maximum vertices to remove (1–32)','reduce_limit',32)+
                    '<div class="actions"><button class="primary" id="reduce_apply">Apply</button><button id="reduce_cancel">Cancel</button></div>';
                const applyButton=$('reduce_apply');
                $('reduce_cancel').onclick=renderForm;
                applyButton.onclick=async()=>{
                    if(model!==base||mesh!==snapshot||draft||selected!==body.id||$('reduce_apply')!==applyButton)return;
                    const count=Number($('reduce_limit').value);
                    if(!Number.isInteger(count)||count<1||count>32){status('Choose 1–32 vertex removals',true);return;}
                    const next=copy(model),f=next.features.find(x=>x.id===body.id);
                    (f.mesh_edits??=[]).push({type:'reduce_planar',max_removals:count,topology:record.topology});
                    applyButton.disabled=true;
                    if(!await commit(next,f.id)&&model===base)applyButton.disabled=false;
                };
            };
            $('form').append(reduce);
        }
        if(body.format==='stl'&&record?.editable&&record.topology&&record.face_count<=20000&&(body.mesh_edits||[]).length<64){
            const cut=document.createElement('button');
            cut.id='region_cut';cut.textContent='Plane cut / split (Experimental)';
            const base=model,snapshot=mesh;
            cut.onclick=()=>{
                if(model!==base||mesh!==snapshot||draft||selected!==body.id)return;
                const bounds=record.source_bounds||mesh.hybrid.mesh_bounds;
                const midpoint=axis=>String(displayLength((bounds[0][axis]+bounds[1][axis])/2));
                $('form').innerHTML='<h3>Plane cut / split · Experimental</h3><p>Cut a closed STL at a coordinate in the current CAD model. Keep one side or both independent solids. Both sides must validate before the document changes.</p>'+
                    select('Plane normal','cut_axis',[['0','X (YZ plane)'],['1','Y (XZ plane)'],['2','Z (XY plane)']],'2')+
                    field('Plane coordinate ('+lengthUnit()+')','cut_offset',midpoint(2),'text')+
                    select('Result','cut_keep',[['both','Keep both bodies'],['negative','Keep negative side'],['positive','Keep positive side']],'both')+
                    select('Connectors','cut_connector',[['none','None'],['plug','Integral plug + socket'],['dowel','Loose dowel + two sockets']],'none')+
                    '<div id="cut_plug" hidden><p>Enter up to eight coordinate pairs in the cut plane, separated by semicolons. Integral plugs extend from the negative side. Loose dowels have sockets on both sides, with the entered depth per side and a separate pin twice that length, placed alongside the model. Clearance is per side and at each socket bottom. Connector cuts currently require at most 2,000 triangles per cut half.</p>'+
                    field('Positions ('+lengthUnit()+')','cut_positions',midpoint(0)+','+midpoint(1),'text')+
                    select('Profile','cut_profile',[['round','Round (32 sides)'],['triangle','Triangle'],['square','Square'],['hexagon','Hexagon']],'round')+
                    field('Outside circumscribed diameter ('+lengthUnit()+')','cut_diameter',String(displayLength(4)),'text')+
                    field('Profile rotation (degrees)','cut_rotation',0)+
                    '<div id="cut_taper_field">'+field('Plug radial taper (degrees, 0–30)','cut_taper',0)+'</div>'+
                    '<p>Clearance is measured normal to profile edges in the cut plane. Rotation is around the cut-plane normal.</p>'+
                    field('Depth per mating side ('+lengthUnit()+')','cut_depth',String(displayLength(3)),'text')+
                    field('Clearance per side ('+lengthUnit()+')','cut_clearance',String(displayLength(.2)),'text')+'</div>'+
                    '<div class="actions"><button class="primary" id="cut_apply">Apply</button><button id="cut_cancel">Cancel</button></div>';
                $('cut_axis').onchange=()=>{const axis=Number($('cut_axis').value);$('cut_offset').value=midpoint(axis);$('cut_positions').value=[0,1,2].filter(i=>i!==axis).map(midpoint).join(',')};
                $('cut_connector').onchange=()=>{const connected=$('cut_connector').value!=='none';$('cut_plug').hidden=!connected;if(connected)$('cut_keep').value='both';$('cut_keep').disabled=connected;$('cut_taper_field').hidden=$('cut_connector').value!=='plug';if($('cut_connector').value!=='plug')$('cut_taper').value=0};
                $('cut_cancel').onclick=renderForm;
                const applyButton=$('cut_apply');
                applyButton.onclick=async()=>{
                    if(model!==base||mesh!==snapshot||draft||selected!==body.id||$('cut_apply')!==applyButton)return;
                    const axis=Number($('cut_axis').value),offset=parseLength($('cut_offset').value),keep=$('cut_keep').value;
                    if(![0,1,2].includes(axis)||!Number.isFinite(offset)||!['both','negative','positive'].includes(keep)){status('Choose a valid cut plane and result',true);return;}
                    const connectorType=$('cut_connector').value;
                    let connectors;
                    if(connectorType!=='none'){
                        const diameter=parseLength($('cut_diameter').value),depth=parseLength($('cut_depth').value),clearance=parseLength($('cut_clearance').value);
                        const positions=$('cut_positions').value.split(';').map(p=>p.split(',').map(s=>s.trim()?parseLength(s):NaN));
                        if(keep!=='both'||positions.length>8||positions.some(p=>p.length!==2||!p.every(Number.isFinite))||![diameter,depth,clearance].every(Number.isFinite)||diameter<=0||depth<=0||clearance<0||clearance>diameter/2){status('Enter valid connector positions, diameter, depth and clearance',true);return;}
                        const profile=$('cut_profile').value,rotation=Number($('cut_rotation').value),taper=connectorType==='plug'?Number($('cut_taper').value):0;
                        if(!['round','triangle','square','hexagon'].includes(profile)||!Number.isFinite(rotation)||Math.abs(rotation)>360||!Number.isFinite(taper)||taper<0||taper>30){status('Choose a valid connector profile, rotation and taper',true);return;}
                        connectors=positions.map(center=>({center_mm:center,diameter_mm:diameter,depth_mm:depth,clearance_mm:clearance,profile,rotation_deg:rotation,taper_deg:taper}));
                    }
                    const next=copy(model),i=next.features.findIndex(f=>f.id===body.id);
                    const sides=(keep==='both'?['negative','positive']:[keep]).map(side=>({side}));
                    if(connectorType==='dowel')connectors.forEach((_,pin_index)=>sides.push({side:'dowel',pin_index}));
                    const children=sides.map(({side,pin_index},j)=>{
                        const f=copy(body);
                        f.id=j===0?body.id:uid();
                        f.name=(body.name||'Mesh')+' · '+(side==='dowel'?'Dowel '+(pin_index+1):side+' cut');
                        (f.mesh_edits??=[]).push({type:'plane_cut',axis,offset_mm:offset,side,topology:record.topology,...(connectors?{connectors,connector_type:connectorType}: {}),...(side==='dowel'?{pin_index}:{})});
                        return f;
                    });
                    next.features.splice(i,1,...children);
                    if(new Blob([JSON.stringify(next)]).size>12000000){status('Cut exceeds the document size budget; simplify the STL first',true);return;}
                    applyButton.disabled=true;
                    if(!await commit(next,children[0].id)&&model===base)applyButton.disabled=false;
                };
            };
            $('form').append(cut);
        }
        const parts=record?.split_components||[];
        if(parts.length>1){
            const split=document.createElement('button');
            split.id='region_split';split.textContent='Separate '+parts.length+' disconnected STL shells (Experimental)';
            const base=model, snapshot=mesh;
            split.onclick=async()=>{
                if(model!==base||mesh!==snapshot||draft||selected!==body.id)return;
                const next=copy(model),i=next.features.findIndex(f=>f.id===body.id);
                const children=parts.map((part,j)=>{
                    const f=copy(body);
                    f.id=j===0?body.id:uid();
                    f.name=(body.name||'Mesh')+' · Shell '+(j+1);
                    (f.mesh_edits??=[]).push({type:'extract_component',seed:part.seed,topology:record.topology});
                    return f;
                });
                next.features.splice(i,1,...children);
                // Retained source bytes are duplicated per child. Bound the
                // request below the native rebuild/export transport limit.
                if(new Blob([JSON.stringify(next)]).size>12000000){
                    status('Separation exceeds the document size budget; simplify the original STL first',true);return;
                }
                split.disabled=true;
                if(!await commit(next,children[0].id)&&model===base)split.disabled=false;
            };
            $('form').append(split);
        }
        const conversionBase=model, conversionMesh=mesh, conversionButtons=[];
        const convertBody=async(mode,button)=>{
            if(model!==conversionBase||mesh!==conversionMesh||draft||selected!==body.id||$(button.id)!==button)return;
            if(!record?.conversion_available||!record.topology)return;
            const next=copy(model),i=next.features.findIndex(f=>f.id===body.id);
            if(i<0)return;
            next.features[i]={id:body.id,type:'faceted_brep',name:(body.name||'Mesh')+(mode==='cylinder'?' · Analytic cylinder':mode==='planar'?' · Planar solid':' · Faceted solid'),conversion_mode:mode,
                mesh_source:copy(body),source_topology:record.topology};
            conversionButtons.forEach(b=>b.disabled=true);
            if(!await commit(next,body.id)&&model===conversionBase&&mesh===conversionMesh)
                conversionButtons.forEach(b=>b.disabled=!record.conversion_available);
        };
        for(const [mode,label] of [['faceted','Convert to faceted solid'],['planar','Convert and consolidate planar faces'],['cylinder','Fit cylinder (0.1 mm tolerance)']]){
            const b=document.createElement('button');
            b.id='region_convert_'+mode;
            b.textContent=label+' (Experimental)';
            b.disabled=!record?.conversion_available;
            b.onclick=()=>convertBody(mode,b);
            conversionButtons.push(b);
            $('form').append(b);
        }
        const explanation=document.createElement('p');
        explanation.textContent=record?.conversion_available?'Conversion validates the resulting solid before replacing the mesh feature. Original source is retained; surface fitting can still fail.':(record?.conversion_error||'Conversion requires a validated separate mesh.');
        $('form').append(explanation);
    };
    function open(id){
        const record=mesh.hybrid?.bodies?.find(b=>b.id===id);
        if (!record?.editable || !record.topology) {
            status('Set this mesh to Separate and regenerate before editing its source region',true);
            return;
        }
        const body=model.features.find(f=>f.id===id);
        if(!body||(body.mesh_edits||[]).length>=64){status('Mesh edit limit reached',true);return;}
        const canExtrude=body?.format==='stl';
        session={model,mesh,record,kind:'face',ids:[],busy:false};
        $('form').innerHTML='<h3>Edit mesh region · Experimental</h3><p>Click visible triangles, vertices or edges to toggle selection. Other bodies occlude picks. Apply validates the edit; Save remains explicit.</p>'+
            select('Operation','region_op',[['translate','Translate'],['smooth','Protected smoothing'],...(canExtrude?[['extrude','Extrude planar region (STL)'],['repair','Fill planar hole (STL)'],['refine','Subdivide selected triangles (STL)']]:[])],'translate')+
            select('Selection','region_kind',[['face','Faces'],['vertex','Vertices'],['edge','Edges']],'face')+
            ['X','Y','Z'].map(axis=>field('Delta '+axis+' ('+lengthUnit()+')','region_'+axis,'0','text')).join('')+
            '<div id="region_extrude" hidden>'+field('Outward distance ('+lengthUnit()+')','region_depth',String(displayLength(1)),'text')+'<p>Select a connected, planar, outward-facing region on a closed mesh. Original STL remains unchanged.</p></div>'+
            '<div id="region_smooth" hidden>'+field('Strength (0–0.5)','region_strength',0.25)+field('Iterations (1–20)','region_iterations',3)+field('Protect crease angle (°)','region_angle',35)+field('Maximum displacement ('+lengthUnit()+')','region_max',String(displayLength(1)),'text')+'<p>Selection boundary, open edges and sharp creases stay fixed.</p></div>'+
            '<p id="region_refine" hidden>Subdivide selected faces and split neighboring edges as necessary. Existing shape stays unchanged. Apply again to refine further.</p>'+
            '<p id="region_repair" hidden>Select all 3–128 vertices of one planar boundary opening. Repair must produce a closed positive-volume STL body.</p>'+
            '<p id="region_count">0 selected</p><div class="actions"><button class="primary" id="region_apply" disabled>Apply</button><button id="region_clear">Clear</button><button id="region_cancel">Cancel</button></div>';
        $('region_op').onchange=()=>{const op=$('region_op').value,smooth=op==='smooth',extrude=op==='extrude',repair=op==='repair',refine=op==='refine';$('region_smooth').hidden=!smooth;$('region_extrude').hidden=!extrude;$('region_repair').hidden=!repair;$('region_refine').hidden=!refine;for(const axis of ['X','Y','Z'])$('region_'+axis).closest('.field').hidden=smooth||extrude||repair||refine;if(repair&&session.kind!=='vertex'){session.kind='vertex';session.ids=[];$('region_kind').value='vertex'}if((extrude||refine)&&session.kind!=='face'){session.kind='face';session.ids=[];$('region_kind').value='face'}refresh()};
        $('region_kind').onchange=()=>{session.kind=$('region_kind').value;session.ids=[];refresh()};
        $('region_clear').onclick=()=>{session.ids=[];refresh()};
        $('region_cancel').onclick=()=>{renderForm();draw()};
        $('region_apply').onclick=async()=>{
            if (!active() || session.busy || !session.ids.length) return;
            const s=session, candidate=copy(model),f=candidate.features.find(x=>x.id===s.record.id);
            const edit={selection:s.kind,indices:copy(s.ids),topology:s.record.topology};
            if ($('region_op').value==='refine') {
                if(s.kind!=='face'){status('Select faces to refine',true);return;}
                Object.assign(edit,{type:'refine_region'});
            } else if ($('region_op').value==='repair') {
                if(s.kind!=='vertex'||s.ids.length<3||s.ids.length>128){status('Select all 3–128 vertices around the planar hole',true);return;}
                Object.assign(edit,{type:'fill_planar_loop'});
            } else if ($('region_op').value==='extrude') {
                const distance=parseLength($('region_depth').value);
                if(s.kind!=='face'||!Number.isFinite(distance)||distance<=0){status('Select faces and enter a positive extrusion distance',true);return;}
                Object.assign(edit,{type:'extrude_region',distance_mm:distance});
            } else if ($('region_op').value==='smooth') {
                Object.assign(edit,{type:'smooth_region',strength:Number($('region_strength').value),iterations:Number($('region_iterations').value),angle_deg:Number($('region_angle').value),max_mm:parseLength($('region_max').value)});
                if (![edit.strength,edit.iterations,edit.angle_deg,edit.max_mm].every(Number.isFinite)) {status('Invalid smoothing parameters',true);return;}
            } else {
                const delta=['X','Y','Z'].map(axis=>parseLength($('region_'+axis).value));
                if (!delta.every(Number.isFinite) || !delta.some(x=>x!==0)) {status('Enter a valid nonzero translation',true);return;}
                Object.assign(edit,{type:'translate_region',delta_mm:delta});
            }
            (f.mesh_edits??=[]).push(edit);
            s.busy=true;refresh();
            const ok=await commit(candidate,f.id);
            if (!ok && session===s) {s.busy=false;refresh();}
        };
        refresh();
    }
    function refresh(){
        if (!active()) return;
        $('region_count').textContent=session.ids.length+' selected';
        $('region_apply').disabled=session.busy||!session.ids.length||($('region_op').value==='repair'&&(session.ids.length<3||session.ids.length>128));
        for (const id of ['region_op','region_kind','region_clear','region_cancel','region_X','region_Y','region_Z','region_strength','region_iterations','region_angle','region_max','region_depth']) $(id).disabled=session.busy;
        $('region_kind').disabled=session.busy||['extrude','repair','refine'].includes($('region_op').value);
        draw();
    }
    c.addEventListener('click',e=>{
        if (!active() || session.busy || e.button!==0 || keyMode || drag) return;
        const [x,y]=loc(e),b=basis();
        const id=pick(mesh.vertices.map(v=>project(v,b)),mesh.triangles,session.record,session.kind,x,y);
        if (id===null) return;
        const index=session.ids.findIndex(v=>JSON.stringify(v)===JSON.stringify(id));
        if(index<0) session.ids.push(id);else session.ids.splice(index,1);
        refresh();
    });
    draw=function(){
        originalDraw();
        if(!active()) return;
        const r=session.record, v=j=>project(mesh.vertices[j+r.vertex_start]);
        ctx.save();
        for(const id of session.ids){
            if(session.kind==='vertex'){
                const p=v(id);ctx.fillStyle='#bcf36b';ctx.beginPath();ctx.arc(p[0],p[1],5,0,Math.PI*2);ctx.fill();
            }else if(session.kind==='edge') line(v(id[0]),v(id[1]),'#bcf36b',3);
            else{
                const t=mesh.triangles[r.face_start+id];ctx.beginPath();
                t.forEach((j,i)=>{const p=project(mesh.vertices[j]);i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1])});
                ctx.closePath();ctx.fillStyle='#bcf36b77';ctx.fill();ctx.strokeStyle='#bcf36b';ctx.stroke();
            }
        }
        ctx.restore();
    };
    renderForm();draw();
})();
