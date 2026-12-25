"use strict";
globalThis.PhysicalLayout=(()=>{
  const F=Floorplan, {compose,oriented}=SharedFloorplan;
  const owner=n=>n.spec.owner || n.id;
  const isMos=n=>n.kind==="nmos" || n.kind==="pmos";
  const isLeaf=n=>isMos(n) || n.hard;
  // In a unit's unrotated frame, transport (L) runs along x and gate
  // extension across active (W) along y. Mirroring reverses handedness only.
  function channelAxes(n) {
    const rotated=n.orientation%2===1;
    return {widthAxis:rotated?"x":"y",lengthAxis:rotated?"y":"x"};
  }
  const intersects=(a,b)=>Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x)>1e-6 &&
    Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y)>1e-6;

  // Project physical leaves into the selected master's local axes. Hard cells
  // end the traversal, since their schematic MOS have no placement coordinates.
  function leaves(layer) {
    const result=[];
    function visit(n,branch,tx,ty,outer) {
      const b=oriented(n,outer);
      b.x+=tx;b.y+=ty;
      if(isLeaf(n)) {result.push({...b,node:n,branch});return;}
      if(!n.children.length)return;
      const odd=n.orientation%2, turn=compose(outer,n.orientation);
      const frame=oriented({x:n.ox,y:n.oy,w:odd?n.h:n.w,h:odd?n.w:n.h},turn);
      for(const c of n.children)visit(c,branch,b.x-frame.x,b.y-frame.y,turn);
    }
    if(!layer.hard)for(const n of layer.children)visit(n,n,0,0,0);
    return result;
  }
  function isLegalMosAbutment(a,b) {
    if(!isMos(a.node) || !isMos(b.node))return false;
    if(a.node.master!==b.node.master)return false;
    const oA=a.node.orientation%2, oB=b.node.orientation%2;
    if(oA!==oB)return false;
    const lA=a.node.spec?.mos?.length, lB=b.node.spec?.mos?.length;
    if(!(lA>0 && lB>0))return false;
    const minPitch=0.5*(lA+lB)+0.25;
    const ox=Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x);
    const oy=Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y);
    if(oA===0 && oy>0 && oy<=0.15 && oy<Math.min(a.h,b.h)*0.25)return true;
    if(oA===1 && ox>0 && ox<=0.15 && ox<Math.min(a.w,b.w)*0.25)return true;
    if(oA===0) {
      if(Math.abs(a.y-b.y)>0.05 || Math.abs(a.h-b.h)>0.05)return false;
      const pitch=Math.abs((a.x+a.w/2)-(b.x+b.w/2));
      return pitch>=minPitch-1e-6;
    }
    if(Math.abs(a.x-b.x)>0.05 || Math.abs(a.w-b.w)>0.05)return false;
    const pitch=Math.abs((a.y+a.h/2)-(b.y+b.h/2));
    return pitch>=minPitch-1e-6;
  }
  function overlapReport(layer,physical=leaves(layer)) {
    const nodes=new Set(),pairs=[],sorted=[...physical].sort((a,b)=>a.x-b.x);
    // A pair belongs to the lowest layer containing both placements.
    for(let i=0;i<sorted.length;i++) {
      const a=sorted[i];
      for(let j=i+1;j<sorted.length;j++) {
        const b=sorted[j];
        if(b.x>=a.x+a.w-1e-6)break;
        if(a.branch===b.branch || !intersects(a,b) || isLegalMosAbutment(a,b))continue;
        const x=Math.max(a.x,b.x),y=Math.max(a.y,b.y);
        nodes.add(a.node);nodes.add(b.node);
        pairs.push({a:a.node.path,b:b.node.path,x,y,w:Math.min(a.x+a.w,b.x+b.w)-x,h:Math.min(a.y+a.h,b.y+b.h)-y});
      }
    }
    return {nodes,pairs};
  }

  function split(i) {
    const m=i.mos;
    if(m) {
      const units=[],count=m.copies*m.fingers;
      for(let copy=1;copy<=m.copies;copy++)for(let finger=1;finger<=m.fingers;finger++) {
        const name=count===1?i.name:i.name+"@"+copy+"."+finger;
        units.push({...i,name,owner:i.name,copy,finger,size:m.unitSize,
          note:i.name+" · copy "+copy+"/"+m.copies+", finger "+finger+"/"+m.fingers+" · W/L "+m.fingerWidth+"/"+m.length+" µm"});
      }
      return units;
    }
    const arr=i.unitArray || i.capUnits;
    if(arr && Array.isArray(arr.specs) && arr.specs.length>1) {
      return arr.specs.map((sp,idx)=>({...i,name:i.name+"@"+(idx+1),owner:i.name,copy:idx+1,finger:1,
        size:sp.size,note:i.name+" · unit "+(idx+1)+"/"+arr.specs.length+(sp.label||arr.label?" · "+(sp.label||arr.label):"")}));
    }
    if(arr && arr.count>1 && Array.isArray(arr.unitSize)) {
      const units=[];
      for(let k=1;k<=arr.count;k++) {
        units.push({...i,name:i.name+"@"+k,owner:i.name,copy:k,finger:1,size:arr.unitSize,
          note:i.name+" · unit "+k+"/"+arr.count+(arr.label?" · "+arr.label:"")});
      }
      return units;
    }
    return [i];
  }
  // Four sites in each quartet give A and B equal first moments. Alternate
  // ABBA / BAAB on successive rows to distribute edge exposure.
  function abba(a,b,width,height) {
    if(a.length!==b.length || !a.length || a.length%2)throw Error("ABBA requires equal even counts");
    const quartets=a.length/2;
    const divisors=Array.from({length:quartets},(_,i)=>i+1).filter(v=>quartets%v===0);
    const score=q=>Math.abs(Math.log(4*q*width/(quartets/q*height)));
    const perRow=divisors.reduce((best,v)=>score(v)<score(best)?v:best);
    const sites=[];let ai=0,bi=0;
    for(let q=0;q<quartets;q++) {
      const row=Math.floor(q/perRow);
      for(let k=0;k<4;k++) {
        const outer=k===0 || k===3, fromA=(row%2===0)===outer;
        sites.push({id:fromA?a[ai++]:b[bi++],x:((q%perRow)*4+k)*width,y:row*height,w:width,h:height});
      }
    }
    return sites;
  }
  function nearestFree(box,obstacles) {
    if(!obstacles.some(o=>intersects(box,o)))return box;
    // Along either axis a nearest feasible rectangle meets an obstacle edge.
    const xs=new Set([box.x]),ys=new Set([box.y]);
    for(const o of obstacles){xs.add(o.x-box.w);xs.add(o.x+o.w);ys.add(o.y-box.h);ys.add(o.y+o.h);}
    const order=(set,t)=>[...set].sort((a,b)=>Math.abs(a-t)-Math.abs(b-t));
    const columns=order(xs,box.x),rows=order(ys,box.y);
    let best=Infinity,result;
    for(const x of columns) {
      const dx=(x-box.x)**2;if(dx>=best)break;
      for(const y of rows) {
        const distance=dx+(y-box.y)**2;
        if(distance>=best)break;
        const candidate={...box,x,y};
        if(!obstacles.some(o=>intersects(candidate,o))){result=candidate;best=distance;break;}
      }
    }
    return result;
  }
  function create(data,logical) {
    const cells={},positions={},slots=logical.state(), samples=new Map();
    for(const n of logical.all.values())if(n.children.length && !samples.has(n.master))samples.set(n.master,n);
    for(const [name,cell] of Object.entries(data.cells)) {
      if(cell.hard || !slots[name] || !cell.items.length){cells[name]=cell;continue;}
      const sample=samples.get(name), expanded=new Map(cell.items.map(i=>[i.name,split(i)]));
      const groups=cell.matchPairs || [];
      cells[name]={...cell,items:[...expanded.values()].flat(),matchPairs:groups};
      const coords=positions[name]={}, original=slots[name], physicalSlots=slots[name]={};
      const byId=new Map(sample.children.map(n=>[n.id,n]));
      const banks=new Set(sample.children.filter(n=>expanded.get(n.id).length>1));
      const obstacles=leaves(sample).filter(b=>!banks.has(b.branch));
      for(const n of sample.children)if(!banks.has(n)) {
        coords[n.id]=[n.x,n.y];physicalSlots[n.id]=original[n.id];
      }
      function bank(nodes,sites) {
        const old=F.bbox(nodes),o=nodes[0].orientation;
        const bounds=oriented(F.bbox(sites),o);
        const target=nearestFree({x:old.x+(old.w-bounds.w)/2,y:old.y+(old.h-bounds.h)/2,w:bounds.w,h:bounds.h},obstacles);
        for(const site of sites) {
          const b=oriented(site,o), frame=oriented({...site,x:0,y:0},o);
          const x=target.x+b.x-bounds.x,y=target.y+b.y-bounds.y;
          coords[site.id]=[x,y];physicalSlots[site.id]=[x-frame.x,y-frame.y,o];
          obstacles.push({x,y,w:b.w,h:b.h});
        }
        nodes.forEach(n=>banks.delete(n));
      }
      for(const [a,b] of groups) {
        const nodes=[byId.get(a),byId.get(b)], units=expanded.get(a);
        if(!nodes.every(n=>banks.has(n)) || nodes[0].orientation!==nodes[1].orientation || units.length%2)continue;
        bank(nodes,abba(units.map(s=>s.name),expanded.get(b).map(s=>s.name),...units[0].size));
      }
      for(const n of [...banks]) {
        const units=expanded.get(n.id),[w,h]=units[0].size;
        const cols=Math.min(units.length,Math.max(1,Math.round(n.spec.size[0]/w)));
        bank([n],units.map((s,i)=>({id:s.name,x:i%cols*w,y:Math.floor(i/cols)*h,w,h})));
      }
    }
    const model=SharedFloorplan.create({...data,cells},{revision:data.revision,masters:positions});
    if(!model.restore(slots))throw Error("Incomplete physical placement");
    return model;
  }
  function compatible(a,b) {
    if(a.master!==b.master)return false;
    if(isMos(a))return a.spec.mos.length===b.spec.mos.length && a.spec.mos.fingerWidth===b.spec.mos.fingerWidth;
    if(a.spec.unitArray || a.spec.capUnits)return a.spec.size[0]===b.spec.size[0] && a.spec.size[1]===b.spec.size[1];
    return a.hard || a.children.length>0;
  }
  function snap(layer,members,scale) {
    const moving=new Set(members), fixed=layer.children.filter(n=>!moving.has(n));
    let best=Infinity,offset=null;
    let mobileLeaves, fixedLeaves;
    function clearAt(dx,dy) {
      if(!mobileLeaves) {
        const physical=leaves(layer);
        mobileLeaves=physical.filter(r=>moving.has(r.branch));
        fixedLeaves=physical.filter(r=>!moving.has(r.branch));
      }
      return mobileLeaves.every(r=>{
        const placed={...r,x:r.x+dx,y:r.y+dy};
        return !fixedLeaves.some(f=>intersects(placed,f));
      });
    }
    for(const a of members)for(const b of fixed) {
      if(!compatible(a,b))continue;
      const tolerance=Math.min(8/scale,.32*Math.min(a.w,a.h,b.w,b.h));
      for(const horizontal of [true,false]) {
        const [u,v,du,dv]=horizontal?["x","y","w","h"]:["y","x","h","w"];
        for(const edge of [b[u]-a[du],b[u]+b[du]]) {
          const first=edge-a[u];
          if(Math.abs(first)>tolerance)continue;
          const align=[b[v]-a[v],b[v]+b[dv]-a[v]-a[dv]].sort((p,q)=>Math.abs(p)-Math.abs(q))[0];
          const second=Math.abs(align)<=tolerance?align:0;
          if(Math.min(a[v]+second+a[dv],b[v]+b[dv])-Math.max(a[v]+second,b[v])<=1e-6)continue;
          const distance=first*first+second*second;
          if(distance>=best)continue;
          const delta=horizontal?[first,second]:[second,first];
          if(!clearAt(...delta))continue;
          best=distance;offset=delta;
        }
      }
    }
    if(offset)for(const n of members){n.x+=offset[0];n.y+=offset[1];}
    return offset;
  }
  function matchReview(layer) {
    const confirmed=layer.def?.matchPairs || [];
    const pairs=confirmed.map(owners=>({owners,basis:"Pair confirmed in the design configuration"}));
    const sources=new Map(), seen=new Set();
    for(const n of layer.children) {
      if(!isMos(n) || seen.has(owner(n)))continue;
      seen.add(owner(n));
      const {S,B,G,D}=n.spec.deviceNets || n.spec.nets, m=n.spec.mos;
      if(!S || !B || !G || !D || S===G || D===G || S===B || /^(0|GND|VDD|VSS|AVDD18|AVSS)!?$/i.test(S))continue;
      const key=JSON.stringify([n.master,S,B,m.length,m.fingerWidth,m.fingers*m.copies]);
      if(!sources.has(key))sources.set(key,[]);
      sources.get(key).push(n);
    }
    for(const bank of sources.values()) {
      if(bank.length!==2)continue;
      const [p,q]=bank;
      if((p.spec.deviceNets || p.spec.nets).G===(q.spec.deviceNets || q.spec.nets).G || (p.spec.deviceNets || p.spec.nets).D===(q.spec.deviceNets || q.spec.nets).D || confirmed.some(ids=>ids.includes(owner(p))))continue;
      pairs.push({owners:bank.map(owner),basis:"Same type and size, shared source and body, different gates and drains; confirm matching intent against the circuit"});
    }
    return pairs.map(({owners:[a,b],basis})=>{
      const groups=[a,b].map(id=>layer.children.filter(n=>owner(n)===id));
      const members=groups.flat(), first=members[0],o=first.orientation;
      const other=leaves(layer).filter(r=>!members.includes(r.branch));
      const centroids=groups.map(bank=>[
        bank.reduce((s,n)=>s+n.x+n.w/2,0)/bank.length,bank.reduce((s,n)=>s+n.y+n.h/2,0)/bank.length]);
      const result={owners:[a,b],basis,gates:groups.map(bank=>(bank[0].spec.deviceNets || bank[0].spec.nets).G),centroids,
        centroidDistance:Math.hypot(centroids[0][0]-centroids[1][0],centroids[0][1]-centroids[1][1]),
        commonOrientation:members.every(n=>n.orientation===o),
        commonChannelAxis:members.every(n=>n.orientation%2===o%2)};
      if(groups[0].length%2)return {...result,pattern:"Odd number of units; check mirrored positions and edge environment",candidate:[]};
      const poses=new Map(members.map(n=>[n.path,n.orientation]));
      const pattern=abba(groups[0].map(n=>n.path),groups[1].map(n=>n.path),...first.spec.size);
      const frame=oriented(F.bbox(pattern),o), current=F.bbox(members);
      const target=nearestFree({x:current.x+(current.w-frame.w)/2,y:current.y+(current.h-frame.h)/2,w:frame.w,h:frame.h},other);
      return {...result,pattern:"ABBA / BAAB",
        candidate:pattern.map(site=>{
          const previous=poses.get(site.id),r=oriented(site,o);
          const orientation=previous%2===o%2?previous:compose(1,previous);
          return {path:site.id,x:target.x+r.x-frame.x,y:target.y+r.y-frame.y,orientation};
        })};
    });
  }
  return {create,owner,isMos,isLegalMosAbutment,channelAxes,leaves,overlapReport,abba,snap,matchReview};
})();
