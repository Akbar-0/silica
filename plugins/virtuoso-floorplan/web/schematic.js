"use strict";
globalThis.SchematicView=function({svg,atlas,revision,onPick,onEnter,onPickMember,onTrace}) {
  const $=id=>document.getElementById(id), ns="http://www.w3.org/2000/svg";
  const I=globalThis.FloorplanI18n;
  const tr=(k,v)=>I?I.t(k,v):k;
  const hasOwn=(o,k)=>I?I.hasOwn(o,k):Object.prototype.hasOwnProperty.call(o,k);
  const clearNode=el=>{if(I)I.clearNode(el);else while(el.firstChild)el.removeChild(el.firstChild);};
  let current=null, drawing=null, view, down=null, lastClick=null, selectedKey=null;
  let targets=[], active=[], wires=[], activeWires=[];
  function add(tag,attrs,parent=svg) {
    const node=document.createElementNS(ns,tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    parent.append(node);return node;
  }
  function setView(box) {view=box;svg.setAttribute("viewBox",box.join(" "));}
  function frame(box,margin) {
    const [x,y,w,h]=box, pad=Math.max(.06,Math.max(w,h)*margin);
    setView([x-pad,y-pad,w+pad*2,h+pad*2]);
  }
  function zoom(factor,anchor) {
    if(!drawing)return;
    const [x,y,w,h]=view, [u,v]=anchor||[x+w/2,y+h/2];
    const size=Math.max(w,h), original=Math.max(...drawing.bounds.slice(2));
    const ratio=Math.max(original/300,Math.min(original*6,size/factor))/size;
    setView([u+(x-u)*ratio,v+(y-v)*ratio,w*ratio,h*ratio]);
  }
  function locate() {
    const boxes=[...active.map(t=>t.hit.box),...activeWires.map(w=>w.box)];
    if(!boxes.length)return;
    const x=Math.min(...boxes.map(b=>b[0])), y=Math.min(...boxes.map(b=>b[1]));
    const r=Math.max(...boxes.map(b=>b[0]+b[2])), b=Math.max(...boxes.map(b=>b[1]+b[3]));
    const margin=activeWires.length ? .12 : (active.length===1 ? 1.1 : .65);
    frame([x,y,r-x,b-y],margin);
  }
  $("schLocate").onclick=locate;
  $("schFit").onclick=()=>{if(drawing)frame(drawing.bounds,.025);};
  $("schPlus").onclick=()=>zoom(1.5);
  $("schMinus").onclick=()=>zoom(1/1.5);

  function sync(layer,chosen,primary,trace) {
    if(current!==layer) {
      current=layer;
      drawing=(atlas?.revision===revision ? atlas.cells?.[layer.master] : atlas?.cells?.[layer.master]) || null;
      clearNode(svg);targets=[];active=[];wires=[];activeWires=[];selectedKey=null;lastClick=null;down=null;
      for(const id of ["schFit","schPlus","schMinus"])$(id).disabled=!drawing;
      if(drawing) {
        const [x,y,width,height]=drawing.bounds;
        const img=add("image",{x,y,width,height,href:drawing.src,"pointer-events":"none"});
        img.addEventListener("error",()=>{if(img.isConnected)$("schStatus").textContent=tr("schLoadFail");});
        const children=new Map();
        for(const n of layer.children) {
          const id=PhysicalLayout.owner(n);
          if(!children.has(id))children.set(id,[]);
          children.get(id).push(n);
        }
        wires=(drawing.wires || []).map(net=>{
          const points=net.paths.flat(), xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
          const left=Math.min(...xs), top=Math.min(...ys);
          const d=net.paths.map(path=>"M"+path.map(p=>p.join(" ")).join(" L")).join(" ");
          const element=add("path",{d,"data-wire":net.name,tabindex:0,role:"button",
            "aria-label":tr("schWireAria",{name:net.name}),"aria-pressed":"false"});
          add("title",{},element).textContent=net.name;
          return {net,element,box:[left,top,Math.max(...xs)-left,Math.max(...ys)-top]};
        });
        targets=drawing.hits.map(hit=>{
          const [x,y,width,height]=hit.box;
          const element=add("rect",{x,y,width,height,"data-symbol":hit.name,"aria-label":tr("schSymAria",{name:hit.name}),
            role:"button",tabindex:0,"aria-pressed":"false"});
          add("title",{},element).textContent=layer.path+"/"+hit.name;
          return {hit,element,nodes:hit.ids.flatMap(id=>children.get(id)||[])};
        });
        frame(drawing.bounds,.025);
      }
    }
    const selected=chosen.size?[...chosen]:primary?.parent===layer?[primary]:[];
    const key=JSON.stringify([selected.map(n=>n.path),trace?.name]);
    if(key===selectedKey)return;
    selectedKey=key;
    const nodes=new Set(selected);
    for(const t of active){
      t.element.setAttribute("aria-pressed","false");t.element.removeAttribute("data-connected");
    }
    active=targets.filter(t=>t.nodes.some(n=>trace?hasOwn(trace.pins,PhysicalLayout.owner(n)):nodes.has(n)));
    for(const t of active) {
      if(trace)t.element.setAttribute("data-connected","true");
      else t.element.setAttribute("aria-pressed","true");
    }
    for(const w of activeWires)w.element.setAttribute("aria-pressed","false");
    const bits=new Set(trace?.bits);
    activeWires=trace?wires.filter(w=>w.net.bits.every(bit=>bits.has(bit))):[];
    for(const w of activeWires)w.element.setAttribute("aria-pressed","true");
    $("schLocate").disabled=!active.length && !activeWires.length;
    const names=selected.map(n=>n.id);
    const sep=", ";
    $("schStatus").textContent=!drawing?tr("schMissing"):
      trace?tr("schNetStatus",{name:trace.name,n:Object.keys(trace.pins).length}):
      names.length?tr("schSelected",{n:names.length,names:names.slice(0,5).join(sep)+(names.length>5?" …":"")}):
      tr("schDefaultHint");
    $("schStatus").title=trace?trace.name:names.join(sep);
  }
  const targetOf=el=>targets.find(t=>t.element===el.closest("[data-symbol]"));
  // Wires one schematic grid apart can fall inside the same screen-pixel hit
  // area at fit zoom. Resolve against the actual segments, including diagonals.
  function nearestWire(ev) {
    const matrix=svg.getScreenCTM();
    if(!matrix || !matrix.a)return null;
    const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(matrix.inverse());
    let best=null, distance=(5/matrix.a)**2;
    for(const w of wires)for(const path of w.net.paths)for(let i=1;i<path.length;i++){
      const [x,y]=path[i-1],[u,v]=path[i], dx=u-x,dy=v-y;
      const f=Math.max(0,Math.min(1,((p.x-x)*dx+(p.y-y)*dy)/(dx*dx+dy*dy || 1)));
      const d=(p.x-x-f*dx)**2+(p.y-y-f*dy)**2;
      if(d<distance){distance=d;best=w;}
    }
    return best;
  }
  if(I) I.onPinch(svg,()=>{down=null;lastClick=null;},(factor,x,y,dx,dy)=>{
    const matrix=svg.getScreenCTM();
    if(!drawing || !matrix || !matrix.a)return;
    const p=new DOMPoint(x,y).matrixTransform(matrix.inverse());
    zoom(factor,[p.x,p.y]);
    const scale=svg.getScreenCTM().a,[vx,vy,vw,vh]=view;
    setView([vx-dx/scale,vy-dy/scale,vw,vh]);
  });
  svg.addEventListener("wheel",ev=>{
    if(!drawing)return;
    const matrix=svg.getScreenCTM();
    if(!matrix)return;
    ev.preventDefault();
    const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(matrix.inverse());
    zoom(ev.deltaY<0?1.24:1/1.24,[p.x,p.y]);
  },{passive:false});
  svg.addEventListener("pointerdown",ev=>{
    if(!drawing || ev.button!==0 || down)return;
    const matrix=svg.getScreenCTM();
    if(!matrix || !matrix.a)return;
    const target=targetOf(ev.target);
    down={id:ev.pointerId,x:ev.clientX,y:ev.clientY,view:[...view],scale:matrix.a,
      target,wire:target?null:nearestWire(ev),moved:false};
    try { svg.setPointerCapture(ev.pointerId); } catch {}
  });
  svg.addEventListener("pointermove",ev=>{
    if(!down || ev.pointerId!==down.id)return;
    const dx=ev.clientX-down.x,dy=ev.clientY-down.y;
    if(!down.moved && Math.hypot(dx,dy)<3)return;
    down.moved=true;
    const [x,y,w,h]=down.view;
    setView([x-dx/down.scale,y-dy/down.scale,w,h]);
  });
  svg.addEventListener("pointerup",ev=>{
    if(!down || ev.pointerId!==down.id)return;
    const d=down;down=null;
    if(d.moved){lastClick=null;return;}
    if(d.wire){lastClick=null;onTrace(d.wire.net);return;}
    const members=d.target?.nodes||[], now=performance.now();
    if(!ev.ctrlKey && lastClick?.target===d.target && now-lastClick.time<420) {
      const expandable=members.filter(m=>m.children.length>0);
      if(expandable.length===1) {
        lastClick=null;onEnter(expandable[0]);return;
      }
      if(expandable.length>1 && onPickMember) {
        lastClick=null;onPickMember(d.target.hit.name,expandable);return;
      }
    }
    lastClick=ev.ctrlKey?null:{target:d.target,time:now};
    onPick(members,ev.ctrlKey);
  });
  svg.addEventListener("lostpointercapture",()=>{down=null;});
  svg.addEventListener("keydown",ev=>{
    if(ev.key==="Escape"){ev.preventDefault();lastClick=null;onPick([],false);return;}
    const t=targetOf(ev.target);
    if(!["Enter"," "].includes(ev.key))return;
    if(t){ev.preventDefault();onPick(t.nodes,ev.ctrlKey);return;}
    const wire=wires.find(w=>w.element===ev.target);
    if(wire){ev.preventDefault();onTrace(wire.net);}
  });
  return {sync,locate};
};
