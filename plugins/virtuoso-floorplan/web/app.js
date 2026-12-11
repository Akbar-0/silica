"use strict";
(() => {
  const F=Floorplan, data=FLOORPLAN_DATA, base=INITIAL_FLOORPLAN, review=REVIEWED_PLACEMENT;
  const P=PhysicalLayout, seed=PlacementReview.revisedSeed(base,review);
  const logical=SharedFloorplan.create(data,seed);
  const model=P.create(data,logical), {root,all}=model;
  const $=id=>document.getElementById(id), svg=$("svg");
  document.title=root.id+" · General Floorplan";
  $("project").append(data.top.split("/")[0]+" ",html("span","","/")," "+root.id);
  const fmt=(v,n=1)=>Number(v).toLocaleString("en-US",{maximumFractionDigits:n});
  const dims=(w,h)=>fmt(w,2)+" × "+fmt(h,2)+" µm";
  const areaText=a=>a>=1e6 ? fmt(a/1e6,3)+" mm²" : fmt(a,1)+" µm²";
  const theme=n=>F.kinds[n.kind];
  const key="virtuoso-floorplan:layout:"+data.revision;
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
  if(base.physical && !model.restore(base.physical))throw Error("Invalid initial placement");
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
  try {
    const saved=localStorage.getItem(key);
    if(saved && applyState(JSON.parse(saved)))$("saved").textContent="已恢复本机草图";
  } catch { $("saved").textContent="当前会话草图"; }
  function save() {
    try { localStorage.setItem(key,JSON.stringify(positionState())); $("saved").textContent="已保存到本机"; }
    catch { $("saved").textContent="当前会话草图 · 存储不可用"; }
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
  function go(n) {
    tracedNet=null;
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
      if(n.parent===current && tracedNet && Object.hasOwn(tracedNet.pins,P.owner(n)))r.classList.add("net-member");
      r.style.setProperty("--level",Math.min(level,9)); r.style.setProperty("--swatch",theme(n)[1]);
      const toggle=html("button","twist",n.children.length?(expanded.has(n.path)?"▾":"▸"):"");
      toggle.disabled=!n.children.length || searching;
      toggle.setAttribute("aria-label","展开或折叠 "+n.path);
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
      if(!matches.length || matches.length>120) frag.append(html("p","tree-note",matches.length?"显示前 120 个匹配实例，请细化搜索":"没有匹配实例"));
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
          toggle.setAttribute("aria-label","展开或折叠 "+path);
          toggle.onclick=()=>{if(expanded.has(path))expanded.delete(path);else expanded.add(path);treeRender();};
          const select=html("button","node",id+" · "+members.length+" 个单指");
          select.title=path;select.onclick=ev=>{if(current!==n)go(n);selectMembers(members,ev.ctrlKey);};
          r.append(toggle,select);frag.append(r);
          if(expanded.has(path))members.forEach(c=>row(c,level+2));
        }
      }
      walk(root,0);
    }
    tree.replaceChildren(frag);
  }
  const treeRender=tree;
  function poseName(n) {
    return (n.orientation>=4?"左右镜像 · ":"")+"顺转 "+(n.orientation%4*90)+"°";
  }
  function details() {
    const n=selected, cell=F.short(n.master);
    $("inspectName").textContent=n.parent?n.id+" · "+cell:cell;
    $("inspectLib").textContent=n.master.split("/")[0];
    const facts=$("facts");facts.replaceChildren();
    const attr=s=>facts.append(html("p","",s));
    const editable=chosen.size>0 && !current.hard;
    for(const id of ["rotate","flipX","flipY"])$(id).disabled=!editable;
    $("inspectType").textContent=tracedNet?"网络检查":"实例检查";
    if(tracedNet) {
      const entries=Object.entries(tracedNet.pins).sort(([a],[b])=>a.localeCompare(b,"en",{numeric:true}));
      $("inspectName").textContent=tracedNet.name;
      $("inspectLib").textContent=current.path;
      attr(entries.length+" 个相连实例");
      const pins=html("div","net-pins");
      for(const [id,ports] of entries) {
        const button=html("button","",id+" · "+ports.join(" / "));
        button.onclick=()=>{selectMembers(current.children.filter(n=>P.owner(n)===id),false);schematic.locate();};
        pins.append(button);
      }
      facts.append(pins);$("enter").hidden=true;return;
    }
    if(chosen.size>1) {
      $("inspectName").textContent="已选择 "+chosen.size+" 个实例";
      $("inspectLib").textContent=current.path;
      attr([...chosen].map(v=>v.id).join(" · "));
      const roles=new Set([...chosen].map(v=>{const role=deviceRole(v);return role && roleText(role);}));
      if(roles.size===1 && !roles.has(null))attr([...roles][0]);
      if([...chosen].every(v=>v.spec.owner)) {
        const axes=new Set([...chosen].map(v=>P.channelAxes(v).widthAxis));
        attr(axes.size===1?axisText(n):"选区内同时含有横栅与竖栅单指");
      }
      attr("以选区外框中心作整体变换");
      $("enter").hidden=true;return;
    }
    attr(theme(n)[0]+" · "+(n.hard?"实测标准单元外框":n.children.length?"子块规划包络":n.kind==="probe"?"零面积":"器件估算")+" · "+dims(n.w,n.h));
    if(n.parent)attr("当前朝向 · "+poseName(n));
    const role=deviceRole(n);
    if(role)attr(roleText(role));
    if(n.spec.note) attr(n.spec.note);
    if(n.spec.owner)attr(axisText(n));
    if(n.def?.layout) {
      const [w,h,source]=n.def.layout;
      attr("已有 layout · "+source+" · "+dims(w,h)+(n.hard?"":"（尺寸参考）"));
    } else if(n.children.length) attr(n.children.length+" 个直接实例 · "+(n.def?.pins.length||0)+" 个原理图端口");
    const pins=Object.entries(n.spec.nets||{});
    if(pins.length && !n.children.length) attr(pins.slice(0,6).map(([pin,net])=>pin+"="+net).join("  ·  "));
    $("enter").hidden=n===current || !n.children.length;
    $("enter").onclick=()=>go(n);
  }
  function axisText(n) {
    const {widthAxis,lengthAxis}=P.channelAxes(n);
    const direction={x:"横向",y:"纵向"};
    return "当前层 · W "+direction[widthAxis]+"（沿栅指） · L "+direction[lengthAxis]+"（沿源漏）";
  }
  function info() {
    const n=current;
    $("cellName").textContent=F.short(n.master);$("cellName").title=n.master;
    $("sizeLabel").textContent=n.hard?"标准单元实测外框":"规划外框";
    const local=model.localBox(n);
    $("size").textContent=dims(local.w,local.h);$("area").textContent=areaText(local.w*local.h);
    $("count").textContent=n.children.length;
    requestStatus();
    const count=model.uses(n).length;
    $("drawingTitle").textContent=n.hard?"标准单元内部 · 原理图位置示意":
      count>1?"共享模块布局 · "+count+" 处调用":"布局画布";
    const crumb=$("crumb");crumb.replaceChildren();
    chain(n).forEach((p,i)=>{if(i) crumb.append(html("span","","/"));const b=html("button","",p.id);b.onclick=()=>go(p);crumb.append(b);});
    details();
  }
  function bounds() {
    if(current.hard) return F.bbox(current.children);
    return model.localBox(current);
  }
  function fit() {
    const b=bounds(), w=svg.clientWidth||640,h=svg.clientHeight||360;
    const scale=Math.min((w-Math.min(86,w*.16))/Math.max(1,b.w),(h-Math.min(66,h*.20))/Math.max(1,b.h));
    cam={s:Math.max(.0001,scale),cx:b.x+b.w/2,cy:b.y+b.h/2};
  }
  function locateLayout() {
    if(!chosen.size)return;
    const b=F.bbox([...chosen]),w=svg.clientWidth||640,h=svg.clientHeight||360;
    cam={s:Math.min(800,w/(Math.max(1,b.w)*1.8),h/(Math.max(1,b.h)*1.8)),cx:b.x+b.w/2,cy:b.y+b.h/2};
    draw();
  }
  $("layoutLocate").onclick=locateLayout;
  function screen(x,y) {return [(x-cam.cx)*cam.s+svg.clientWidth/2,(y-cam.cy)*cam.s+svg.clientHeight/2];}
  function point(evt) {const r=svg.getBoundingClientRect();return [evt.clientX-r.left,evt.clientY-r.top];}
  function zoom(factor,center) {
    if(!cam) fit();
    const before=cam.s, next=Math.max(.006,Math.min(800,cam.s*factor));
    const [dx,dy]=center||[svg.clientWidth/2,svg.clientHeight/2];
    cam.cx+=(dx-svg.clientWidth/2)*(1/before-1/next);cam.cy+=(dy-svg.clientHeight/2)*(1/before-1/next);
    cam.s=next;draw();
  }
  function displayName(n) {
    return n.children.length?F.short(n.master):n.id;
  }
  function paintBlock(n,hit) {
    const [x,y]=screen(n.x,n.y), w=n.w*cam.s,h=n.h*cam.s;
    if(w<=0 || h<=0 || x+w<0 || y+h<0 || x>svg.clientWidth || y>svg.clientHeight)return;
    const linked=tracedNet && Object.hasOwn(tracedNet.pins,P.owner(n));
    const pair=current.def?.matchPairs?.find(ids=>ids.includes(P.owner(n)));
    const side=pair?.indexOf(P.owner(n));
    const color=hit?"#ff596d":linked?"#ffd477":pair?(side===0?"#78d8d1":"#dfb0e9"):theme(n)[1],active=chosen.has(n) || selected===n;
    const g=el("g",{"data-block":n.path,"data-owner":P.owner(n),"data-selected":String(active),"aria-label":n.id+" "+F.short(n.master)},svg);
    const role=deviceRole(n);
    if(role)g.setAttribute("data-device-role",role.status);
    if(hit)g.setAttribute("data-overlap","true");
    if(linked)g.setAttribute("data-connected","true");
    el("title",{},g,n.id+" · "+F.short(n.master)+" · "+dims(n.w,n.h)+(role?" · "+roleText(role):"")+(hit?" · 与同层实例重叠":""));
    el("rect",{x,y,width:w,height:h,fill:"#1c303b"},g);
    el("rect",{x,y,width:w,height:h,fill:color,"fill-opacity":hit ? 0.34 : active ? 0.31 : 0.18,
      stroke:active && !hit?"#74fff2":color,"stroke-width":hit?2.5:active || linked?2:1,
      "stroke-dasharray":hit && active?"6 2":!hit && !active && !linked && role && role.status!=="capacitive"?"3 2":"none"},g);
    if(w>96 && h>64 && n.children.length && !n.hard) {
      for(const c of n.children) {
        if(c.w===0)continue;
        const b=model.preview(n,c),cw=b.w*cam.s,ch=b.h*cam.s;
        if(cw<1||ch<1)continue;
        el("rect",{x:x+b.x*cam.s,y:y+b.y*cam.s,width:cw,height:ch,fill:color,"fill-opacity":".045",stroke:color,"stroke-opacity":".28","stroke-width":.8,"pointer-events":"none"},g);
      }
    }
    // An asymmetric L shows orientation even on a square, otherwise blank device.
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
  }
  function draw() {
    schematic.sync(current,chosen,selected,tracedNet);
    $("layoutLocate").disabled=!chosen.size;
    if(!cam)fit();
    svg.replaceChildren();
    const b=bounds(), [x,y]=screen(b.x,b.y), w=b.w*cam.s,h=b.h*cam.s;
    el("rect",{x,y,width:w,height:h,fill:"#1d333f","fill-opacity":.35,stroke:"#acc5c7","stroke-dasharray":"4 4","stroke-width":1},svg);
    if(!current.hard) {
      el("text",{x,y:y-7,fill:"#a0bbbb","font-size":11},svg,fmt(b.w,1)+" µm");
      const unit=10**Math.floor(Math.log10(85/cam.s));
      const step=[1,2,5,10].filter(v=>v*unit*cam.s<=100).at(-1)||1;
      $("ruler").style.width=step*unit*cam.s+"px";$("ruler").textContent=fmt(step*unit,3)+" µm";
    }
    $("ruler").hidden=current.hard;
    const {nodes:hits,pairs}=report(current);
    const nodes=current.children.filter(n=>n!==selected);
    if(current.children.includes(selected)) nodes.push(selected);
    nodes.forEach(n=>paintBlock(n,hits.has(n)));
    for(const pair of pairs) {
      const [px,py]=screen(pair.x,pair.y);
      el("rect",{x:px,y:py,width:pair.w*cam.s,height:pair.h*cam.s,fill:"#ff596d","fill-opacity":.22,
        stroke:"#ff9aa6","stroke-width":1,"stroke-dasharray":"3 3","pointer-events":"none"},svg);
    }
    $("overlapWarning").hidden=!pairs.length;
    let ancestor=current.parent;
    while(ancestor && !report(ancestor).pairs.length)ancestor=ancestor.parent;
    const examples=pairs.slice(0,3).map(p=>p.a.slice(current.path.length+1)+" ↔ "+p.b.slice(current.path.length+1));
    $("alert").textContent=[
      pairs.length?pairs.length+" 对重叠 · "+examples.join("、")+(pairs.length>examples.length?" 等":""):"",
      ancestor?"上层 "+ancestor.path+" 有重叠":""
    ].filter(Boolean).join(" ｜ ");
    $("hint").textContent=message || (current.hard?"标准单元外框取自 layout，内部 MOS 按逻辑展示":"同类贴边吸附 · Alt 拖动自由摆放 · Ctrl+单击复选 · R 顺转");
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
    selected=chosen.has(n)?n:([...chosen].at(-1)||current);
  }
  function selectMembers(nodes,additive) {
    tracedNet=null;
    const remove=additive && nodes.every(n=>chosen.has(n));
    if(!additive)chosen.clear();
    for(const n of nodes) {
      if(remove)chosen.delete(n);
      else if(n.w && n.h)chosen.add(n);
    }
    selected=(!remove && nodes.at(-1)) || [...chosen].at(-1) || current;
    lastClick=null;message="";tree();details();draw();
  }
  const schematic=SchematicView({
    svg:$("schSvg"),atlas:globalThis.SCHEMATICS,revision:data.revision,onEnter:go,
    onTrace:net=>{
      chosen.clear();selected=current;tracedNet=net;lastClick=null;message="";tree();details();draw();
    },
    onPick:selectMembers
  });
  function transform(op) {
    if(drag || current.hard || !chosen.size)return;
    const before=positionState();
    model.transformGroup([...chosen],op);
    remember(before);message="";render();
  }
  $("rotate").onclick=()=>transform("clockwise");
  $("flipX").onclick=()=>transform("horizontal");
  $("flipY").onclick=()=>transform("vertical");
  document.addEventListener("keydown",ev=>{
    if(ev.defaultPrevented || ev.key.toLowerCase()!=="r" || ev.altKey || ev.metaKey ||
       (ev.ctrlKey && ev.shiftKey) || ev.target.closest("input,textarea,select,[contenteditable=true]") ||
       !chosen.size || current.hard)return;
    ev.preventDefault();
    if(!ev.repeat)transform(ev.ctrlKey?"vertical":ev.shiftKey?"horizontal":"clockwise");
  },true);
  svg.addEventListener("pointerdown",ev=>{
    if(ev.button!==0 || drag)return;
    const node=all.get(ev.target.closest("[data-block]")?.getAttribute("data-block"));
    const [x,y]=point(ev);
    svg.focus({preventScroll:true});
    if(ev.ctrlKey && node) {
      toggleSelection(node);lastClick=null;tree();details();draw();return;
    }
    if(node && !chosen.has(node))only(node);
    else if(node)selected=node;
    const members=node && !current.hard?[...chosen].map(n=>({n,x:n.x,y:n.y})):[];
    drag={pid:ev.pointerId,n:members.length?node:null,clicked:node,members,x,y,cx:cam.cx,cy:cam.cy,scale:cam.s,changed:false};
    tree();details();draw();
    svg.setPointerCapture(ev.pointerId);svg.classList.add("dragging");
  });
  svg.addEventListener("pointermove",ev=>{
    if(!drag || drag.pid!==ev.pointerId)return;
    const [x,y]=point(ev),dx=x-drag.x,dy=y-drag.y;
    if(!drag.changed && Math.hypot(dx,dy)<3)return;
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
    const d=drag;drag=null;svg.classList.remove("dragging");
    if(svg.hasPointerCapture(ev.pointerId))svg.releasePointerCapture(ev.pointerId);
    if(cancel && d.before){applyState(d.before);render();return;}
    if(d.changed && d.n)remember(d.before);
    if(!cancel && !d.changed) {
      const node=all.get(document.elementFromPoint(ev.clientX,ev.clientY)?.closest("[data-block]")?.getAttribute("data-block"));
      const now=performance.now();
      if(node?.children.length && lastClick?.node===node && now-lastClick.time<420){lastClick=null;go(node);}
      else {lastClick={node,time:now};only(d.clicked);tree();details();draw();}
    }else lastClick=null;
  }
  svg.addEventListener("pointerup",ev=>finish(ev));svg.addEventListener("pointercancel",ev=>finish(ev,true));
  svg.addEventListener("wheel",ev=>{ev.preventDefault();if(!drag)zoom(ev.deltaY<0?1.16:1/1.16,point(ev));},{passive:false});
  function blocksAt(layer) {
    return layer.children.filter(n=>n.w>0 && n.h>0).map(n=>({
      path:n.path,master:n.master,kind:n.kind,deviceNets:n.spec.deviceNets,role:theme(n)[0],x:n.x,y:n.y,w:n.w,h:n.h,orientation:n.orientation,
      initial:opening.get(n.path),nets:n.spec.nets,
      ...(n.spec.owner?{owner:n.spec.owner,copy:n.spec.copy,finger:n.spec.finger,mos:n.spec.mos,channelAxes:P.channelAxes(n)}:{})
    }));
  }
  function requestStatus() {
    $("auto").disabled=chat.pending || current.hard || !current.children.some(c=>c.w>0);
    $("requestPanel").hidden=!chat.status;
    $("requestStatus").textContent=chat.status;
    $("cancelReq").hidden=!chat.pending;

  }
  const chat=FloorplanChat({
    snapshot:()=>{
      const {nodes,pairs}=report(current), blocks=blocksAt(current);
      const dummyDevices=PlacementReview.dummyDevices(data.cells[current.master].items);
      return {
        design:data.revision,layoutSchema:4,layer:current.path,master:current.master,units:"µm",
        masterInstances:model.uses(current),
        bounds:bounds(),selected:[...chosen].map(n=>n.path),blocks,
        userGuidance:guidance.value,dummyDevices,
        planEdition:review.edition,review:PlacementReview.inspect(blocks,review.notes[current.master],dummyDevices),
        overlaps:[...nodes].map(n=>n.path),overlapPairs:pairs,
        matchGroups:P.matchReview(current),collisionLeaves:collisionGeometry(current),intent:PlacementReview.intent
      };
    },
    canApply:()=>!drag,
    applyAnswer:(snap,answer)=>{
      const layer=all.get(snap.layer);
      if(!layer || snap.layoutSchema!==4 || snap.design!==data.revision || JSON.stringify(blocksAt(layer))!==JSON.stringify(snap.blocks) ||
          JSON.stringify(collisionGeometry(layer))!==JSON.stringify(snap.collisionLeaves))
        return "布局已更新，本次结果已过期。可用当前草图重新提交。";
      if(!answer || !Array.isArray(answer.moves) || typeof answer.reason!=="string")return "排布结果格式无效";
      if(answer.orientations && (typeof answer.orientations!=="object" || Array.isArray(answer.orientations) ||
        Object.keys(answer.orientations).some(path=>!answer.moves.some(m=>m.path===path))))return "排布结果含无效朝向，已保留手摆。";
      if(!answer.moves.length) {
        const remaining=report(layer).pairs.length;
        finishGuidance(snap);
        return (remaining?"本层仍有 "+remaining+" 对重叠，保留手摆。":"GPT 已复核 · 保留所有位置。")+answer.reason;
      }
      const edits=[],seen=new Set();
      for(const m of answer.moves) {
        const n=all.get(m.path);
        if(!n || n.parent!==layer || seen.has(n) || !Number.isFinite(m.x) || !Number.isFinite(m.y))
          return "排布结果含无效位置，已保留手摆。";
        seen.add(n);
        const orientation=answer.orientations?.[m.path] ?? n.orientation;
        if(!Number.isInteger(orientation) || orientation<0 || orientation>7)return "排布结果含无效朝向，已保留手摆。";
        if(n.x!==m.x || n.y!==m.y || n.orientation!==orientation)edits.push([n,m.x,m.y,orientation]);
      }
      const before=positionState();
      for(const [n,x,y,o] of edits){n.orientation=o;n.x=x;n.y=y;}
      model.commit(layer);
      if(report(layer).pairs.length){applyState(before);render();return "建议位置仍有晶体管或标单交叠，已保留手摆。"+answer.reason;}
      if(edits.length)remember(before);
      finishGuidance(snap);
      render();return "GPT 已调整 "+edits.length+" 个实例 · "+answer.reason;
    },
    renderStatus:requestStatus
  });
  $("auto").onclick=()=>chat.submit();
  $("cancelReq").onclick=()=>chat.cancel();
  $("undo").onclick=()=>{if(!history.length)return;applyState(history.pop());$("undo").disabled=!history.length;message="已撤销上一次排布";save();cam=null;render();};
  $("minus").onclick=()=>zoom(1/1.3);$("plus").onclick=()=>zoom(1.3);
  $("fit").onclick=()=>{cam=null;draw();};
  $("find").addEventListener("input",tree);
  $("toggleTree").onclick=()=>{
    const hidden=document.body.classList.toggle("no-tree");
    $("toggleTree").setAttribute("aria-expanded",String(!hidden));
  };
  $("masters").textContent=Object.keys(data.cells).length+" 种 master";
  $("sourceDate").textContent="导入日期 · "+data.stamp.slice(0,4)+"-"+data.stamp.slice(4,6)+"-"+data.stamp.slice(6,8);
  const method=$("methodText");
  for(const line of [
    "数据来自 "+data.top+"/schematic 与下层原理图。进入模块后，画布使用该 master 的局部坐标。编辑内部布局会同步到它的全部调用；在父层移动、旋转或镜像某个实例时，调整的是它在该父 master 内的放置。阵列逐位展开。",
    "各层取实际摆放的外接矩形。模拟 MOS 按并联倍数和栅指数展开，每个小块可单独移动。相同型号和指尺寸可贴边吸附。Alt 拖动可暂时关闭吸附。",
    "标准单元使用实测 prBoundary。已有定制 layout 的 bBox 列在实例检查中作参考。MOS、分段电阻与 MIM 取原理图几何参数估算；未知单元会标记为待标定占位。点选器件可查其口径。",
    "Auto Floorplan 由当前聊天复核差分对的交叉次序、两侧重心、朝向和关键连接。碰撞只计单指 MOS 和硬标准单元，每对在共同父层绘出实际交叠区域。"
  ]) method.append(html("p","",line));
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
  let size=[svg.clientWidth,svg.clientHeight];
  new ResizeObserver(()=>{const next=[svg.clientWidth,svg.clientHeight];
    if(!drag && next.some((v,i)=>v!==size[i])){size=next;cam=null;draw();}
  }).observe($("plot"));
})();
