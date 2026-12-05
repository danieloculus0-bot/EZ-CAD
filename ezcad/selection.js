// Select first, then command. With no command active, clicking the part
// selects an edge (or, away from edges, a face) by its persistent topology
// reference; Shift/Ctrl+click adds or removes, clicking empty space or Esc
// clears. Hover shows what a click would pick. Starting Fillet or Chamfer
// reuses the selected edges, Shell the selected face, and Start 2D Sketch
// sketches directly on a selected planar face, so nothing is picked twice.
(()=>{
  'use strict';
  let picks=[],hover=null,queued=false,lastDraft=null;
  const EDGE_PX=8;
  const assembly=()=>model.features.some(f=>!f.suppressed&&f.type==='component');
  function active(){return mode==='model'&&!draft&&!!mesh?.edge_refs?.length&&!mesh.hybrid&&!mesh.sheet_flat_view&&!assembly()
    &&!(typeof assemblyMateSession!=='undefined'&&assemblyMateSession)}
  function pick(x,y){
    const data=mesh,b=basis(),front=frontFace(x,y,data);
    let best=EDGE_PX,idx=-1;
    for(const [i,path] of (data.edges||[]).entries()){
      const pts=path.map(v=>project(v,b));
      for(let j=1;j<pts.length;j++){
        const a=pts[j-1],q=pts[j],dx=q[0]-a[0],dy=q[1]-a[1];
        const t=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy||1)));
        const px=a[0]+t*dx,py=a[1]+t*dy,d=Math.hypot(x-px,y-py);
        if(d<best&&a[2]+t*(q[2]-a[2])>=frontFace(px,py,data).z-Math.max(.2,1/view.zoom)){best=d;idx=i}
      }
    }
    if(idx>=0)return {kind:'edge',ref:data.edge_refs[idx],index:idx};
    if(front.hit?.ref){
      const u=(x-W()/2-view.px)/view.zoom,v=(H()/2+view.py-y)/view.zoom;
      const point=view.center.map((c0,i)=>c0+u*b[0][i]+v*b[1][i]+front.z*b[2][i]);
      return {kind:'face',ref:front.hit.ref,face:front.hit,point};
    }
    return null;
  }
  const key=p=>p&&p.kind+':'+JSON.stringify(p.ref);
  function describe(){
    const e=picks.filter(p=>p.kind==='edge').length,f=picks.filter(p=>p.kind==='face');
    if(!picks.length)return '';
    const parts=[];if(e)parts.push(e+' edge'+(e>1?'s':''));if(f.length)parts.push(f.length+' face'+(f.length>1?'s':''));
    const next=e&&!f.length?'Fillet or Chamfer uses them':f.length===1&&!e&&f[0].ref.kind==='PLANE'?'Sketch, Hole and Shell use it':'';
    return 'Selected '+parts.join(', ')+(next?' · '+next:'')+' · Esc clears';
  }
  function announce(){const t=describe();if(t)status(t);else if(document.getElementById('status')?.textContent.startsWith('Selected '))status('Ready')}
  c.addEventListener('click',e=>{
    if(e.button!==0||!active())return;
    const [x,y]=loc(e),hit=pick(x,y),add=e.shiftKey||e.ctrlKey||e.metaKey;
    if(!hit){if(!add&&picks.length){picks=[];announce();draw()}return}
    const i=picks.findIndex(p=>key(p)===key(hit));
    if(add){if(i>=0)picks.splice(i,1);else picks.push(hit)}
    else picks=i>=0&&picks.length===1?[]:[hit];
    announce();draw();
  });
  c.addEventListener('pointermove',e=>{
    if(!active()||e.buttons){if(hover){hover=null;draw()}return}
    const [x,y]=loc(e);if(queued)return;queued=true;
    requestAnimationFrame(()=>{queued=false;if(!active())return;const h=pick(x,y);if(key(h)!==key(hover)){hover=h;draw()}});
  });
  c.addEventListener('pointerleave',()=>{if(hover){hover=null;draw()}});
  document.addEventListener('keydown',e=>{
    if(e.key!=='Escape'||!picks.length||draft)return;
    const t=e.target;if(t&&/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))return;
    picks=[];announce();draw();
  });
  function paint(p,color,width,fill){
    const b=basis();
    if(p.kind==='edge'){const i=mesh.edge_refs.findIndex(r=>same(r,p.ref));if(i<0)return;const ps=mesh.edges[i].map(v=>project(v,b));for(let j=1;j<ps.length;j++)line(ps[j-1],ps[j],color,width);return}
    const f=(mesh.face_meshes||[]).find(a=>same(a.ref,p.ref));if(!f)return;
    const vs=f.vertices.map(v=>project(v,b));ctx.fillStyle=fill;
    for(const t of f.triangles){ctx.beginPath();ctx.moveTo(vs[t[0]][0],vs[t[0]][1]);ctx.lineTo(vs[t[1]][0],vs[t[1]][1]);ctx.lineTo(vs[t[2]][0],vs[t[2]][1]);ctx.closePath();ctx.fill()}
  }
  const baseDraw=draw;
  draw=function(){
    baseDraw();
    if(mode!=='model'||draft)return;
    ctx.save();
    if(hover&&!picks.some(p=>key(p)===key(hover)))paint(hover,'#e8f2f5',2,'rgba(232,242,245,.16)');
    for(const p of picks)paint(p,'#bcf36b',3,'rgba(188,243,107,.33)');
    ctx.restore();
  };
  // Seed a newly started command from the selection, then clear it.
  function seed(){
    const f=draft;if(f===lastDraft)return;lastDraft=f;
    if(!f||!picks.length||model.features.some(x=>x.id===f.id))return;
    const edges=picks.filter(p=>p.kind==='edge').map(p=>copy(p.ref)),faces=picks.filter(p=>p.kind==='face');
    let used=false;
    if((f.type==='fillet'||f.type==='chamfer')&&edges.length){f.edge_refs=edges;used=true}
    else if(f.type==='shell'&&faces.length===1&&!edges.length){f.face_ref=copy(faces[0].ref);used=true}
    else if(f.type==='hole'&&faces.length===1&&!edges.length&&faces[0].ref.kind==='PLANE'){
      // Drill normal to the picked face, centred where it was clicked.
      const n=faces[0].face.plane_frame?.normal,pt=faces[0].point;
      const frames={XY:[[1,0,0],[0,1,0],[0,0,1]],XZ:[[1,0,0],[0,0,1],[0,-1,0]],YZ:[[0,1,0],[0,0,1],[1,0,0]]};
      const hit=n&&Object.entries(frames).find(([,fr])=>fr[2][0]*n[0]+fr[2][1]*n[1]+fr[2][2]*n[2]>1-1e-9);
      // A screen pick is approximate: round the centre to 0.001 in / 0.01 mm.
      const tidy=v=>{const q=lengthUnit()==='in'?.0254:.01;return Math.round(v/q)*q};
      if(hit&&pt){const [name,fr]=hit;f.plane=name;f.x=tidy(fr[0].reduce((s0,a,i)=>s0+a*pt[i],0));f.y=tidy(fr[1].reduce((s0,a,i)=>s0+a*pt[i],0));
        f.offset=fr[2].reduce((s0,a,i)=>s0+a*pt[i],0);f.start='surface';used=true}
      else status('Holes drill into faces that face +X, -Y or +Z; pick such a face or enter the centre',true);
    }
    else if(f.type==='sketch_setup'&&faces.length===1&&!edges.length&&faces[0].ref.kind==='PLANE'&&mesh.projection_source){
      chooseSketchPlane('XY');draft.face_source=mesh.projection_source;draft.sketch_face=copy(faces[0].ref);used=true;
    }
    if(!used)return;
    picks=[];hover=null;lastDraft=draft;status(used&&f.type==='sketch_setup'?'Sketching on the selected face':'Using the selected geometry');
    queueMicrotask(()=>{renderForm();draw();if(typeof updateSelectionHint==='function')updateSelectionHint();
      $('form')?.dispatchEvent(new Event('change'))});
  }
  // Picked edges override the automatic edge set; say so on the form.
  if(typeof updateSelectionHint==='function'){const baseHint=updateSelectionHint;updateSelectionHint=function(){baseHint();
    const s=$('f_edges');if(s&&draft){s.disabled=!!draft.edge_refs?.length;s.title=s.disabled?'Picked edges are used. Clear picked geometry to use an automatic edge set.':''}}}
  const form=$('form');
  if(form)new MutationObserver(()=>{seed();if(draft&&(draft.type==='fillet'||draft.type==='chamfer')&&typeof updateSelectionHint==='function')updateSelectionHint()}).observe(form,{childList:true});
  // Geometry changed underneath the selection (undo, edit, document switch):
  // keep only picks whose persistent references still resolve.
  const baseShow=showMesh;
  showMesh=function(...args){const r=baseShow(...args);
    picks=picks.filter(p=>p.kind==='edge'?mesh.edge_refs?.some(r=>same(r,p.ref)):mesh.face_meshes?.some(f=>same(f.ref,p.ref)));hover=null;return r};
  window.ezSelection={picks:()=>picks.map(p=>({kind:p.kind,ref:copy(p.ref)})),clear:()=>{picks=[];draw()}};
})();
