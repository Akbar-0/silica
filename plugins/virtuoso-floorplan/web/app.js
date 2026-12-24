"use strict";
(() => {
  const F=Floorplan, data=FLOORPLAN_DATA, base=INITIAL_FLOORPLAN, review=REVIEWED_PLACEMENT;
  const P=PhysicalLayout, seed=PlacementReview.revisedSeed(base,review);
  const I=globalThis.FloorplanI18n;
  const tr=(k,v)=>I?I.t(k,v):k;
  const hasOwn=(o,k)=>I?I.hasOwn(o,k):Object.prototype.hasOwnProperty.call(o,k);
  const lastItem=a=>I?I.last(a):(a && a.length?a[a.length-1]:undefined);
  const clearNode=el=>{if(I)I.clearNode(el);else while(el.firstChild)el.removeChild(el.firstChild);};
  const logical=SharedFloorplan.create(data,seed);
  const model=P.create(data,logical), {root,all}=model;
  const rawPhys=globalThis.PHYSICAL_PLAN || globalThis.GEMINI_PHYSICAL_PLAN || null;
  const physicalPlan=rawPhys && rawPhys.revision===data.revision && rawPhys.masters && Object.keys(rawPhys.masters).length ? rawPhys : null;
  if(physicalPlan && !model.restore(physicalPlan.masters))throw Error("Invalid saved physical plan");
  let routingPlan=(() => {
    const raw=globalThis.ROUTING_PLAN || globalThis.GEMINI_ROUTING_PLAN || null;
    if(raw && (!raw.revision || raw.revision===data.revision)) return raw;
    return {revision:data.revision,edition:"empty",masters:{}};
  })();
  let showRouting=false;
  const hiddenLayers=new Set();
  const DEFAULT_METALS={
    M1:{color:"#60a5fa",label:"M1"},
    M2:{color:"#f87171",label:"M2"},
    M3:{color:"#c084fc",label:"M3"},
    M4:{color:"#fbbf24",label:"M4"},
    M5:{color:"#f472b6",label:"M5"},
    M6:{color:"#34d399",label:"M6"},
    M7:{color:"#38bdf8",label:"M7"},
    M8:{color:"#fb923c",label:"M8"},
    M9:{color:"#a3e635",label:"M9"},
    M10:{color:"#e879f9",label:"M10"}
  };
  const GR_STYLES={
    GUARD_NW:{fill:"#2dd4bf",stroke:"#14b8a6",label:"N+ GuardRing"},
    GUARD_NWELL:{fill:"#2dd4bf",stroke:"#14b8a6",label:"N-Well GuardRing"},
    GUARD_ISO:{fill:"#f472b6",stroke:"#ec4899",label:"Iso GuardRing"},
    GUARD_PSUB:{fill:"#4ade80",stroke:"#22c55e",label:"P+ GuardRing"}
  };
  function metalStyle(name) {
    const custom=routingPlan?.layerStack?.[name];
    if(custom)return {color:custom.color||"#94a3b8",label:custom.label||name};
    return DEFAULT_METALS[name] || {color:"#94a3b8",label:name};
  }
  function activeLayerOrder(rt) {
    const seen=new Set();
    const order=[];
    const preferred=routingPlan?.layerOrder || Object.keys(DEFAULT_METALS);
    for(const lyr of preferred) {
      if((rt.wires||[]).some(w=>w[0]===lyr)){seen.add(lyr);order.push(lyr);}
    }
    for(const w of rt.wires||[]) {
      if(w[0] && !seen.has(w[0])){seen.add(w[0]);order.push(w[0]);}
    }
    return order;
  }
  const currentRouting=()=>routingPlan?.masters?.[current.master] || null;
  function expandBusExpr(expr) {
    const out=[];
    for(const raw of String(expr||"").split(",")) {
      const tok=raw.trim();
      if(!tok)continue;
      const m=tok.match(/^(.+)<(\d+):(\d+)>$/);
      if(m) {
        const baseName=m[1], a=+m[2], b=+m[3], step=a<=b?1:-1;
        for(let i=a;step>0?i<=b:i>=b;i+=step)out.push(baseName+"<"+i+">");
      } else out.push(tok);
    }
    return out;
  }
  function traceNetByName(netName) {
    if(!netName)return;
    if(tracedNet?.name===netName) {tracedNet=null;message="";tree();details();draw();return;}
    const pins={};
    for(const child of current.children) {
      const own=P.owner(child);
      for(const [pin,net] of Object.entries(child.spec.nets||{})) {
        if(net!==netName && !expandBusExpr(net).includes(netName))continue;
        if(!pins[own])pins[own]=[];
        if(!pins[own].includes(pin))pins[own].push(pin);
      }
    }
    chosen.clear();selected=current;tracedNet={name:netName,pins};lastClick=null;
    message=tr("tracingNet",{name:netName});
    tree();details();draw();
  }
  function toggleLayerFilter(key) {
    if(hiddenLayers.has(key))hiddenLayers.delete(key);
    else hiddenLayers.add(key);
    draw();
  }
  function updateRoutingUI() {
    const btn=$("toggleRouting"), leg=$("routingLegend"), rt=currentRouting();
    if(btn) {
      btn.setAttribute("aria-pressed",String(showRouting));
      btn.textContent=showRouting?tr("hideRouting"):tr("showRouting");
    }
    if(!leg)return;
    if(!showRouting || !rt) {leg.hidden=true;return;}
    leg.hidden=false;
    clearNode(leg);
    const pills=[];
    if(rt.guardRings?.length)pills.push(["GUARD","#2dd4bf","GuardRing"]);
    for(const lyr of activeLayerOrder(rt)) {
      const st=metalStyle(lyr);
      pills.push([lyr,st.color,st.label]);
    }
    if(rt.vias?.length)pills.push(["VIA","#ffffff","Via"]);
    if(rt.ports?.length)pills.push(["PORT","#74fff2","Port"]);
    for(const [layerKey,col,lbl] of pills) {
      const b=html("button","rl-item");
      b.type="button";
      b.dataset.layerFilter=layerKey;
      const visible=!hiddenLayers.has(layerKey);
      b.setAttribute("aria-pressed",String(visible));
      b.title=visible?tr("layerHideTitle",{lbl}):tr("layerShowTitle",{lbl});
      const sw=html("i","rl-sw");
      sw.style.background=col;
      b.append(sw,lbl);
      b.onclick=ev=>{ev.stopPropagation();toggleLayerFilter(layerKey);};
      leg.append(b);
    }
    const grCnt=rt.summary?.guardRings ?? (rt.guardRings?.length || 0);
    const wireCnt=rt.summary?.wires ?? (rt.wires?.length || 0);
    const viaCnt=rt.summary?.vias ?? (rt.vias?.length || 0);
    const shorts=rt.summary?.shorts ?? 0;
    const ties=rt.summary?.bodyViaGuardRing;
    const parts=[tr("grCount",{n:grCnt})];
    if(Number.isFinite(ties) && ties>0)parts.push(ties+" "+(rt.summary?.tieLabel || tr("tieLabelDefault")));
    parts.push(tr("wiresVias",{w:wireCnt,v:viaCnt}));
    parts.push(tr("shortsCount",{n:shorts}));
    leg.append(html("span","rl-meta",parts.join(" · ")));
  }
  function paintGuardRings(rt) {
    if(hiddenLayers.has("GUARD") || !rt.guardRings?.length)return;
    const [vw,vh]=svgSize();
    const g=el("g",{"data-routing-layer":"guard-rings"},svg);
    const activeNet=tracedNet?.name || null;
    for(const gr of rt.guardRings) {
      if(!gr || !Array.isArray(gr.outer) || !Array.isArray(gr.inner))continue;
      const st=GR_STYLES[gr.type] || GR_STYLES.GUARD_PSUB;
      const [ox0,oy0,ox1,oy1]=gr.outer, [ix0,iy0,ix1,iy1]=gr.inner;
      const [sox0,soy0]=screen(ox0,oy0), [sox1,soy1]=screen(ox1,oy1);
      const [six0,siy0]=screen(ix0,iy0), [six1,siy1]=screen(ix1,iy1);
      if(sox1<0 || soy1<0 || sox0>vw || soy0>vh)continue;
      const hit=activeNet===gr.net, dim=activeNet && !hit;
      const rg=el("g",{"data-route-net":gr.net,"data-guard-ring":gr.id},g);
      el("title",{},rg,tr("grTooltip",{id:gr.id,label:st.label,net:gr.net})+(gr.bodyTies?tr("grTooltipTies",{n:gr.bodyTies}):""));
      const d="M "+sox0+" "+soy0+" H "+sox1+" V "+soy1+" H "+sox0+" Z M "+six0+" "+siy0+" H "+six1+" V "+siy1+" H "+six0+" Z";
      el("path",{d,"fill-rule":"evenodd",fill:st.fill,"fill-opacity":dim?0.10:hit?0.68:0.34,
        stroke:hit?"#ffffff":st.stroke,"stroke-width":hit?2.2:1.0,"stroke-opacity":dim?0.18:0.86},rg);
      if((cam.s>=4.2 || hit) && gr.ties?.length) {
        const tg=el("g",{"pointer-events":"none"},rg);
        for(const [bx,by,tx,ty] of gr.ties) {
          const [sx0,sy0]=screen(bx,by), [sx1,sy1]=screen(tx,ty);
          el("line",{x1:sx0,y1:sy0,x2:sx1,y2:sy1,stroke:st.fill,"stroke-opacity":dim?0.10:0.48,"stroke-width":Math.max(0.8,0.12*cam.s),"stroke-dasharray":"2 2"},tg);
          el("circle",{cx:sx0,cy:sy0,r:Math.max(1.2,0.16*cam.s),fill:st.fill,"fill-opacity":dim?0.15:0.78},tg);
        }
      }
      const boxW=sox1-sox0;
      if((hit && boxW>32) || (boxW>160 && cam.s>=1.5) || (boxW>84 && cam.s>=3.8)) {
        el("text",{x:sox0+4,y:soy0-4,fill:st.fill,"fill-opacity":dim?0.20:0.92,"font-size":Math.min(11,Math.max(9,cam.s*1.8)),
          "font-weight":600,"paint-order":"stroke",stroke:"#0f1c24","stroke-width":2.5,"pointer-events":"none"},rg,gr.id+" ("+gr.net+")");
      }
    }
  }
  function paintRoutingOverlay(rt) {
    const [vw,vh]=svgSize();
    const activeNet=tracedNet?.name || null;
    const wg=el("g",{"data-routing-layer":"metals"},svg);
    const layerOrder=activeLayerOrder(rt);
    const byLayer=new Map(layerOrder.map(l=>[l,[]]));
    for(const w of rt.wires||[]) {
      if(byLayer.has(w[0]))byLayer.get(w[0]).push(w);
    }
    for(const lyr of layerOrder) {
      if(hiddenLayers.has(lyr))continue;
      const col=metalStyle(lyr).color;
      const lg=el("g",{"data-metal":lyr},wg);
      const list=byLayer.get(lyr);
      for(let pass=0;pass<2;pass++) {
        if(pass===1 && !activeNet)break;
        for(const seg of list) {
          const [,net,x0,y0,x1,y1,width,role="sig"]=seg;
          const isHit=activeNet===net;
          if(activeNet && ((pass===0 && isHit) || (pass===1 && !isHit)))continue;
          const hw=width*0.5;
          const rx0=Math.min(x0,x1)-hw, ry0=Math.min(y0,y1)-hw;
          const rw=Math.abs(x1-x0)+width, rh=Math.abs(y1-y0)+width;
          const [sx,sy]=screen(rx0,ry0);
          const sw=Math.max(1.2,rw*cam.s), sh=Math.max(1.2,rh*cam.s);
          if(sx+sw<0 || sy+sh<0 || sx>vw || sy>vh)continue;
          const baseOp=lyr==="M5"||lyr==="M6"?0.68:lyr==="M4"?0.78:0.84;
          const op=activeNet?(isHit?0.98:0.10):baseOp;
          const r=el("rect",{x:sx,y:sy,width:sw,height:sh,fill:isHit?"#fff3a1":col,"fill-opacity":op,
            stroke:isHit?col:"none","stroke-width":isHit?1.2:0,"data-route-net":net,"data-wire-layer":lyr},lg);
          el("title",{},r,tr("wireTooltip",{net,lyr,role,w:fmt(width,2)}));
        }
      }
    }
    if(!hiddenLayers.has("VIA") && (cam.s>=1.8 || activeNet) && rt.vias?.length) {
      const vg=el("g",{"data-routing-layer":"vias","pointer-events":"none"},svg);
      for(const v of rt.vias) {
        const [vtype,net,vx,vy,vszRaw]=v;
        const vsz=Number.isFinite(vszRaw)?vszRaw:(vtype==="VIA56"?0.36:0.26);
        const isHit=activeNet===net;
        if(activeNet && !isHit && cam.s<2.8)continue;
        const [sx,sy]=screen(vx,vy);
        if(sx<-4 || sy<-4 || sx>vw+4 || sy>vh+4)continue;
        const s=Math.max(2.0,vsz*cam.s);
        el("rect",{x:sx-s/2,y:sy-s/2,width:s,height:s,fill:isHit?"#fff8b8":"#ffffff",
          "fill-opacity":activeNet?(isHit?0.98:0.14):0.88,stroke:"#0f172a","stroke-width":0.5},vg);
      }
    }
    if(!hiddenLayers.has("PORT") && rt.ports?.length && cam.s>=0.9) {
      const pg=el("g",{"data-routing-layer":"ports"},svg);
      const b=bounds(), midX=b.x+b.w/2, midY=b.y+b.h/2;
      const placed=[];
      const overlaps=(box)=>placed.some(p=>box[0]<p[2] && box[2]>p[0] && box[1]<p[3] && box[3]>p[1]);
      const orderedPorts=[...rt.ports].sort((a,c)=>a.y-c.y || a.x-c.x);
      for(const p of orderedPorts) {
        const [sx,sy]=screen(p.x,p.y);
        if(sx<-20 || sy<-20 || sx>vw+20 || sy>vh+20)continue;
        const isHit=activeNet===p.net, dim=activeNet && !isHit;
        const g=el("g",{"data-route-net":p.net,"data-port":p.name},pg);
        el("title",{},g,tr("portTooltip",{name:p.name,layer:p.layer,net:p.net}));
        el("circle",{cx:sx,cy:sy,r:isHit?4.5:2.8,fill:isHit?"#fff3a1":"#74fff2","fill-opacity":dim?0.18:0.95,stroke:"#0f1c24","stroke-width":0.9},g);
        if(cam.s>=1.3 || isHit) {
          const isTop=p.y<midY;
          const isLeft=p.x<=midX;
          const tw=Math.max(18,p.name.length*6.4+6), th=12;
          const dirY=isTop?-1:1;
          const cands=[
            [isLeft?sx-4:sx+4, sy+dirY*10, isLeft?"end":"start"],
            [isLeft?sx+4:sx-4, sy+dirY*10, isLeft?"start":"end"],
            [sx, sy+dirY*22, "middle"],
            [isLeft?sx-6:sx+6, sy+dirY*22, isLeft?"end":"start"],
            [sx, sy+dirY*34, "middle"],
            [isLeft?sx-8:sx+8, sy+dirY*34, isLeft?"end":"start"]
          ];
          let chosenPos=cands[0];
          for(const cand of cands) {
            const [lx,ly,anc]=cand;
            const bx0=anc==="end"?lx-tw:anc==="middle"?lx-tw/2:lx;
            const box=[bx0-2,ly-th+2,bx0+tw+2,ly+3];
            if(!overlaps(box)){chosenPos=cand;placed.push(box);break;}
          }
          const [lx,ly,anc]=chosenPos;
          if(Math.hypot(lx-sx,ly-sy)>14) {
            el("line",{x1:sx,y1:sy,x2:lx,y2:ly+(isTop?2:-8),stroke:"#74fff2","stroke-opacity":dim?0.12:0.45,"stroke-width":0.8,"pointer-events":"none"},g);
          }
          el("text",{x:lx,y:ly,"text-anchor":anc,fill:isHit?"#fff3a1":"#d9f7f2","fill-opacity":dim?0.2:0.95,
            "font-size":10,"font-weight":600,"paint-order":"stroke",stroke:"#0f1c24","stroke-width":2.5},g,p.name);
        }
      }
    }
  }
  const $=id=>document.getElementById(id), svg=$("svg");
  // Firefox (Bugzilla #874811, esp. Linux ESR) returns 0 for svg.clientWidth/clientHeight;
  // always measure via getBoundingClientRect with parent container fallback.
  function svgSize() {
    const r=svg.getBoundingClientRect();
    const pw=svg.parentElement ? svg.parentElement.clientWidth : 0;
    const ph=svg.parentElement ? svg.parentElement.clientHeight : 0;
    return [r.width || pw || 640, r.height || ph || 360];
  }
  document.title=root.id+" · Virtuoso Floorplan";
  $("project").append(data.top.split("/")[0]+" ",html("span","","/")," "+root.id);
  const fmt=(v,n=1)=>Number(v).toLocaleString("en-US",{maximumFractionDigits:n});
  const dims=(w,h)=>fmt(w,2)+" × "+fmt(h,2)+" µm";
  const areaText=a=>a>=1e6 ? fmt(a/1e6,3)+" mm²" : fmt(a,1)+" µm²";
  const theme=n=>[I?I.kindLabel(n.kind):F.kinds[n.kind][0], F.kinds[n.kind][1]];
  function planFingerprint(plan) {
    if(!plan || !plan.masters || !Object.keys(plan.masters).length) return "";
    if(typeof plan.planHash==="string" && plan.planHash.trim()) return plan.planHash.trim();
    let h=2166136261>>>0;
    for(const m of Object.keys(plan.masters).sort()) {
      const slots=plan.masters[m] || {};
      const chunk=m+"="+Object.keys(slots).sort().map(id=>id+":"+(slots[id]||[]).join(",")).join(";");
      for(let i=0;i<chunk.length;i++){h^=chunk.charCodeAt(i);h=Math.imul(h,16777619)>>>0;}
    }
    return h.toString(16).padStart(8,"0");
  }
  const editionTag=physicalPlan?.edition || review.edition || "1";
  const planHashTag=planFingerprint(physicalPlan);
  const key="virtuoso-floorplan:layout:"+data.revision+(physicalPlan?":"+editionTag+(planHashTag?":"+planHashTag:""):"");
  const expanded=new Set([root.path]);
  let current=root, selected=root, cam=null, drag=null, history=[], message="";
  const guidance=$("guidance"), drafts=new Map();
  const draftKey=path=>"virtuoso-floorplan:guidance:"+data.revision+":"+path;
  function readDraft(path) {
    if(!drafts.has(path)) {
      let value="";
      try {value=sessionStorage.getItem(draftKey(path)) || "";} catch {}
      drafts.set(path,value);
    }
    return drafts.get(path);
  }
  function writeDraft(path,value) {
    drafts.set(path,value);
    try {
      if(value)sessionStorage.setItem(draftKey(path),value);
      else sessionStorage.removeItem(draftKey(path));
    } catch { /* The draft remains available in this tab. */ }
  }
  guidance.value=readDraft(current.path);
  guidance.oninput=()=>writeDraft(current.path,guidance.value);
  function finishGuidance(snap) {
    if(!snap.userGuidance || readDraft(snap.layer)!==snap.userGuidance)return;
    writeDraft(snap.layer,"");
    if(current.path===snap.layer)guidance.value="";
  }
  const deviceRole=n=>PlacementReview.classifyDummy(n.kind,n.spec.deviceNets || n.spec.nets);
  const roleText=r=>r.label+" · "+r.reason;
  const chosen=new Set();
  let tracedNet=null;
  if(!physicalPlan && base.physical && !model.restore(base.physical))throw Error("Invalid initial placement");
  const positionNodes=[...all.values()].filter(n=>n.parent && !n.parent.hard);
  const opening=new Map(positionNodes.map(n=>[n.path,[n.x,n.y,n.w,n.h]]));
  const positionState=model.state, applyState=model.restore;
  const reports=new WeakMap();
  function report(layer) {
    let cached=reports.get(layer);
    if(cached?.generation!==model.generation) {
      const leaves=P.leaves(layer);
      cached={...P.overlapReport(layer,leaves),leaves,generation:model.generation};
      reports.set(layer,cached);
    }
    return cached;
  }
  function collisionGeometry(layer) {
    return report(layer).leaves.filter(b=>b.branch!==b.node).map(b=>[b.branch.id,b.node.path,b.x,b.y,b.w,b.h]);
  }
  let savedStateKey="savedDraft";
  try {
    const saved=localStorage.getItem(key);
    if(saved && applyState(JSON.parse(saved)))savedStateKey="savedRestored";
  } catch { savedStateKey="savedSession"; }
  $("saved").textContent=tr(savedStateKey);
  function save() {
    try { localStorage.setItem(key,JSON.stringify(positionState())); savedStateKey="savedOk"; }
    catch { savedStateKey="savedNoStorage"; }
    $("saved").textContent=tr(savedStateKey);
  }
  function remember(state) {
    history.push(state); if(history.length>25) history.shift();
    $("undo").disabled=false; save();
  }
  function html(tag,cls,txt) {
    const e=document.createElement(tag);
    if(cls) e.className=cls;
    if(txt!==undefined) e.textContent=txt;
    return e;
  }
  function el(tag,attrs,parent,text) {
    const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    if(text!==undefined) node.textContent=text;
    parent.append(node);return node;
  }
  function chain(n) {const a=[];for(let p=n;p;p=p.parent)a.unshift(p);return a;}
  const lockKey="virtuoso-floorplan:locks:"+data.revision;
  const lockedByMaster=new Map();
  try {
    const rawLocks=JSON.parse(localStorage.getItem(lockKey) || "{}");
    if(rawLocks && typeof rawLocks==="object") {
      for(const [m,arr] of Object.entries(rawLocks)) {
        if(Array.isArray(arr) && arr.length) lockedByMaster.set(m,new Set(arr.map(String)));
      }
    }
  } catch {}
  function saveLocks() {
    const out={};
    for(const [m,set] of lockedByMaster.entries()) {
      if(set.size) out[m]=[...set];
    }
    try { localStorage.setItem(lockKey,JSON.stringify(out)); } catch {}
  }
  function isLocked(n) {
    return Boolean(n && n.parent && lockedByMaster.get(n.parent.master)?.has(n.id));
  }
  function lockedPathsIn(layer) {
    return layer.children.filter(isLocked).map(n=>n.path);
  }
  function updateLockButton() {
    const btn=$("toggleLock");
    if(!btn)return;
    const hasSel=chosen.size>0 && !current.hard;
    btn.disabled=!hasSel;
    const allLocked=hasSel && [...chosen].every(isLocked);
    btn.setAttribute("aria-pressed",String(allLocked));
    btn.textContent=tr(allLocked?"unlockBtn":"lockBtn");
    btn.title=tr("lockTitle");
  }
  function toggleLockSelection() {
    if(drag || current.hard || !chosen.size)return;
    const list=[...chosen];
    const allLocked=list.every(isLocked);
    let set=lockedByMaster.get(current.master);
    if(!set){set=new Set();lockedByMaster.set(current.master,set);}
    if(allLocked) {
      for(const n of list) set.delete(n.id);
      message=tr("lockedMsgUnlocked",{n:list.length});
    } else {
      for(const n of list) set.add(n.id);
      message=tr("lockedMsgLocked",{n:list.length});
    }
    saveLocks();
    tree();details();draw();
  }
  let rulerMode=false, activeRuler=null, hoverSnap=null;
  const rulersByMaster=new Map();
  function currentRulers() {
    let list=rulersByMaster.get(current.master);
    if(!list){list=[];rulersByMaster.set(current.master,list);}
    return list;
  }
  function updateRulerButtons() {
    const rb=$("toggleRuler"), cb=$("clearRulers");
    if(rb) {
      rb.setAttribute("aria-pressed",String(rulerMode));
      rb.textContent=tr(rulerMode?"rulerBtnActive":"rulerBtn");
      rb.title=tr("rulerTitle");
    }
    if(cb) {
      const hasAny=currentRulers().length>0 || Boolean(activeRuler);
      cb.hidden=!hasAny;
      cb.textContent=tr("clearRulers");
      cb.title=tr("clearRulersTitle");
    }
    svg.classList.toggle("ruler-mode",rulerMode);
  }
  function setRulerMode(on) {
    rulerMode=Boolean(on);
    if(!rulerMode){activeRuler=null;hoverSnap=null;}
    updateRulerButtons();
    draw();
  }
  function clearCurrentRulers() {
    rulersByMaster.set(current.master,[]);
    activeRuler=null;
    message=tr("rulerCleared");
    updateRulerButtons();
    draw();
  }
  function formatRulerText(x0,y0,x1,y1) {
    const dx=Math.abs(x1-x0), dy=Math.abs(y1-y0), d=Math.hypot(dx,dy);
    if(dy<0.005) return fmt(dx,3)+" µm";
    if(dx<0.005) return fmt(dy,3)+" µm";
    return fmt(d,3)+" µm (ΔX "+fmt(dx,3)+", ΔY "+fmt(dy,3)+")";
  }
  function snapRulerPoint(sx,sy,freeMode,anchor,orthoMode) {
    let [wx,wy]=worldPoint(sx,sy);
    let orthoAxis=null;
    if(orthoMode && anchor) {
      if(Math.abs(wx-anchor.x)>=Math.abs(wy-anchor.y)){wy=anchor.y;orthoAxis="h";}
      else {wx=anchor.x;orthoAxis="v";}
    }
    if(freeMode || !cam) return {x:wx,y:wy,snappedX:false,snappedY:false,snapped:false};
    const thresh=12/cam.s;
    let bestX=wx, bestDx=thresh, snapX=false;
    let bestY=wy, bestDy=thresh, snapY=false;
    const tryX=(val,ok)=>{const d=Math.abs(wx-val); if(ok && d<=bestDx){bestDx=d;bestX=val;snapX=true;}};
    const tryY=(val,ok)=>{const d=Math.abs(wy-val); if(ok && d<=bestDy){bestDy=d;bestY=val;snapY=true;}};
    const tryBox=(x0,y0,x1,y1)=>{
      const inY=wy>=y0-thresh && wy<=y1+thresh;
      const inX=wx>=x0-thresh && wx<=x1+thresh;
      tryX(x0,inY); tryX(x1,inY);
      tryY(y0,inX); tryY(y1,inX);
    };
    for(const n of current.children) {
      if(n.w<=0 || n.h<=0)continue;
      tryBox(n.x,n.y,n.x+n.w,n.y+n.h);
    }
    const rt=showRouting ? currentRouting() : null;
    if(rt) {
      if(!hiddenLayers.has("GR")) {
        for(const gr of rt.guardRings||[]) {
          if(Array.isArray(gr.outer)) tryBox(gr.outer[0],gr.outer[1],gr.outer[2],gr.outer[3]);
          if(Array.isArray(gr.inner)) tryBox(gr.inner[0],gr.inner[1],gr.inner[2],gr.inner[3]);
        }
      }
      for(const seg of rt.wires||[]) {
        const lyr=seg[0];
        if(hiddenLayers.has(lyr))continue;
        const x0=seg[2], y0=seg[3], x1=seg[4], y1=seg[5], hw=(seg[6]||0)*0.5;
        tryBox(Math.min(x0,x1)-hw,Math.min(y0,y1)-hw,Math.max(x0,x1)+hw,Math.max(y0,y1)+hw);
      }
      if(!hiddenLayers.has("PORT")) {
        for(const p of rt.ports||[]) {
          const d=Math.hypot(wx-p.x,wy-p.y);
          if(d<=thresh) {
            if(Math.abs(wx-p.x)<=bestDx){bestDx=Math.abs(wx-p.x);bestX=p.x;snapX=true;}
            if(Math.abs(wy-p.y)<=bestDy){bestDy=Math.abs(wy-p.y);bestY=p.y;snapY=true;}
          }
        }
      }
    }
    if(orthoAxis==="h"){bestY=anchor.y;snapY=false;}
    else if(orthoAxis==="v"){bestX=anchor.x;snapX=false;}
    return {x:bestX,y:bestY,snappedX:snapX,snappedY:snapY,snapped:snapX||snapY};
  }
  function paintRulers() {
    const old=svg.querySelector('[data-ruler-layer="true"]');
    if(old && old.parentNode) old.parentNode.removeChild(old);
    if(!cam)return;
    const list=currentRulers();
    if(!list.length && !activeRuler && !(rulerMode && hoverSnap))return;
    const rg=el("g",{"data-ruler-layer":"true","pointer-events":"none"},svg);
    const drawOne=(r,isPreview)=>{
      const [sx0,sy0]=screen(r.x0,r.y0), [sx1,sy1]=screen(r.x1,r.y1);
      const dx=Math.abs(r.x1-r.x0), dy=Math.abs(r.y1-r.y0);
      const col=isPreview?"#74fff2":"#ffe066";
      const g=el("g",{"data-ruler-item":isPreview?"preview":"saved"},rg);
      if(dx>0.005 && dy>0.005) {
        el("path",{d:`M ${sx0} ${sy0} L ${sx1} ${sy0} L ${sx1} ${sy1}`,fill:"none",stroke:col,"stroke-width":1,"stroke-dasharray":"3 3","stroke-opacity":0.6},g);
      }
      el("line",{x1:sx0,y1:sy0,x2:sx1,y2:sy1,stroke:col,"stroke-width":isPreview?1.5:1.7},g);
      const sdx=sx1-sx0, sdy=sy1-sy0, slen=Math.hypot(sdx,sdy);
      if(slen>1) {
        const nx=-sdy/slen*5.5, ny=sdx/slen*5.5;
        el("line",{x1:sx0-nx,y1:sy0-ny,x2:sx0+nx,y2:sy0+ny,stroke:col,"stroke-width":1.6},g);
        el("line",{x1:sx1-nx,y1:sy1-ny,x2:sx1+nx,y2:sy1+ny,stroke:col,"stroke-width":1.6},g);
      } else {
        el("circle",{cx:sx0,cy:sy0,r:3,fill:col},g);
      }
      const [vw]=svgSize();
      const txt=formatRulerText(r.x0,r.y0,r.x1,r.y1);
      const mx=(sx0+sx1)*0.5, my=(sy0+sy1)*0.5;
      const bw=Math.max(54,txt.length*6.6+12), bh=18;
      const lx=Math.max(bw*0.5+4,Math.min(vw-bw*0.5-4,mx));
      const ly=my-14<12 ? my+16 : my-14;
      el("rect",{x:lx-bw*0.5,y:ly-bh*0.5,width:bw,height:bh,rx:4,fill:"#0f1c24","fill-opacity":0.92,stroke:col,"stroke-width":1},g);
      el("text",{x:lx,y:ly+4,"text-anchor":"middle",fill:col,"font-size":11,"font-weight":650,"font-family":"Consolas,monospace"},g,txt);
    };
    for(const r of list) drawOne(r,false);
    if(activeRuler) drawOne(activeRuler,true);
    if(rulerMode && hoverSnap) {
      const [hx,hy]=screen(hoverSnap.x,hoverSnap.y);
      const sc=hoverSnap.snapped?"#74fff2":"#ffe066";
      const hg=el("g",{"data-ruler-snap":String(hoverSnap.snapped)},rg);
      el("line",{x1:hx-8,y1:hy,x2:hx+8,y2:hy,stroke:sc,"stroke-width":1.2},hg);
      el("line",{x1:hx,y1:hy-8,x2:hx,y2:hy+8,stroke:sc,"stroke-width":1.2},hg);
      if(hoverSnap.snapped) {
        el("rect",{x:hx-4,y:hy-4,width:8,height:8,fill:"none",stroke:sc,"stroke-width":1.5,transform:`rotate(45 ${hx} ${hy})`},hg);
      }
    }
  }
  function go(n) {
    tracedNet=null;
    activeRuler=null; hoverSnap=null;
    current=n.children.length ? n : n.parent || n; selected=n; message="";
    guidance.value=readDraft(current.path);
    chosen.clear();
    if(n!==current && n.w && n.h)chosen.add(n);
    chain(current).forEach(p=>expanded.add(p.path));
    cam=null; render();
    const active=$("tree").querySelector(".active");
    if(active && !$("find").value) active.scrollIntoView({block:"nearest"});
  }
  function tree() {
    const tree=$("tree"), frag=document.createDocumentFragment();
    const query=$("find").value.toLowerCase().trim();
    function row(n,level,searching=false) {
      const r=html("div","branch"+(n===selected || chosen.has(n)?" active":""));
      if(n.parent===current && tracedNet && hasOwn(tracedNet.pins,P.owner(n)))r.classList.add("net-member");
      r.style.setProperty("--level",Math.min(level,9)); r.style.setProperty("--swatch",theme(n)[1]);
      const toggle=html("button","twist",n.children.length?(expanded.has(n.path)?"▾":"▸"):"");
      toggle.disabled=!n.children.length || searching;
      toggle.setAttribute("aria-label",tr("treeExpandAria",{path:n.path}));
      toggle.onclick=()=>{if(expanded.has(n.path)) expanded.delete(n.path);else expanded.add(n.path);treeRender();};
      const button=html("button","node");button.title=n.path+" · "+n.master;
      const role=deviceRole(n);
      if(role)button.title+=" · "+roleText(role);
      const ns=html("span","names");ns.append(html("span","mainname",n.parent?n.id+"  "+F.short(n.master):n.id));
      if(searching) ns.append(html("span","subname",n.path));
      button.append(html("span","swatch"),ns);
      button.onclick=ev=>{
        if(searching)$("find").value="";
        if(ev.ctrlKey && n.parent && n.w && n.h) {
          if(n.parent!==current)go(n.parent);
          toggleSelection(n);tree();details();draw();
        } else go(n);
      };
      r.append(toggle,button);frag.append(r);
    }
    if(query) {
      const matches=[...all.values()].filter(n=>(n.path+" "+n.master).toLowerCase().includes(query));
      matches.slice(0,120).forEach(n=>row(n,0,true));
      if(!matches.length || matches.length>120) frag.append(html("p","tree-note",matches.length?tr("treeTooMany"):tr("treeNoMatch")));
    } else {
      function walk(n,level) {
        row(n,level);
        if(!expanded.has(n.path))return;
        const groups=new Map();
        for(const child of n.children) {
          const id=P.owner(child);
          if(!groups.has(id))groups.set(id,[]);
          groups.get(id).push(child);
        }
        for(const id of [...groups.keys()].sort((a,b)=>a.localeCompare(b,"en",{numeric:true}))) {
          const members=groups.get(id);
          if(members.length===1){walk(members[0],level+1);continue;}
          const path=n.path+"/"+id, r=html("div","branch"+(members.some(c=>chosen.has(c))?" active":""));
          r.style.setProperty("--level",Math.min(level+1,9));
          const toggle=html("button","twist",expanded.has(path)?"▾":"▸");
          toggle.setAttribute("aria-label",tr("treeExpandAria",{path}));
          toggle.onclick=()=>{if(expanded.has(path))expanded.delete(path);else expanded.add(path);treeRender();};
          const unitLbl=P.isMos(members[0])?tr("treeFingers"):tr("treeUnits");
          const select=html("button","node",id+" · "+members.length+unitLbl);
          select.title=path;select.onclick=ev=>{if(current!==n)go(n);selectMembers(members,ev.ctrlKey);};
          r.append(toggle,select);frag.append(r);
          if(expanded.has(path))members.forEach(c=>row(c,level+2));
        }
      }
      walk(root,0);
    }
    clearNode(tree);tree.appendChild(frag);
  }
  const treeRender=tree;
  function poseName(n) {
    return (n.orientation>=4?tr("poseFlip"):"")+tr("poseRot",{deg:n.orientation%4*90});
  }
  function details() {
    const n=selected, cell=F.short(n.master);
    $("inspectName").textContent=n.parent?n.id+" · "+cell:cell;
    $("inspectLib").textContent=n.master.split("/")[0];
    const facts=$("facts");clearNode(facts);
    const attr=s=>facts.append(html("p","",s));
    const hasLocked=[...chosen].some(isLocked);
    const editable=chosen.size>0 && !current.hard && !hasLocked;
    for(const id of ["rotate","flipX","flipY"])$(id).disabled=!editable;
    updateLockButton();
    $("inspectType").textContent=tracedNet?tr("inspectNet"):tr("inspectInstance");
    if(tracedNet) {
      const entries=Object.entries(tracedNet.pins).sort(([a],[b])=>a.localeCompare(b,"en",{numeric:true}));
      $("inspectName").textContent=tracedNet.name;
      $("inspectLib").textContent=current.path;
      attr(tr("connectedCount",{n:entries.length}));
      const pins=html("div","net-pins");
      for(const [id,ports] of entries) {
        const button=html("button","",id+" · "+ports.join(" / "));
        button.onclick=()=>{selectMembers(current.children.filter(n=>P.owner(n)===id),false);schematic.locate();};
        pins.append(button);
      }
      facts.append(pins);$("enter").hidden=true;return;
    }
    if(chosen.size>1) {
      $("inspectName").textContent=tr("multiSelected",{n:chosen.size});
      $("inspectLib").textContent=current.path;
      attr([...chosen].map(v=>v.id).join(" · "));
      const roles=new Set([...chosen].map(v=>{const role=deviceRole(v);return role && roleText(role);}));
      if(roles.size===1 && !roles.has(null))attr([...roles][0]);
      if([...chosen].every(v=>v.spec.owner && P.isMos(v))) {
        const axes=new Set([...chosen].map(v=>P.channelAxes(v).widthAxis));
        attr(axes.size===1?axisText(n):tr("mixedAxes"));
      }
      attr(tr("groupTransformNote"));
      const expandableChosen=[...chosen].filter(v=>v.children.length>0);
      if(expandableChosen.length>1 && new Set(expandableChosen.map(v=>v.master)).size===1) {
        attr(tr("arrayEnterHint"));
      }
      $("enter").hidden=true;return;
    }
    attr(theme(n)[0]+" · "+(n.hard?tr("srcHard"):n.children.length?tr("srcSub"):n.kind==="probe"?tr("srcProbe"):tr("srcEst"))+" · "+dims(n.w,n.h));
    if(isLocked(n)) attr(tr("lockedBadge"));
    if(n.parent)attr(tr("currentPose",{pose:poseName(n)}));
    const role=deviceRole(n);
    if(role)attr(roleText(role));
    if(n.spec.note) attr(n.spec.note);
    if(n.spec.stop && ["missing_library","missing_cell","missing_schematic_view","open_failed"].includes(n.spec.stop.reason)) {
      const st=n.spec.stop;
      const msg=st.reason==="missing_library"?tr("stopMissingLib",{lib:st.lib}):
        st.reason==="missing_cell"?tr("stopMissingCell",{lib:st.lib,cell:st.cell}):
        st.reason==="missing_schematic_view"?tr("stopMissingSch",{views:(st.availViews&&st.availViews.length?st.availViews.join(", "):"none")}):
        tr("stopOpenFailed");
      attr(tr("stopReasonPrefix")+msg);
    }
    if(n.spec.busWarnings && n.spec.busWarnings.length) {
      attr(tr("busWarnSummary",{items:n.spec.busWarnings.map(w=>w.port+"="+w.expr+" ("+w.reason+")").join("; ")}));
    }
    if(n.spec.owner && P.isMos(n))attr(axisText(n));
    if(n.def?.layout) {
      const [w,h,source]=n.def.layout;
      attr(tr("existingLayout",{source,dims:dims(w,h),ref:n.hard?"":tr("sizeRefSuffix")}));
    } else if(n.children.length) attr(tr("directInstPins",{insts:n.children.length,pins:n.def?.pins.length||0}));
    const pins=Object.entries(n.spec.nets||{});
    if(pins.length && !n.children.length) attr(pins.slice(0,6).map(([pin,net])=>pin+"="+net).join("  ·  "));
    $("enter").hidden=n===current || !n.children.length;
    $("enter").onclick=()=>go(n);
  }
  function axisText(n) {
    const {widthAxis,lengthAxis}=P.channelAxes(n);
    const direction={x:tr("dirX"),y:tr("dirY")};
    return tr("axisInfo",{wDir:direction[widthAxis],lDir:direction[lengthAxis]});
  }
  function info() {
    const n=current;
    $("cellName").textContent=F.short(n.master);$("cellName").title=n.master;
    $("sizeLabel").textContent=n.hard?tr("metricBoxStd"):tr("metricBoxPlan");
    const local=model.localBox(n);
    $("size").textContent=dims(local.w,local.h);$("area").textContent=areaText(local.w*local.h);
    $("count").textContent=n.children.length;
    requestStatus();
    const count=model.uses(n).length;
    $("drawingTitle").textContent=n.hard?tr("drawingTitleHard"):
      count>1?tr("drawingTitleShared",{n:count}):tr("drawingTitleDefault");
    const crumb=$("crumb");clearNode(crumb);
    chain(n).forEach((p,i)=>{if(i) crumb.append(html("span","","/"));const b=html("button","",p.id);b.onclick=()=>go(p);crumb.append(b);});
    details();
  }
  function bounds() {
    if(current.hard) return F.bbox(current.children);
    return model.localBox(current);
  }
  function fit() {
    let b=bounds();
    const rt=showRouting ? currentRouting() : null;
    if(rt) {
      let x0=b.x, y0=b.y, x1=b.x+b.w, y1=b.y+b.h;
      for(const gr of rt.guardRings||[]) {
        if(!Array.isArray(gr?.outer))continue;
        x0=Math.min(x0,gr.outer[0]); y0=Math.min(y0,gr.outer[1]);
        x1=Math.max(x1,gr.outer[2]); y1=Math.max(y1,gr.outer[3]);
      }
      for(const p of rt.ports||[]) {
        if(!Number.isFinite(p?.x) || !Number.isFinite(p?.y))continue;
        x0=Math.min(x0,p.x-0.6); y0=Math.min(y0,p.y-0.6);
        x1=Math.max(x1,p.x+0.6); y1=Math.max(y1,p.y+0.6);
      }
      b={x:x0,y:y0,w:x1-x0,h:y1-y0};
    }
    const [w,h]=svgSize();
    const scale=Math.min((w-Math.min(86,w*.16))/Math.max(1,b.w),(h-Math.min(66,h*.20))/Math.max(1,b.h));
    cam={s:Math.max(.0001,scale),cx:b.x+b.w/2,cy:b.y+b.h/2};
  }
  function locateLayout() {
    if(!chosen.size)return;
    const b=F.bbox([...chosen]),[w,h]=svgSize();
    cam={s:Math.min(800,w/(Math.max(1,b.w)*1.8),h/(Math.max(1,b.h)*1.8)),cx:b.x+b.w/2,cy:b.y+b.h/2};
    draw();
  }
  $("layoutLocate").onclick=locateLayout;
  function screen(x,y) {const [vw,vh]=svgSize();return [(x-cam.cx)*cam.s+vw/2,(y-cam.cy)*cam.s+vh/2];}
  function point(evt) {const r=svg.getBoundingClientRect();return [evt.clientX-r.left,evt.clientY-r.top];}
  function zoom(factor,center) {
    if(!cam) fit();
    const [vw,vh]=svgSize();
    const before=cam.s, next=Math.max(.006,Math.min(800,cam.s*factor));
    const [dx,dy]=center||[vw/2,vh/2];
    cam.cx+=(dx-vw/2)*(1/before-1/next);cam.cy+=(dy-vh/2)*(1/before-1/next);
    cam.s=next;draw();
  }
  function displayName(n) {
    return n.children.length?F.short(n.master):n.id;
  }
  function paintBlock(n,hit) {
    const [vw,vh]=svgSize();
    const [x,y]=screen(n.x,n.y), w=n.w*cam.s,h=n.h*cam.s;
    if(w<=0 || h<=0 || x+w<0 || y+h<0 || x>vw || y>vh)return;
    const linked=tracedNet && hasOwn(tracedNet.pins,P.owner(n));
    const pair=current.def?.matchPairs?.find(ids=>ids.includes(P.owner(n)));
    const side=pair?.indexOf(P.owner(n));
    const locked=isLocked(n);
    const marqueeActive=drag && drag.kind==="marquee" && drag.changed;
    const color=hit?"#ff596d":linked?"#ffd477":pair?(side===0?"#78d8d1":"#dfb0e9"):theme(n)[1];
    const active=marqueeActive?(drag.hits.has(n) || (drag.additive && chosen.has(n))):(chosen.has(n) || selected===n);
    const g=el("g",{"data-block":n.path,"data-owner":P.owner(n),"data-selected":String(active),"aria-label":n.id+" "+F.short(n.master)},svg);
    const role=deviceRole(n);
    if(role)g.setAttribute("data-device-role",role.status);
    if(hit)g.setAttribute("data-overlap","true");
    if(linked)g.setAttribute("data-connected","true");
    if(locked)g.setAttribute("data-locked","true");
    el("title",{},g,n.id+" · "+F.short(n.master)+" · "+dims(n.w,n.h)+(locked?" · LOCKED":"")+(role?" · "+roleText(role):"")+(hit?" · 与同层实例重叠":""));
    el("rect",{x,y,width:w,height:h,fill:"#1c303b"},g);
    el("rect",{x,y,width:w,height:h,fill:color,"fill-opacity":hit ? 0.34 : active ? 0.31 : 0.18,
      stroke:active && !hit?"#74fff2":locked && !hit?"#f5b942":color,"stroke-width":hit?2.5:locked||active||linked?2:1,
      "stroke-dasharray":hit && active?"6 2":!hit && !active && !linked && role && role.status!=="capacitive"?"3 2":"none"},g);
    if(w>96 && h>64 && n.children.length && !n.hard) {
      for(const c of n.children) {
        if(c.w===0)continue;
        const b=model.preview(n,c),cw=b.w*cam.s,ch=b.h*cam.s;
        if(cw<1||ch<1)continue;
        el("rect",{x:x+b.x*cam.s,y:y+b.y*cam.s,width:cw,height:ch,fill:color,"fill-opacity":".045",stroke:color,"stroke-opacity":".28","stroke-width":.8,"pointer-events":"none"},g);
      }
    }
    if(w>=9 && h>=9) {
      const len=Math.min(9,w*.23,h*.23);
      const turn=n.orientation%4;
      const mx=n.orientation>=4?-1:1;
      const ux=[1,0,-1,0][turn]*mx, uy=[0,1,0,-1][turn]*mx;
      const vx=[0,-1,0,1][turn], vy=[1,0,-1,0][turn];
      const px=x+(ux+vx>0?2:w-2), py=y+(uy+vy>0?2:h-2);
      el("path",{d:"M "+(px+ux*len)+" "+(py+uy*len)+" L "+px+" "+py+" l "+vx*len*.55+" "+vy*len*.55,
        fill:"none",stroke:active?"#fff":color,"stroke-width":1.8,"pointer-events":"none"},g);
    }
    if(w>32 && h>14) {
      const large=w>130 && h>65;
      const label=pair && w<100?(side===0?"A":"B"):large?displayName(n):n.id, px=large?Math.min(21,Math.max(13,w/12)):11;
      const maxLen=Math.max(1,Math.floor((w-9)/(px*.64)));
      const visible=label.length>maxLen?label.slice(0,Math.max(1,maxLen-1))+"…":label;
      const attrs={fill:"#eff8f4","font-size":px,"font-weight":600,"paint-order":"stroke",stroke:"#233a42","stroke-width":3,"stroke-linejoin":"round"};
      el("text",{...attrs,x:x+(large?12:4),y:y+(large?25:Math.min(15,h-1))},g,visible);
      if(large) el("text",{x:x+12,y:y+44,fill:"#d4e7e3","font-size":12,"paint-order":"stroke",stroke:"#233a42","stroke-width":2.5},g,n.id+"  ·  "+(role?role.label:n.kind==="analog"?F.short(n.master):theme(n)[0]));
    }
    if(locked && Math.max(w,h)>=6) {
      const sc=Math.max(0.65,Math.min(1,Math.min(w,h)/18));
      const bw=12*sc, bh=13*sc;
      const lx=x+w-bw-1.5, ly=h>=bh+3 ? y+1.5 : y-bh*0.5;
      const lg=el("g",{"pointer-events":"none","data-lock-icon":"true",transform:`translate(${lx} ${ly}) scale(${sc})`},g);
      el("rect",{x:0,y:0,width:12,height:13,rx:2.5,fill:"#0f1c24","fill-opacity":0.85,stroke:"#f5b942","stroke-width":0.9},lg);
      el("path",{d:"M 3.5 6.2 V 4.3 a 2.5 2.5 0 0 1 5 0 V 6.2",fill:"none",stroke:"#f5b942","stroke-width":1.35},lg);
      el("rect",{x:2.5,y:6,width:7,height:5.2,rx:1,fill:"#f5b942"},lg);
    }
  }
  function draw() {
    schematic.sync(current,chosen,selected,tracedNet);
    $("layoutLocate").disabled=!chosen.size;
    if(!cam)fit();
    clearNode(svg);
    const b=bounds(), [x,y]=screen(b.x,b.y), w=b.w*cam.s,h=b.h*cam.s;
    el("rect",{x,y,width:w,height:h,fill:"#1d333f","fill-opacity":.35,stroke:"#acc5c7","stroke-dasharray":"4 4","stroke-width":1},svg);
    if(!current.hard) {
      el("text",{x,y:y-7,fill:"#a0bbbb","font-size":11},svg,fmt(b.w,1)+" µm");
      const unit=10**Math.floor(Math.log10(85/cam.s));
      const step=lastItem([1,2,5,10].filter(v=>v*unit*cam.s<=100))||1;
      $("ruler").style.width=step*unit*cam.s+"px";$("ruler").textContent=fmt(step*unit,3)+" µm";
    }
    $("ruler").hidden=current.hard;
    const {nodes:hits,pairs}=report(current);
    const rt=showRouting ? currentRouting() : null;
    if(rt) paintGuardRings(rt);
    const nodes=current.children.filter(n=>n!==selected);
    if(current.children.includes(selected)) nodes.push(selected);
    nodes.forEach(n=>paintBlock(n,hits.has(n)));
    if(rt) paintRoutingOverlay(rt);
    updateRoutingUI();
    updateRulerButtons();
    for(const pair of pairs) {
      const [px,py]=screen(pair.x,pair.y);
      el("rect",{x:px,y:py,width:pair.w*cam.s,height:pair.h*cam.s,fill:"#ff596d","fill-opacity":.22,
        stroke:"#ff9aa6","stroke-width":1,"stroke-dasharray":"3 3","pointer-events":"none"},svg);
    }
    paintRulers();
    paintMarquee();
    $("overlapWarning").hidden=!pairs.length;
    let ancestor=current.parent;
    while(ancestor && !report(ancestor).pairs.length)ancestor=ancestor.parent;
    const examples=pairs.slice(0,3).map(p=>p.a.slice(current.path.length+1)+" ↔ "+p.b.slice(current.path.length+1));
    const sep=I && I.lang()==="en"?", ":"、";
    $("alert").textContent=[
      pairs.length?tr("overlapPairsText",{n:pairs.length,examples:examples.join(sep),more:pairs.length>examples.length?tr("overlapMore"):""}):"",
      ancestor?tr("ancestorOverlap",{path:ancestor.path}):""
    ].filter(Boolean).join(" ｜ ");
    const routedCount=Object.keys(routingPlan?.masters||{}).length;
    $("hint").textContent=message || (
      rulerMode ? tr("hintRulerMode") :
      showRouting && !rt ? tr("hintNoRouting",{n:routedCount}) :
      showRouting && rt ? tr("hintRoutingOn") :
      current.hard?tr("hintHard"):tr("hintDefault")
    );
  }
  function render(){tree();info();draw();}
  function only(n) {
    tracedNet=null;
    chosen.clear();if(n && n.w && n.h)chosen.add(n);
    selected=n||current;
  }
  function toggleSelection(n) {
    tracedNet=null;
    if(chosen.has(n))chosen.delete(n);else chosen.add(n);
    selected=chosen.has(n)?n:(lastItem([...chosen])||current);
  }
  function selectMembers(nodes,additive) {
    tracedNet=null;
    const remove=additive && nodes.every(n=>chosen.has(n));
    if(!additive)chosen.clear();
    for(const n of nodes) {
      if(remove)chosen.delete(n);
      else if(n.w && n.h)chosen.add(n);
    }
    selected=(!remove && lastItem(nodes)) || lastItem([...chosen]) || current;
    lastClick=null;message="";tree();details();draw();
  }
  let activeArrayPicker=null, arrayModalOpenedAt=0;
  function closeArrayModal() {
    const m=$("arrayModal");
    if(m)m.hidden=true;
    activeArrayPicker=null;
  }
  function renderArrayModal() {
    if(!activeArrayPicker)return;
    const {symbolName,members}=activeArrayPicker;
    const first=members[0];
    const uses=model.uses(first).length;
    $("arrayModalTitle").textContent=tr("arrayModalTitle",{name:symbolName});
    $("arrayModalMeta").textContent=tr("arrayModalMeta",{master:first.master,n:members.length,uses});
    $("arrayModalDesc").textContent=tr("arrayModalDesc",{uses});
    $("arrayClose").textContent=tr("rulesClose");
    $("arrayCloseTop").setAttribute("aria-label",tr("rulesClose"));
    const list=$("arrayMemberList");
    clearNode(list);
    let activeBtn=null;
    for(const mem of members) {
      const btn=html("button","array-item");
      btn.type="button";
      btn.setAttribute("data-array-member",mem.path);
      if(selected===mem) { btn.classList.add("active"); activeBtn=btn; }
      const head=html("div","array-item-head");
      head.append(html("strong","",mem.id));
      head.append(html("span","array-item-path",mem.path));
      btn.append(head);
      const netEntries=Object.entries(mem.spec.nets||{});
      if(netEntries.length) {
        const netSummary=netEntries.slice(0,8).map(([p,v])=>p+"="+v).join(" · ")+(netEntries.length>8?" …":"");
        btn.append(html("div","array-item-nets",netSummary));
      }
      if(mem.spec.busWarnings && mem.spec.busWarnings.length) {
        btn.append(html("span","array-item-warn",tr("arrayBusWarnTag")+" · "+mem.spec.busWarnings.map(w=>w.port+"="+w.expr).join(", ")));
      }
      btn.onclick=()=>{closeArrayModal();go(mem);};
      list.append(btn);
    }
    if(activeBtn) {
      try { activeBtn.scrollIntoView({block:"nearest"}); } catch {}
    }
  }
  function openArrayModal(symbolName,members) {
    if(!members || !members.length)return;
    activeArrayPicker={symbolName,members};
    arrayModalOpenedAt=performance.now();
    renderArrayModal();
    const m=$("arrayModal");
    if(m)m.hidden=false;
  }
  const schematic=SchematicView({
    svg:$("schSvg"),atlas:globalThis.SCHEMATICS,revision:data.revision,onEnter:go,
    onPickMember:openArrayModal,
    onTrace:net=>{
      chosen.clear();selected=current;tracedNet=net;lastClick=null;message="";tree();details();draw();
    },
    onPick:selectMembers
  });
  function isModalOpen() {
    return Boolean(($("rulesModal") && !$("rulesModal").hidden) || ($("arrayModal") && !$("arrayModal").hidden));
  }
  function isTypingTarget(target) {
    return Boolean(target && target.closest && target.closest("input,textarea,select,[contenteditable=true]"));
  }
  function performUndo() {
    if(!history.length)return;
    applyState(history.pop());
    $("undo").disabled=!history.length;
    message=tr("undoneMsg");
    save();cam=null;render();
  }
  function transform(op) {
    if(drag || current.hard || !chosen.size)return;
    if([...chosen].some(isLocked)) {
      message=tr("lockedNoDrag");
      draw();
      return;
    }
    const before=positionState();
    model.transformGroup([...chosen],op);
    remember(before);message="";render();
  }
  $("rotate").onclick=()=>transform("clockwise");
  $("flipX").onclick=()=>transform("horizontal");
  $("flipY").onclick=()=>transform("vertical");
  if($("toggleLock"))$("toggleLock").onclick=toggleLockSelection;
  if($("toggleRuler"))$("toggleRuler").onclick=()=>setRulerMode(!rulerMode);
  if($("clearRulers"))$("clearRulers").onclick=clearCurrentRulers;
  document.addEventListener("keydown",ev=>{
    if(ev.defaultPrevented || isModalOpen() || isTypingTarget(ev.target))return;
    const k=ev.key.toLowerCase();
    // Escape during marquee box-selection: cancel cleanly without changing selection
    if(ev.key==="Escape" && drag && drag.kind==="marquee") {
      ev.preventDefault();
      finish({pointerId:drag.pid},true);
      return;
    }
    // Escape in ruler mode: cancel active ruler first, then exit ruler mode
    if(ev.key==="Escape" && rulerMode) {
      ev.preventDefault();
      if(activeRuler){activeRuler=null;paintRulers();updateRulerButtons();}
      else setRulerMode(false);
      return;
    }
    // Shift+K: Virtuoso-style clear all rulers in current layer
    if(k==="k" && ev.shiftKey && !ev.ctrlKey && !ev.altKey && !ev.metaKey) {
      ev.preventDefault();
      if(!ev.repeat) clearCurrentRulers();
      return;
    }
    // K: Virtuoso-style toggle interactive ruler mode
    if(k==="k" && !ev.ctrlKey && !ev.shiftKey && !ev.altKey && !ev.metaKey) {
      ev.preventDefault();
      if(!ev.repeat) setRulerMode(!rulerMode);
      return;
    }
    // L: Lock / unlock selected blocks (hard protection from manual & AI moves)
    if(k==="l" && !ev.ctrlKey && !ev.shiftKey && !ev.altKey && !ev.metaKey && chosen.size && !current.hard) {
      ev.preventDefault();
      if(!ev.repeat) toggleLockSelection();
      return;
    }
    // Ctrl+E: Virtuoso-style return up one hierarchy level
    if(k==="e" && ev.ctrlKey && !ev.shiftKey && !ev.altKey && !ev.metaKey) {
      ev.preventDefault();
      if(!ev.repeat && current.parent) go(current.parent);
      return;
    }
    // u: Virtuoso-style undo last placement edit
    if(k==="u" && !ev.ctrlKey && !ev.shiftKey && !ev.altKey && !ev.metaKey) {
      ev.preventDefault();
      if(!ev.repeat) performUndo();
      return;
    }
    // r / Shift+R / Ctrl+R: rotate / mirror selected blocks
    if(k==="r" && !ev.altKey && !ev.metaKey && !(ev.ctrlKey && ev.shiftKey) && chosen.size && !current.hard) {
      ev.preventDefault();
      if(!ev.repeat)transform(ev.ctrlKey?"vertical":ev.shiftKey?"horizontal":"clockwise");
    }
  },true);
  function worldPoint(sx,sy) {
    const [vw,vh]=svgSize();
    return [cam.cx+(sx-vw/2)/cam.s, cam.cy+(sy-vh/2)/cam.s];
  }
  function marqueeHits(sx0,sy0,sx1,sy1) {
    if(!cam)return new Set();
    const [wx0,wy0]=worldPoint(Math.min(sx0,sx1),Math.min(sy0,sy1));
    const [wx1,wy1]=worldPoint(Math.max(sx0,sx1),Math.max(sy0,sy1));
    const hits=new Set();
    for(const n of current.children) {
      if(n.w<=0 || n.h<=0)continue;
      if(n.x<wx1 && n.x+n.w>wx0 && n.y<wy1 && n.y+n.h>wy0) hits.add(n);
    }
    return hits;
  }
  function paintMarquee() {
    if(!drag || drag.kind!=="marquee" || !drag.changed)return;
    const [vw,vh]=svgSize();
    const x=Math.min(drag.x,drag.curX), y=Math.min(drag.y,drag.curY);
    const w=Math.abs(drag.curX-drag.x), h=Math.abs(drag.curY-drag.y);
    if(w<1 && h<1)return;
    const mg=el("g",{"data-marquee-box":"true","pointer-events":"none"},svg);
    el("rect",{x,y,width:w,height:h,fill:"#74fff2","fill-opacity":0.14,stroke:"#74fff2","stroke-width":1.4,"stroke-dasharray":"5 3"},mg);
    const cnt=drag.hits ? drag.hits.size : 0;
    const txt=drag.additive ? tr("marqueeCountAdd",{n:cnt}) : tr("marqueeCount",{n:cnt});
    const bw=Math.max(38,txt.length*7+12), bh=18;
    const bx=Math.max(4,Math.min(vw-bw-4,x+w-bw));
    const by=y+h+4+bh<=vh ? y+h+4 : Math.max(4,y-bh-4);
    el("rect",{x:bx,y:by,width:bw,height:bh,rx:4,fill:"#0f1c24","fill-opacity":0.92,stroke:"#74fff2","stroke-width":1},mg);
    el("text",{x:bx+bw*0.5,y:by+13,"text-anchor":"middle",fill:"#74fff2","font-size":11,"font-weight":650,"font-family":"Consolas,monospace"},mg,txt);
  }
  function stackedBlocksAt(sx,sy) {
    if(!cam)return [];
    const [wx,wy]=worldPoint(sx,sy);
    const hits=[];
    // Stable reverse-child order (independent of current selection) so repeated clicks cycle deterministically
    for(let i=current.children.length-1;i>=0;i--) {
      const n=current.children[i];
      if(n.w>0 && n.h>0 && wx>=n.x && wx<=n.x+n.w && wy>=n.y && wy<=n.y+n.h) hits.push(n);
    }
    return hits;
  }
  svg.addEventListener("contextmenu",ev=>{
    if(rulerMode && activeRuler) {
      ev.preventDefault();
      activeRuler=null;
      paintRulers();
      updateRulerButtons();
    }
  });
  svg.addEventListener("pointerleave",()=>{
    if(rulerMode && hoverSnap && !activeRuler){hoverSnap=null;paintRulers();}
  });
  svg.addEventListener("pointerdown",ev=>{
    if(ev.button!==0 || drag)return;
    const [x,y]=point(ev);
    svg.focus({preventScroll:true});
    if(rulerMode) {
      const anchor=activeRuler?{x:activeRuler.x0,y:activeRuler.y0}:null;
      const snapped=snapRulerPoint(x,y,ev.altKey,anchor,!ev.shiftKey);
      if(!activeRuler) {
        activeRuler={x0:snapped.x,y0:snapped.y,x1:snapped.x,y1:snapped.y};
        hoverSnap=snapped;
        updateRulerButtons();
        paintRulers();
      } else {
        const committed={x0:activeRuler.x0,y0:activeRuler.y0,x1:snapped.x,y1:snapped.y};
        if(Math.hypot(committed.x1-committed.x0,committed.y1-committed.y0)>1e-4) {
          currentRulers().push(committed);
          message=tr("rulerMeasured",{text:formatRulerText(committed.x0,committed.y0,committed.x1,committed.y1)});
        }
        activeRuler=null;
        hoverSnap=snapped;
        updateRulerButtons();
        draw();
      }
      return;
    }
    const routeNet=showRouting ? ev.target.closest("[data-route-net]")?.getAttribute("data-route-net") : null;
    const domNode=all.get(ev.target.closest("[data-block]")?.getAttribute("data-block"));
    if(routeNet && !ev.altKey && !ev.ctrlKey) {
      traceNetByName(routeNet);return;
    }
    let stack=stackedBlocksAt(x,y);
    if(!stack.length && domNode) stack=[domNode];
    const primaryHit=domNode || stack[0] || null;
    if(ev.ctrlKey) {
      drag={
        pid:ev.pointerId,kind:"marquee",primaryHit,additive:ev.shiftKey,
        x,y,curX:x,curY:y,hits:new Set(),changed:false
      };
      try { svg.setPointerCapture(ev.pointerId); } catch {}
      svg.classList.add("marquee-mode");
      return;
    }
    const wasSingleSelectedInStack=chosen.size===1 && stack.includes(selected);
    const prevSelected=wasSingleSelectedInStack ? selected : null;
    const node=wasSingleSelectedInStack ? selected : (domNode && chosen.has(domNode) ? domNode : (stack[0] || domNode || null));
    if(node && !chosen.has(node))only(node);
    else if(node)selected=node;
    const lockedAttempt=Boolean(node && !current.hard && [...chosen].some(isLocked));
    const members=(node && !current.hard && !lockedAttempt)?[...chosen].map(n=>({n,x:n.x,y:n.y})):[];
    drag={
      pid:ev.pointerId,n:members.length?node:null,clicked:node,members,lockedAttempt,
      stack,wasSingleSelectedInStack,prevSelected,
      x,y,cx:cam.cx,cy:cam.cy,scale:cam.s,changed:false
    };
    tree();details();draw();
    try { svg.setPointerCapture(ev.pointerId); } catch {}
    svg.classList.add("dragging");
  });
  svg.addEventListener("pointermove",ev=>{
    if(rulerMode && !drag) {
      const [x,y]=point(ev);
      const anchor=activeRuler?{x:activeRuler.x0,y:activeRuler.y0}:null;
      const snapped=snapRulerPoint(x,y,ev.altKey,anchor,!ev.shiftKey);
      hoverSnap=snapped;
      if(activeRuler){activeRuler.x1=snapped.x;activeRuler.y1=snapped.y;}
      paintRulers();
      return;
    }
    if(!drag || drag.pid!==ev.pointerId)return;
    const [x,y]=point(ev),dx=x-drag.x,dy=y-drag.y;
    if(drag.kind==="marquee") {
      if(!drag.changed && Math.hypot(dx,dy)<4)return;
      drag.changed=true;
      drag.curX=x; drag.curY=y;
      drag.hits=marqueeHits(drag.x,drag.y,x,y);
      draw();
      return;
    }
    if(!drag.changed && Math.hypot(dx,dy)<3)return;
    if(drag.lockedAttempt) {
      message=tr("lockedNoDrag");
      drag.changed=true;
      draw();
      return;
    }
    if(!drag.changed && drag.n)drag.before=positionState();
    drag.changed=true;message="";
    if(drag.n) {
      for(const start of drag.members){start.n.x=start.x+dx/drag.scale;start.n.y=start.y+dy/drag.scale;}
      if(!ev.altKey)P.snap(current,drag.members.map(m=>m.n),cam.s);
      model.commit(current);
      info();
    } else {cam.cx=drag.cx-dx/drag.scale;cam.cy=drag.cy-dy/drag.scale;}
    draw();
  });
  let lastClick=null;
  function finish(ev,cancel=false) {
    if(!drag || drag.pid!==ev.pointerId)return;
    const d=drag;drag=null;svg.classList.remove("dragging");svg.classList.remove("marquee-mode");
    try { if(svg.hasPointerCapture && svg.hasPointerCapture(ev.pointerId))svg.releasePointerCapture(ev.pointerId); } catch {}
    if(d.kind==="marquee") {
      if(cancel) { draw(); return; }
      if(!d.changed) {
        if(d.primaryHit) {
          toggleSelection(d.primaryHit);lastClick=null;message="";tree();details();draw();
        }
        return;
      }
      tracedNet=null;
      if(!d.additive) chosen.clear();
      for(const n of d.hits) chosen.add(n);
      selected=lastItem([...d.hits]) || lastItem([...chosen]) || current;
      lastClick=null;
      message=d.hits.size ? tr("marqueeSelected",{n:chosen.size}) : (d.additive ? "" : tr("marqueeEmpty"));
      tree();details();draw();
      return;
    }
    if(cancel && d.before){applyState(d.before);render();return;}
    if(d.changed && d.n)remember(d.before);
    if(!cancel && !d.changed) {
      const stack=d.stack || [];
      if(stack.length>1) {
        let nextIdx=0;
        if(d.wasSingleSelectedInStack && d.prevSelected) {
          const curIdx=stack.indexOf(d.prevSelected);
          nextIdx=curIdx>=0 ? (curIdx+1)%stack.length : 0;
        }
        const picked=stack[nextIdx];
        only(picked);
        lastClick=null;
        message=tr("stackedCycleMsg",{idx:nextIdx+1,total:stack.length,name:picked.id});
        tree();details();draw();
        return;
      }
      const node=all.get(document.elementFromPoint(ev.clientX,ev.clientY)?.closest("[data-block]")?.getAttribute("data-block")) || d.clicked;
      const now=performance.now();
      if(node?.children.length && lastClick?.node===node && now-lastClick.time<420){lastClick=null;go(node);}
      else {lastClick={node,time:now};only(d.clicked);message="";tree();details();draw();}
    }else lastClick=null;
  }
  svg.addEventListener("pointerup",ev=>finish(ev));svg.addEventListener("pointercancel",ev=>finish(ev,true));
  svg.addEventListener("wheel",ev=>{ev.preventDefault();if(!drag)zoom(ev.deltaY<0?1.16:1/1.16,point(ev));},{passive:false});
  function blocksAt(layer) {
    return layer.children.filter(n=>n.w>0 && n.h>0).map(n=>({
      path:n.path,master:n.master,kind:n.kind,deviceNets:n.spec.deviceNets,role:theme(n)[0],x:n.x,y:n.y,w:n.w,h:n.h,orientation:n.orientation,
      locked:isLocked(n),
      initial:opening.get(n.path),nets:n.spec.nets,
      ...(n.spec.owner?{owner:n.spec.owner,copy:n.spec.copy,finger:n.spec.finger,
        ...(n.spec.mos?{mos:n.spec.mos,channelAxes:P.channelAxes(n)}:{})}:{})
    }));
  }
  function requestStatus() {
    const disabled=chat.pending || current.hard || !current.children.some(c=>c.w>0);
    $("auto").disabled=disabled;
    $("autoRoute").disabled=disabled;
    $("reverseImport").disabled=chat.pending || current.hard;
    $("generateOa").disabled=disabled;
    $("requestPanel").hidden=!chat.status;
    $("requestStatus").textContent=chat.status;
    $("cancelReq").hidden=!chat.pending;
  }
  // ---- Editable Bilingual Agent General Rules (per-language: agent-rules.zh.md / agent-rules.en.md) ----
  const customRulesByLang={zh:null,en:null};
  const rulesFromWorkspaceByLang={zh:false,en:false};
  const rulesFileByLang={zh:"agent-rules.zh.md",en:"agent-rules.en.md"};
  const curLang=()=>I?I.lang():"zh";
  const rulesStorageKey=code=>(I?I.RULES_KEY:"virtuoso-floorplan:agent-rules")+":"+data.revision+":"+code;
  for(const code of ["zh","en"]) {
    try {
      const localSaved=localStorage.getItem(rulesStorageKey(code));
      if(localSaved && localSaved.trim())customRulesByLang[code]=localSaved;
    } catch {}
  }
  function activeAgentRules(code) {
    const lc=code || curLang();
    if(customRulesByLang[lc]!==null && customRulesByLang[lc].trim())return customRulesByLang[lc];
    return I ? I.defaultRules(lc) : "";
  }
  async function loadRulesFromServer(code) {
    if(I && !I.isLocalHost())return;
    const lc=code || curLang();
    try {
      const fetcher=I?I.fetchWithTimeout:(u,o)=>fetch(u,o);
      const res=await fetcher("/api/rules?lang="+encodeURIComponent(lc),{cache:"no-store"},6000);
      if(!res.ok)return;
      const body=await res.json();
      if(body && body.filename)rulesFileByLang[lc]=body.filename;
      if(body && body.exists && typeof body.rules==="string") {
        customRulesByLang[lc]=body.rules;
        rulesFromWorkspaceByLang[lc]=true;
        try { localStorage.setItem(rulesStorageKey(lc),body.rules); } catch {}
      } else {
        rulesFromWorkspaceByLang[lc]=false;
      }
    } catch {}
  }
  function updateRulesSourceLabel() {
    const lc=curLang();
    if($("rulesSource"))$("rulesSource").textContent=rulesFromWorkspaceByLang[lc]
      ? tr("rulesSourceWorkspace",{file:rulesFileByLang[lc]})
      : tr("rulesSourceDefault");
  }
  async function openRulesModal() {
    const lc=curLang();
    await loadRulesFromServer(lc);
    $("rulesEditor").value=activeAgentRules(lc);
    $("rulesStatus").textContent="";
    updateRulesSourceLabel();
    $("rulesModal").hidden=false;
    $("rulesEditor").focus();
    $("rulesEditor").scrollTop=0;
    try { $("rulesEditor").setSelectionRange(0,0); } catch {}
  }
  function closeRulesModal() {
    $("rulesModal").hidden=true;
  }
  async function saveAgentRules() {
    const lc=curLang();
    const text=$("rulesEditor").value;
    customRulesByLang[lc]=text;
    try { localStorage.setItem(rulesStorageKey(lc),text); } catch {}
    if(!I || I.isLocalHost()) {
      try {
        const fetcher=I?I.fetchWithTimeout:(u,o)=>fetch(u,o);
        const res=await fetcher("/api/rules",{
          method:"POST",
          headers:{"Content-Type":"application/json","X-Floorplan":"1"},
          body:JSON.stringify({lang:lc,rules:text}),
          cache:"no-store"
        },6000);
        if(res.ok) {
          const body=await res.json().catch(()=>({}));
          rulesFromWorkspaceByLang[lc]=true;
          if(body.filename)rulesFileByLang[lc]=body.filename;
          updateRulesSourceLabel();
          $("rulesStatus").textContent=tr("rulesSavedWorkspace",{file:rulesFileByLang[lc]});
          return;
        }
        const errBody=await res.json().catch(()=>({}));
        $("rulesStatus").textContent=tr("rulesSaveFail",{msg:errBody.error || res.status});
        return;
      } catch {}
    }
    $("rulesStatus").textContent=tr("rulesSavedLocal");
  }
  if($("openRules"))$("openRules").onclick=openRulesModal;
  if($("rulesClose"))$("rulesClose").onclick=closeRulesModal;
  if($("rulesCloseTop"))$("rulesCloseTop").onclick=closeRulesModal;
  if($("rulesSave"))$("rulesSave").onclick=saveAgentRules;
  if($("rulesReset"))$("rulesReset").onclick=()=>{
    $("rulesEditor").value=I?I.defaultRules(curLang()):"";
    $("rulesStatus").textContent=tr("rulesResetDone");
  };
  if($("rulesModal"))$("rulesModal").addEventListener("click",ev=>{
    if(ev.target===$("rulesModal"))closeRulesModal();
  });
  if($("arrayClose"))$("arrayClose").onclick=closeArrayModal;
  if($("arrayCloseTop"))$("arrayCloseTop").onclick=closeArrayModal;
  if($("arrayModal"))$("arrayModal").addEventListener("click",ev=>{
    if(ev.target===$("arrayModal") && performance.now()-arrayModalOpenedAt>220)closeArrayModal();
  });
  document.addEventListener("keydown",ev=>{
    if(ev.key!=="Escape")return;
    if($("arrayModal") && !$("arrayModal").hidden){ev.preventDefault();closeArrayModal();return;}
    if($("rulesModal") && !$("rulesModal").hidden){ev.preventDefault();closeRulesModal();}
  });

  async function reloadRoutingFromServer() {
    try {
      const fetcher=I?I.fetchWithTimeout:(u,o)=>fetch(u,o);
      const res=await fetcher("/api/routing",{cache:"no-store"},6000);
      if(!res.ok)return false;
      const fresh=await res.json();
      if(fresh && fresh.masters) {
        routingPlan=fresh;
        return true;
      }
    } catch { /* ignore */ }
    return false;
  }
  const chat=FloorplanChat({
    snapshot:(action="floorplan",actionOptions={})=>{
      const {nodes,pairs}=report(current), blocks=blocksAt(current);
      const dummyDevices=PlacementReview.dummyDevices(data.cells[current.master].items);
      const rt=currentRouting();
      return {
        design:data.revision,layoutSchema:6,action,actionOptions,
        layer:current.path,master:current.master,units:"µm",
        masterInstances:model.uses(current),
        bounds:bounds(),selected:[...chosen].map(n=>n.path),locked:lockedPathsIn(current),blocks,
        userGuidance:guidance.value,agentRules:activeAgentRules(),agentRulesLang:curLang(),dummyDevices,
        hasRouting:Boolean(rt),routingSummary:rt?.summary || null,
        planEdition:editionTag,planHash:planHashTag || null,review:PlacementReview.inspect(blocks,physicalPlan?.notes?.[current.master] ?? review.notes[current.master],dummyDevices),
        overlaps:[...nodes].map(n=>n.path),overlapPairs:pairs,
        matchGroups:P.matchReview(current),collisionLeaves:collisionGeometry(current),
        intent:PlacementReview.getIntent?PlacementReview.getIntent(curLang()):PlacementReview.intent
      };
    },
    canApply:()=>!drag,
    applyAnswer:async (snap,answer,agent="AI")=>{
      const layer=all.get(snap.layer);
      const action=snap.action || "floorplan";
      if(!layer || snap.design!==data.revision)
        return tr("ansExpiredDesign");
      if(action==="floorplan" && (JSON.stringify(blocksAt(layer))!==JSON.stringify(snap.blocks) ||
          JSON.stringify(collisionGeometry(layer))!==JSON.stringify(snap.collisionLeaves)))
        return tr("ansExpiredLayout");
      if(!answer || typeof answer.reason!=="string")return tr("ansBadFormat");
      const moves=Array.isArray(answer.moves)?answer.moves:[];
      if(answer.orientations && (typeof answer.orientations!=="object" || Array.isArray(answer.orientations) ||
        Object.keys(answer.orientations).some(p=>!moves.some(m=>m.path===p))))
        return tr("ansBadOrient");
      let movedCount=0;
      if(moves.length) {
        const edits=[],seen=new Set();
        for(const m of moves) {
          const n=all.get(m.path);
          if(!n || n.parent!==layer || seen.has(n) || !Number.isFinite(m.x) || !Number.isFinite(m.y))
            return tr("ansBadPos");
          seen.add(n);
          const orientation=answer.orientations?.[m.path] ?? n.orientation;
          if(!Number.isInteger(orientation) || orientation<0 || orientation>7)return tr("ansBadOrient");
          if(n.x!==m.x || n.y!==m.y || n.orientation!==orientation)edits.push([n,m.x,m.y,orientation]);
        }
        const blocked=edits.filter(([n,x,y,o])=>isLocked(n) && (Math.abs(n.x-x)>1e-3 || Math.abs(n.y-y)>1e-3 || n.orientation!==o)).map(([n])=>n);
        if(blocked.length) {
          const sep=I && I.lang()==="en"?", ":"、";
          return tr("ansLockedKeep",{names:blocked.map(b=>b.id).join(sep)});
        }
        const before=positionState();
        for(const [n,x,y,o] of edits){n.orientation=o;n.x=x;n.y=y;}
        model.commit(layer);
        if(report(layer).pairs.length){applyState(before);render();return tr("ansOverlapKeep")+answer.reason;}
        if(edits.length){remember(before);movedCount=edits.length;}
      }
      let routingUpdated=false;
      if(answer.routing && typeof answer.routing==="object") {
        if(!routingPlan.masters)routingPlan.masters={};
        routingPlan.masters[snap.master]=answer.routing;
        routingUpdated=true;
      } else if(answer.reloadRouting) {
        routingUpdated=await reloadRoutingFromServer();
      }
      if(routingUpdated)showRouting=true;
      finishGuidance(snap);
      render();
      if(action==="routing")return tr("ansRoutingDone",{agent,cell:F.short(snap.master),reason:answer.reason});
      if(action==="reverse_import")return tr("ansReverseDone",{agent,reason:answer.reason});
      if(action==="generate_oa") {
        const revTag=snap.actionOptions?.independentReview?tr("ansRevTag"):"";
        return tr("ansOaDone",{agent,revTag,reason:answer.reason});
      }
      if(!movedCount) {
        const remaining=report(layer).pairs.length;
        return (remaining?tr("ansStillOverlap",{n:remaining}):tr("ansKeepAll",{agent}))+answer.reason;
      }
      return tr("ansMoved",{agent,n:movedCount,reason:answer.reason});
    },
    renderStatus:requestStatus
  });
  $("auto").onclick=()=>chat.submit("floorplan",{});
  $("autoRoute").onclick=()=>chat.submit("routing",{showRouting});
  $("reverseImport").onclick=()=>chat.submit("reverse_import",{includeRouting:Boolean($("reverseIncludeRouting").checked)});
  $("generateOa").onclick=()=>chat.submit("generate_oa",{independentReview:Boolean($("independentReview").checked)});
  $("cancelReq").onclick=()=>chat.cancel();
  $("undo").onclick=performUndo;
  $("minus").onclick=()=>zoom(1/1.3);$("plus").onclick=()=>zoom(1.3);
  $("fit").onclick=()=>{cam=null;draw();};
  $("toggleRouting").onclick=()=>{
    showRouting=!showRouting;
    if(!showRouting && tracedNet) message="";
    draw();
  };
  $("find").addEventListener("input",tree);
  $("toggleTree").onclick=()=>{
    const hidden=document.body.classList.toggle("no-tree");
    $("toggleTree").setAttribute("aria-expanded",String(!hidden));
  };

  function applyStaticI18n() {
    const setTxt=(id,k,v)=>{const n=$(id);if(n)n.textContent=tr(k,v);};
    const setAttr=(id,a,k,v)=>{const n=$(id);if(n)n.setAttribute(a,tr(k,v));};
    setTxt("brandText","brand");
    setTxt("toggleTree","toggleTree");
    setTxt("openRules","agentRulesBtn"); setAttr("openRules","title","agentRulesTitle");
    setTxt("toggleLang","langBtn"); setAttr("toggleLang","title","langTitle");
    $("saved").textContent=tr(savedStateKey);
    setTxt("sideTitle","sideTitle");
    $("masters").textContent=tr("mastersCount",{n:Object.keys(data.cells).length});
    setAttr("find","placeholder","searchPlaceholder");
    setAttr("find","aria-label","searchAria");
    setAttr("tree","aria-label","treeAria");
    const dateFmt=data.stamp.slice(0,4)+"-"+data.stamp.slice(4,6)+"-"+data.stamp.slice(6,8);
    $("sourceDate").textContent=tr("sourceDate",{date:dateFmt});
    setTxt("guidanceLabel","guidanceLabel");
    setTxt("guidanceSub","guidanceSub");
    setAttr("guidance","placeholder","guidancePlaceholder");
    setTxt("autoText","autoFloorplan");
    setTxt("autoRouteText","autoRouting");
    setTxt("reverseImportText","reverseImport");
    setTxt("reverseOptText","reverseOpt"); setAttr("reverseOptWrap","title","reverseOptTitle");
    setTxt("generateOaText","generateOa");
    setTxt("reviewOptText","reviewOpt"); setAttr("reviewOptWrap","title","reviewOptTitle");
    setTxt("cancelReq","cancelReq");
    setTxt("metricLayerLbl","metricLayer");
    setTxt("metricAreaLbl","metricArea");
    setTxt("metricCountLbl","metricCount");
    setAttr("toggleRouting","title","toggleRoutingTitle");
    updateRulerButtons();
    updateLockButton();
    setTxt("rotate","rotate"); setAttr("rotate","title","rotateTitle");
    setTxt("flipX","flipX"); setAttr("flipX","title","flipXTitle");
    setTxt("flipY","flipY"); setAttr("flipY","title","flipYTitle");
    setTxt("undo","undo"); setAttr("undo","title","undoTitle");
    setTxt("layoutLocate","locate"); setAttr("layoutLocate","title","locateTitle");
    setAttr("minus","aria-label","zoomOut");
    setTxt("fit","fit");
    setAttr("plus","aria-label","zoomIn");
    setAttr("svg","aria-label","canvasAria");
    setTxt("overlapWarning","overlapWarning");
    setTxt("schTitle","schTitle");
    setTxt("schLocate","locate");
    setAttr("schMinus","aria-label","schZoomOut");
    setTxt("schFit","fit"); setAttr("schFit","aria-label","schFitTitle");
    setAttr("schPlus","aria-label","schZoomIn");
    setAttr("schSvg","aria-label","schAria");
    setTxt("enter","enterLayer");
    setTxt("methodSummary","methodSummary");
    setTxt("rulesModalTitle","rulesModalTitle");
    setTxt("rulesModalDesc","rulesModalDesc");
    setTxt("rulesSave","rulesSave");
    setTxt("rulesReset","rulesReset");
    setTxt("rulesClose","rulesClose");
    setAttr("rulesCloseTop","aria-label","rulesClose");
    updateRulesSourceLabel();
    const method=$("methodText");
    clearNode(method);
    const mLines=tr("methodLines") || [];
    for(const line of mLines) method.append(html("p","",line.replace("{top}",data.top)));
  }

  if($("toggleLang"))$("toggleLang").onclick=()=>{
    if(!I)return;
    I.setLang(I.lang()==="en"?"zh":"en");
  };
  if(I) I.onChange(()=>{
    applyStaticI18n();
    loadRulesFromServer(curLang()).then(()=>{
      updateRulesSourceLabel();
      if($("rulesModal") && !$("rulesModal").hidden) {
        $("rulesEditor").value=activeAgentRules(curLang());
        $("rulesStatus").textContent="";
        $("rulesEditor").scrollTop=0;
      }
    });
    if(activeArrayPicker) renderArrayModal();
    schematic.refreshLang();
    chat.refreshLang();
    render();
  });

  applyStaticI18n();
  loadRulesFromServer("zh");
  loadRulesFromServer("en");
  const path=new URLSearchParams(location.hash.slice(1)).get("instance") || "";
  const entry=all.get(path);
  if(entry) {
    go(entry);
    if(entry.parent===current)schematic.locate();
  } else {
    const cut=path.lastIndexOf("/"),layer=all.get(path.slice(0,cut)),id=path.slice(cut+1);
    const units=layer?.children.filter(n=>P.owner(n)===id);
    if(units?.length){go(layer);selectMembers(units,false);schematic.locate();locateLayout();}
    else render();
  }
  chat.start();
  let size=svgSize();
  if(typeof ResizeObserver!=="undefined") {
    new ResizeObserver(()=>{const next=svgSize();
      if(!drag && next.some((v,i)=>Math.abs(v-size[i])>0.5)){size=next;cam=null;draw();}
    }).observe($("plot"));
  } else {
    window.addEventListener("resize",()=>{const next=svgSize();
      if(!drag && next.some((v,i)=>Math.abs(v-size[i])>0.5)){size=next;cam=null;draw();}
    });
  }
})();
