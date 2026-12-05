// Live preview for the everyday feature commands. While a feature form is
// open, edits are rebuilt on the server (debounced) and the resulting edges
// are drawn over the model in the accent colour. The preview is transient:
// it never commits, never touches undo history, and a late or failed
// response can never overwrite newer state (epoch + draft/model identity).
(()=>{
  'use strict';
  const TYPES=new Set(['extrude','revolve','sweep','loft','hole','fillet','chamfer','shell',
    'linear_pattern','circular_pattern','mirror']);
  let preview=null,epoch=0,timer=null,lastKey='';
  const form=document.getElementById('form');
  if(!form)return;
  const note=()=>{let n=document.getElementById('ez_feature_preview_note');
    if(!n&&draft&&TYPES.has(draft.type)){const actions=$('apply')?.closest('.actions');if(!actions)return null;
      n=document.createElement('p');n.id='ez_feature_preview_note';n.setAttribute('role','status');
      n.style.cssText='font-size:11px;color:#9fb0b8;margin:4px 0 6px';actions.before(n)}
    return n};
  function clear(){clearTimeout(timer);++epoch;if(preview){preview=null;draw()}}
  function candidate(){
    try{formValues()}catch(e){}
    const f=copy(draft),next=copy(model),i=next.features.findIndex(x=>x.id===f.id);
    if(i<0)next.features.push(f);else next.features[i]=f;
    directEquations(next,f);
    return next;
  }
  function request(){
    clearTimeout(timer);
    const f=draft,base=model,serial=++epoch;
    if(!f||!TYPES.has(f.type)||mode!=='model'){if(preview){preview=null;draw()}return}
    timer=setTimeout(async()=>{
      if(draft!==f||model!==base||serial!==epoch)return;
      let next;try{next=candidate()}catch(e){const n=note();if(n)n.textContent=e.message;return}
      const key=JSON.stringify(next);if(key===lastKey&&preview?.draft===f)return;lastKey=key;
      const n=note();if(n)n.textContent='Previewing…';
      try{
        const data=await build(next);
        if(draft!==f||model!==base||serial!==epoch)return;
        preview={draft:f,model:base,data};
        const p=data.properties,before=mesh?.properties?.volume||0,u=lengthUnit(),k=lengthScale()**3;
        const delta=p&&p.volume!=null?(p.volume-before)/k:null;
        if(n)n.textContent=p?`Preview: ${Number((p.volume/k).toPrecision(6))} ${u}³`+
          (before&&delta?` (${delta>0?'+':''}${Number(delta.toPrecision(4))} ${u}³)`:'')+` · ${p.solids} solid${p.solids===1?'':'s'}`:'';
        draw();
      }catch(e){
        if(draft!==f||model!==base||serial!==epoch)return;
        preview=null;lastKey='';
        if(n)n.textContent='Preview unavailable: '+e.message;
        draw();
      }
    },300);
  }
  const baseDraw=draw;
  draw=function(){
    baseDraw();
    if(mode!=='model'||!preview||preview.draft!==draft||preview.model!==model)return;
    const b=basis();ctx.save();ctx.setLineDash([]);
    for(const path of preview.data.edges||[]){
      const ps=path.map(v=>project(v,b));
      ctx.beginPath();ctx.moveTo(ps[0][0],ps[0][1]);for(const p of ps.slice(1))ctx.lineTo(p[0],p[1]);
      ctx.strokeStyle='rgba(188,243,107,.95)';ctx.lineWidth=1.6;ctx.stroke();
    }
    ctx.restore();
  };
  window.ezFeaturePreview={active:()=>!!preview&&preview.draft===draft&&preview.model===model,data:()=>preview?.data};
  form.addEventListener('input',request);form.addEventListener('change',request);
  // Picking edges or faces in the viewport changes the draft without a form
  // event; refresh the preview after the pick handlers have run.
  c.addEventListener('click',()=>{if(draft&&TYPES.has(draft.type))setTimeout(request,0)});
  new MutationObserver(()=>{if(!draft||!TYPES.has(draft.type))clear();else if(preview?.draft!==draft){preview=null;lastKey='';request()}})
    .observe(form,{childList:true});
})();
