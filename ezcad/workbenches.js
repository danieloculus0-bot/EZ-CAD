/* Local integrated workbenches, using the CAD theme. */
(()=>{
const el=(tag,txt,attrs={})=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);return n};
const add=(p,...c)=>{p.append(...c);return p};
const button=(label,fn)=>{const b=el('button',label,{type:'button'});b.onclick=fn;return b};
const input=(value,type='text')=>{const n=el('input',undefined,{type});n.value=value??'';return n};
const parameterDialog=el('dialog',undefined,{id:'ez_workbench_dialog',class:'wb-content'});let dialog=parameterDialog,workspace=null;
document.head.append(el('style','#ez_workbench_dialog{color:var(--text);background:var(--panel);border:1px solid var(--border);border-radius:8px;width:min(1120px,94vw);max-height:88vh;overflow:auto;padding:22px}#ez_workbench_dialog::backdrop{background:#000a}.wb-content h2{color:var(--accent);margin:0}.wb-content table{width:100%;border-collapse:collapse}.wb-content td,.wb-content th{padding:6px;border-bottom:1px solid var(--border);text-align:left}.wb-content td input:not([type=checkbox]){width:100%;min-width:65px}.wb-content .wb-row{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin:12px 0}.wb-content .wb-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}.wb-content label{display:grid;gap:5px}.wb-content canvas{width:100%;max-height:380px;background:var(--bg);border:1px solid var(--border)}.wb-content .wb-status{color:var(--accent);white-space:pre-wrap}'));
document.body.append(parameterDialog);
function panel(title,desc){
    if(window.EZWorkspace.active){status('Close the active workbench first',true);return null}
    if(draft){status('Finish or cancel the active CAD command first',true);return null}
    if(parameterDialog.open)parameterDialog.close();
    workspace=null;
    if(title==='Parameters'){
        dialog=parameterDialog;dialog.replaceChildren();
        const head=el('div',undefined,{class:'wb-row'}),close=button('Close',()=>parameterDialog.close());
        close.style.marginLeft='auto';add(head,el('h2',title),close);
        const message=el('p','',{class:'wb-status'});
        add(dialog,head,el('p',desc),message);dialog.showModal();return message;
    }
    const w=window.EZWorkspace.create('ez-integrated-workbench',title,'Workflow browser');
    workspace=w;
    dialog=el('div',undefined,{class:'workspace-result wb-content'});w.center.append(dialog);
    w.properties.classList.add('wb-content');w.properties.style.cssText='overflow:auto;flex:1;min-height:0';
    const message=el('p','',{class:'wb-status'});
    const close=button('Close workspace',()=>{w.unmount();if(workspace===w)workspace=null});
    w.close=()=>close.click();w.closeButton=close;w.shortcuts={w:close};
    const root=el('div',title,{class:'root'});w.browser.append(root,el('div',documentName,{class:'origin'}));
    add(dialog,el('h2',title),el('p',desc));
    w.properties.append(message);
    w.note.textContent='Ready · Local workspace';
    const obs=new MutationObserver(()=>{w.note.textContent=message.textContent||'Ready · Local workspace'});
    obs.observe(message,{childList:true,characterData:true,subtree:true});
    const originalClose=w.close;w.close=()=>{obs.disconnect();originalClose()};
    close.onclick=()=>{obs.disconnect();w.unmount();if(workspace===w)workspace=null};
    w.menus={File:()=>[['Close workspace','Ctrl+W',w.close]],Help:()=>[[title,'',()=>alert(desc)]]};
    if(!w.mount()){obs.disconnect();workspace=null;return null}
    return message;
}
function arrange(steps,groups,exportButtons=[]){
    const w=workspace;if(!w)return;
    for(const step of steps)w.browser.append(el('div','◇  '+step,{class:'node'}));
    for(const [name,commands,glyphs] of groups)w.group(name,commands,glyphs);
    w.group('Workspace',[w.closeButton],['×']);
    const item=b=>[b.textContent,'',()=>b.click(),b.disabled];
    w.menus.File=()=>[...exportButtons.map(item),null,item(w.closeButton)];
    w.menus.Tools=()=>groups.flatMap(g=>g[1].map(item));
}
async function request(path,data){
    const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    if(!response.ok){let message='Local workbench unavailable';try{message=(await response.json()).error||message}catch{}throw Error(message)}
    return response;
}
async function requireModule(key){const r=await fetch('/api/workbenches');if(!r.ok)throw Error('Use the installed desktop build for this workbench.');const d=await r.json();if(!d[key]?.available)throw Error(d[key]?.reason||'Module not installed')}
async function encode(file){if(!file||file.size>12000000)throw Error('Select a local file of at most 12 MB');const a=new Uint8Array(await file.arrayBuffer());let s='';for(let i=0;i<a.length;i+=16384)s+=String.fromCharCode(...a.subarray(i,i+16384));return btoa(s)}
function download(blob,name){const url=URL.createObjectURL(blob),a=el('a',undefined,{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),3000)}
function fair(){
    const message=panel('EZ FAIR','Extract and review drawing characteristics, then export a ballooned PDF and FAI Excel workbook.');
    if(!message)return;
    const pdf=el('input',undefined,{type:'file',accept:'.pdf'}),template=el('input',undefined,{type:'file',accept:'.xlsx'}),ocr=input('','checkbox');
    ocr.checked=true;
    const area=el('div'),row=el('div',undefined,{class:'wb-row'});let session=null;
    const inspect=button('Extract characteristics',async()=>{
        inspect.disabled=true;exportButton.disabled=true;session=null;area.replaceChildren();
        try{
            await requireModule('fair');message.textContent='Extracting local drawing…';
            const r=await request('/api/fair',{operation:'inspect',pdf:await encode(pdf.files[0]),ocr:ocr.checked});
            const d=await r.json();session=d.session;
            const table=el('table'),head=el('tr');for(const h of ['Include','Source','Nominal','LSL','USL','Tooling','Operator comment (optional)'])head.append(el('th',h));table.append(head);
            const fields=[];
            for(const c of d.rows){
                const tr=el('tr'),include=input('','checkbox');include.checked=true;
                tr.append(add(el('td'),include),el('td',c.raw_text+' · '+c.reference_location));
                const edits={};for(const key of ['nominal','lsl','usl','tooling','operator_comment']){const i=input(key==='operator_comment'?'':c[key]);edits[key]=i;tr.append(add(el('td'),i))}
                fields.push({id:c.id,include,edits});table.append(tr)
            }
            area.append(table);area.fields=fields;
            message.textContent=d.rows.length+' candidate characteristics. Review values and include only those wanted.';
            exportButton.disabled=!d.rows.length;
        }catch(e){message.textContent=e.message}finally{inspect.disabled=false}
    });
    const exportButton=button('Export selected FAI package',async()=>{
        exportButton.disabled=true;
        try{
            const rows=area.fields.filter(c=>c.include.checked).map(c=>({id:c.id,...Object.fromEntries(Object.entries(c.edits).map(([k,v])=>[k,v.value]))}));
            if(!rows.length)throw Error('Select at least one characteristic.');
            const data={operation:'export',session,rows};if(template.files[0])data.template=await encode(template.files[0]);
            const r=await request('/api/fair',data);download(await r.blob(),'EZ-FAIR-report.zip');message.textContent='Ballooned drawing and FAI workbook exported.';
        }catch(e){message.textContent=e.message}finally{exportButton.disabled=false}
    });exportButton.disabled=true;
    pdf.onchange=()=>{session=null;exportButton.disabled=true;area.replaceChildren()};
    add(row,add(el('label','Drawing PDF'),pdf),add(el('label','Excel template (built-in by default)'),template),add(el('label','Parallel offline OCR (if installed)'),ocr));
    workspace.properties.prepend(row);dialog.append(area);
    arrange(['Source drawing','Characteristic review','FAI package'],[['Inspection',[inspect],['⌖']],['Output',[exportButton],['⇩']]],[exportButton]);
}
function cam(){
    const message=panel('EZ CAM (Experimental)','Generate a local facing preview from the active CAD solid. Values shown in inches; the engine uses millimetres internally.');
    if(!message)return;
    const bounds=mesh?.properties?.bounds||[0,0,0],grid=el('div',undefined,{class:'wb-grid'}),fields={};
    for(const [k,label,v] of [['w','Stock X (in)',(bounds[0]+6)/25.4],['h','Stock Y (in)',(bounds[1]+6)/25.4],['a','Facing allowance (in)',0.04],['d','Cutter diameter (in)',0.5],['s','Stepover (%)',60],['z','Stepdown (in)',0.02],['f','Feed (in/min)',18],['p','Plunge (in/min)',4],['c','Clearance (in)',0.2]]){
        const i=input(Number(v.toFixed(5)),'number');i.step='any';i.min='0';fields[k]=i;grid.append(add(el('label',label),i));
    }
    const origin=el('select');for(const v of ['front-left','center'])origin.append(el('option',v,{value:v}));grid.append(add(el('label','G54 XY origin'),origin));
    const canvas=el('canvas',undefined,{width:'1000',height:'380'}),slider=input('100','range');slider.min=0;slider.max=100;let result=null, revision=0, resultModel=null;
    const n=k=>{const v=Number(fields[k].value);if(!fields[k].value||!Number.isFinite(v)||v<=0)throw Error('Enter positive values for all fields');return v};
    function draw(){
        const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);if(!result)return;
        const moves=result.moves;if(!moves.length)return;const [sx,sy,sw,sh]=result.stock_xy_mm;let xmin=sx,ymin=sy,xmax=sx+sw,ymax=sy+sh;
        for(const m of moves){xmin=Math.min(xmin,m.x);xmax=Math.max(xmax,m.x);ymin=Math.min(ymin,m.y);ymax=Math.max(ymax,m.y)}
        const scale=Math.min(920/Math.max(1,xmax-xmin),300/Math.max(1,ymax-ymin)),px=x=>40+(x-xmin)*scale,py=y=>340-(y-ymin)*scale;
        ctx.strokeStyle='#657781';ctx.strokeRect(px(sx),py(sy+sh),sw*scale,sh*scale);
        for(let i=1;i<Math.ceil(moves.length*Number(slider.value)/100);i++){ctx.strokeStyle=moves[i].mode==='rapid'?'#71818b':'#bcf36b';ctx.beginPath();ctx.moveTo(px(moves[i-1].x),py(moves[i-1].y));ctx.lineTo(px(moves[i].x),py(moves[i].y));ctx.stroke()}
    }
    const invalidate=()=>{revision++;result=null;resultModel=null;json.disabled=txt.disabled=csv.disabled=true;draw()};slider.oninput=draw;
    const exportReview=(key,name,type)=>{if(!result||JSON.stringify(model)!==resultModel){invalidate();message.textContent='CAD model changed; rebuild preview.';return}download(new Blob([result[key]],{type}),name)};
    const json=button('Export review JSON',()=>exportReview('plan_json','EZ-CAM-review.json','application/json'));
    const txt=button('Export review TXT',()=>exportReview('review_text','EZ-CAM-review.txt','text/plain'));
    const csv=button('Export motion CSV',()=>exportReview('move_csv','EZ-CAM-moves.csv','text/csv'));json.disabled=txt.disabled=csv.disabled=true;
    for(const i of [...Object.values(fields),origin])i.oninput=invalidate;
    const build=button('Build facing preview',async()=>{
        invalidate();build.disabled=true;const token=revision;
        try{
            if(draft)throw Error('Finish or cancel the active CAD command.');
            await requireModule('cam');
            const requestBody={model:JSON.parse(JSON.stringify(model)),setup:{width_mm:n('w')*25.4,height_mm:n('h')*25.4,facing_allowance_mm:n('a')*25.4,origin:origin.value},tool:{diameter_mm:n('d')*25.4,stepover_ratio:n('s')/100,stepdown_mm:n('z')*25.4,feed_mm_min:n('f')*25.4,plunge_mm_min:n('p')*25.4,clearance_mm:n('c')*25.4}};
            const r=await request('/api/cam',requestBody);const candidate=await r.json();
            if(token!==revision||JSON.stringify(model)!==JSON.stringify(requestBody.model)){invalidate();throw Error('Setup or CAD model changed; rebuild preview')}
            result=candidate;resultModel=JSON.stringify(requestBody.model);
            message.textContent=result.moves.length+' moves, '+result.passes+' depth levels. Feed travel '+(result.feed_distance_mm/25.4).toFixed(2)+' in; rapid travel '+(result.rapid_distance_mm/25.4).toFixed(2)+' in; programmed feed time '+result.feed_minutes.toFixed(2)+' min. '+result.time_scope+' '+result.scope;
            json.disabled=txt.disabled=csv.disabled=false;draw();
        }catch(e){message.textContent=e.message}finally{build.disabled=false}
    });
    workspace.properties.prepend(grid);add(dialog,canvas,add(el('label','Toolpath playback'),slider));
    arrange(['Stock setup','Facing operation','Toolpath preview','Review exports'],[['Machining',[build],['▱']],['Output',[json,txt,csv],['⇩','⇩','⇩']]],[json,txt,csv]);
}

function sketchDimensionTargets(feature){
    const out=[];
    if(feature.type!=="sketch"||feature.kind!=="regions")return out;
    for(const row of feature.region_constraints||[]){
        if(row.parameter_id&&["length","radius"].includes(row.type)&&Number.isFinite(row.value))
            out.push({field:"constraint/"+row.parameter_id+"/value",label:row.type+" · entity "+(row.a+1),container:row,key:"value"});
    }
    for(const row of feature.region_patterns||[]){
        const o=row.options;if(!row.parameter_id||!o)continue;
        if(o.type==="rectangular")for(const key of ["dx","dy"])if(Number.isFinite(o[key]))out.push({field:"pattern/"+row.parameter_id+"/"+key,label:"Pattern "+key,container:o,key});
        if(o.type==="circular"&&Array.isArray(o.center))for(const [i,key] of ["cx","cy"].entries())if(Number.isFinite(o.center[i]))out.push({field:"pattern/"+row.parameter_id+"/"+key,label:"Pattern center "+key,container:o.center,key:i});
    }
    return out;
}
function setNamedDimension(feature,field,value){
    if(field.includes("/")){
        const targets=sketchDimensionTargets(feature).filter(t=>t.field===field);
        if(targets.length!==1)throw Error("Named sketch dimension missing or ambiguous");
        targets[0].container[targets[0].key]=value;
    }else{
        if(!Object.hasOwn(feature,field)||typeof feature[field]!=="number")throw Error("Invalid dimension");
        feature[field]=value;
    }
}
function parameters(){
    if(draft){status('Finish or cancel the current feature first.',true);return}
    const unit=model.units||'in',scale=unit==='in'?25.4:1;
    const message=panel('Parameters','Named dimensions in '+unit+'. Use =d9, =d9/2 or 25.4 mm. Geometry is always stored in millimetres.');
    if(!message)return;
    const available={rib:['thickness','distance','offset'],web:['thickness','distance','offset'],emboss:['distance'],datum_plane:['offset'],split_body:['offset'],press_pull:['distance'],offset_face:['distance'],sketch:['x','y','w','h','r','offset'],extrude:['distance','back_distance'],fillet:['size','end_radius'],chamfer:['size','second_size'],shell:['size'],hole:['x','y','diameter','depth','head_diameter','head_depth','offset','pitch','major_diameter'],sheet_metal:['thickness','radius','width','base','flange'],sheet_face:['thickness','width','length'],sheet_flange:['length','radius'],component:['tx','ty','tz'],move_copy:['tx','ty','tz'],linear_pattern:['spacing'],mirror:['offset']};
    const existing=model.parameters||{},names=new Set(Object.keys(existing));let counter=0;
    const table=el('table'),header=el('tr'),rows=[];
    for(const name of ['Parameter','Feature dimension','Equation / value ('+unit+')','Current ('+unit+')','Bind'])header.append(el('th',name));
    table.append(header);
    for(const feature of model.features){
        let fields=available[feature.type]||[];
        if(feature.type==='sketch')fields=fields.filter(k=>feature.kind==='circle'? !['w','h'].includes(k):['polygon','regions','spline'].includes(feature.kind)?k==='offset':k!=='r');
        if(feature.type==='sketch'&&(feature.profile_ref||feature.projection_profile))fields=fields.filter(k=>k==='offset');
        if(feature.type==='extrude'&&feature.extent!=='two_sided')fields=fields.filter(k=>k!=='back_distance');
        const dimensions=[...fields.filter(k=>typeof feature[k]==='number').map(key=>({field:key,label:key,container:feature,key})),...sketchDimensionTargets(feature)];
        for(const target of dimensions){
            const key=target.field;
            let name=Object.keys(existing).find(k=>existing[k].feature===feature.id&&existing[k].field===key);
            const prior=name?existing[name]:null;
            if(!name){while(names.has('d'+counter))counter++;name='d'+counter++;names.add(name)}
            const id=input(name),expr=input(prior?.expression||''),bind=input('','checkbox');bind.checked=!!prior||!key.includes('/');
            const tr=el('tr'),value=el('td',String(Number((target.container[target.key]/scale).toFixed(8))));
            expr.placeholder='Current dimension';
            const what=(feature.name||feature.type)+' / '+target.label;
            id.setAttribute('aria-label','Parameter name for '+what);expr.setAttribute('aria-label','Equation for '+what);bind.setAttribute('aria-label','Bind '+what);
            tr.append(add(el('td'),id),el('td',(feature.name||feature.type)+' / '+target.label),add(el('td'),expr),value,add(el('td'),bind));
            rows.push({feature:feature.id,field:key,id,expr,bind,value});table.append(tr);
        }
    }
    const applyButton=button('Apply equations and rebuild',async()=>{
        applyButton.disabled=true;
        try{
            const next=JSON.parse(JSON.stringify(model));next.units=unit;next.parameters={};
            for(const row of rows){
                if(!row.bind.checked)continue;
                const name=row.id.value.trim();
                if(!/^[A-Za-z][A-Za-z0-9_]{0,31}$/.test(name)||Object.hasOwn(next.parameters,name))throw Error('Invalid or repeated parameter: '+name);
                Object.defineProperty(next.parameters,name,{value:{feature:row.feature,field:row.field,expression:row.expr.value.trim()},enumerable:true});
            }
            const response=await request('/api/parameters',{model:next});const resolved=await response.json();
            for(const [name,result] of Object.entries(resolved)){
                const target=next.parameters[name];
                if(!target||!Number.isFinite(result.mm))throw Error('Invalid resolved dimension: '+name);
                setNamedDimension(next.features.find(f=>f.id===target.feature),target.field,result.mm);
            }
            if(await commit(next,selected)){
                for(const row of rows){if(resolved[row.id.value.trim()])row.value.textContent=String(Number(resolved[row.id.value.trim()].value.toFixed(8)))}
                message.textContent='Equations saved and model regenerated.';
            }else message.textContent=$('status').textContent||'Rebuild failed; original model retained.';
        }catch(e){message.textContent=e.message;status(e.message,true)}finally{applyButton.disabled=false;message.scrollIntoView({block:'nearest'})}
    });
    add(dialog,el('p','Blank equation keeps the current numeric dimension. Uncheck Bind to remove a named reference. Bound equations are edited here.'),applyButton,table);
}

function fea(){
    const message=panel('EZ FEA (Experimental)','Analyze a snapshot of one native CAD solid in the existing local EZ-FEA desktop application. Select supports, loads and material there. This does not change or save the CAD document.');
    if(!message)return;
    const instructions=el('p','The external solver uses Gmsh and CalculiX. Export a STEP manually, or configure the separately installed solver for one-click launch.');
    const link=el('a','EZ-FEA installation instructions',{href:'https://github.com/danieloculus0-bot/EZ-FEA',target:'_blank',rel:'noopener noreferrer'});
    let launchReady=false;
    const snapshot=()=>{if(draft)throw Error('Finish or cancel the current CAD command first.');return JSON.parse(JSON.stringify(model))};
    const send=button('Export STEP for EZ FEA',async()=>{
        send.disabled=launch.disabled=true;
        try{
            const r=await request('/api/fea',{operation:'export',model:snapshot()});
            download(await r.blob(),'EZ-FEA-part.step');
            message.textContent='Native STEP snapshot exported. Open it in EZ-FEA.';
        }catch(e){message.textContent=e.message}finally{send.disabled=false;launch.disabled=!launchReady}
    });
    const launch=button('Open in local EZ FEA',async()=>{
        send.disabled=launch.disabled=true;
        try{
            const r=await request('/api/fea',{operation:'launch',model:snapshot()});
            const result=await r.json();
            message.textContent=result.message;
        }catch(e){message.textContent=e.message}finally{send.disabled=false;launch.disabled=!launchReady}
    });
    launch.disabled=true;
    add(dialog,instructions,link);
    const beam=quickBeam(dialog,snapshot);
    arrange(['Native CAD solid','Beam setup','Analysis results','External solver handoff'],[['Analysis',[beam.solve],['⌁']],['Solver',[send,launch],['⇩','◇']],['Output',[beam.save],['⇩']]],[beam.save,send]);
    request('/api/fea',{operation:'status'}).then(r=>r.json()).then(d=>{
        launchReady=d.launch_available===true;launch.disabled=!launchReady;
        message.textContent=launchReady?'Local solver launcher configured.':'STEP handoff available. '+d.reason;
    }).catch(e=>{message.textContent=e.message});
}
function quickBeam(parent,snapshot){
    const section=el('section'),grid=el('div',undefined,{class:'wb-grid'}),output=el('pre','',{class:'wb-status'});
    output.style.whiteSpace='pre-wrap';
    section.append(el('h3','Quick Beam FEA'),el('p','Local one-element cantilever analysis for a straight rectangular solid. Fixed root, transverse end load, linear elastic. No external solver required. Imperial input and output.'));
    const axis=el('select'),load=el('select');
    for(const a of ['X','Y','Z']){axis.append(el('option',a,{value:a}));load.append(el('option',a,{value:a}))}
    const bounds=mesh?.properties?.bounds||[0,0,0],idx=bounds.indexOf(Math.max(...bounds));
    axis.value=['X','Y','Z'][idx]||'X';load.value=axis.value==='Y'?'Z':'Y';
    const force=input(100,'number'),young=input(29000000,'number'),yieldValue=input(36000,'number');
    for(const i of [force,young,yieldValue])i.step='any';
    add(grid,add(el('label','Beam length axis'),axis),add(el('label','Load direction axis'),load),add(el('label','Tip force (lbf)'),force),add(el('label',"Young's modulus (psi)"),young),add(el('label','Yield strength (psi)'),yieldValue));
    let result=null,version=0,source=null;
    const invalidate=()=>{version++;result=null;source=null;save.disabled=true;output.textContent=''};
    const save=button('Export beam receipt',()=>{if(!result||JSON.stringify(model)!==source){invalidate();output.textContent='Model changed; solve again.';return}download(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}),'EZ-FEA-beam.json')});save.disabled=true;
    for(const field of [axis,load,force,young,yieldValue])field.oninput=invalidate;
    const solve=button('Solve beam',async()=>{
        invalidate();const token=version;solve.disabled=true;
        try{
            const m=snapshot(),setup={axis:axis.value,load_axis:load.value,force_n:Number(force.value)*4.4482216152605,youngs_mpa:Number(young.value)*0.006894757293168,yield_mpa:Number(yieldValue.value)*0.006894757293168};
            const r=await request('/api/fea',{operation:'beam',model:m,setup}),d=await r.json();
            if(token!==version||JSON.stringify(model)!==JSON.stringify(m))throw Error('Inputs changed; solve again.');
            result=d;source=JSON.stringify(m);save.disabled=false;
            output.textContent='Tip deflection: '+(d.tip_displacement_mm/25.4).toFixed(6)+' in\nRoot bending stress: '+(d.root_bending_stress_mpa/0.006894757293168).toFixed(1)+' psi\nNominal yield ratio: '+d.nominal_yield_ratio.toFixed(3)+'\nRoot reaction: '+(d.root_reaction_n/4.4482216152605).toFixed(2)+' lbf\n'+d.scope+'\n'+d.flags.join('\n');
        }catch(e){output.textContent=e.message}finally{solve.disabled=false}
    });
    workspace.properties.prepend(grid);add(section,output);parent.append(section);return {solve,save};
}
window.EZWorkbenches={fair,cam,fea,parameters};
})();
