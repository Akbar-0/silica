/* Netlist expansion, initial geometry and rectangle operations. */
globalThis.Floorplan = (() => {
  const kinds = {
    analog: ["Analog Core", "#61d1bc"], digital: ["Digital Control", "#88aef0"],
    bias: ["Bias / CMFB", "#e5bc78"], buffer: ["Buffer", "#d49ab7"],
    register: ["Register", "#a99fe6"], standard: ["Std Cell", "#88aef0"],
    nmos: ["NMOS", "#71cabc"], pmos: ["PMOS", "#c6a2da"],
    cap: ["PDK Cap", "#92bdee"], res: ["PDK Res", "#dbb47d"],
    idealC: ["Ideal Cap", "#8eaad9"], idealR: ["Ideal Res", "#c5ad89"],
    unknown: ["Uncalibrated", "#a3aab5"], probe: ["Probe", "#a1adb5"], module: ["Analog Block", "#86bab0"]
  };
  const short = (s) => s.split("/").pop();
  const byName = (a,b) => a.id.localeCompare(b.id,"en",{numeric:true});
  function kind(spec) {
    if (spec.kind) return spec.kind;
    return "module";
  }
  function group(n) {
    return {module:0,standard:1,pmos:2,nmos:3,res:4,cap:5}[n.kind] ?? 6;
  }
  function netSet(n) {
    return new Set(Object.values(n.spec.nets || {}).filter(s => !/^(?:VSS|VDD|GND|VDDA|VDDD|GNDA|GNDD|AVDD18|AVSS|0)$/i.test(s)));
  }
  function ordered(list) {
    const groups = new Map();
    for (const n of list) {
      const key = group(n);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(n);
    }
    const out = [];
    for (const key of [...groups.keys()].sort((a,b)=>a-b)) {
      const pool = groups.get(key).sort(byName);
      while (pool.length) {
        let best = 0, score = -1;
        const prev = out.length ? out[out.length - 1] : undefined;
        if (prev) {
          for (let i=0; i<pool.length; i++) {
            let common = 0;
            for (const net of pool[i].signals) if (prev.signals.has(net)) common++;
            if (common > score) { best=i; score=common; }
          }
        }
        out.push(pool.splice(best,1)[0]);
      }
    }
    return out;
  }
  function bbox(children) {
    if(!children.length)return {x:0,y:0,w:0,h:0};
    const x = Math.min(...children.map(n=>n.x)), y = Math.min(...children.map(n=>n.y));
    return {x,y,w:Math.max(...children.map(n=>n.x+n.w))-x,h:Math.max(...children.map(n=>n.y+n.h))-y};
  }
  function measure(n) {
    if (!n.children.length || n.hard) return;
    const blocks = n.children.filter(c=>c.w>0 && c.h>0);
    if (!blocks.length) { n.w=n.h=0; return; }
    const b = bbox(blocks);
    n.ox=b.x; n.oy=b.y; n.w=b.w; n.h=b.h;
  }
  function shelf(list, width, gap) {
    let x=0, y=0, row=0;
    for (const n of list) {
      if (x && x+n.w>width+1e-7) { x=0; y+=row+gap; row=0; }
      n.x=x; n.y=y; x+=n.w+gap; row=Math.max(row,n.h);
    }
  }
  function place(n) {
    const blocks=n.children.filter(c=>c.w>0 && c.h>0);
    if (!blocks.length || n.hard) return;
    const list=ordered(blocks);
    const area=list.reduce((s,c)=>s+c.w*c.h,0);
    const target=Math.sqrt(area*1.45);
    const gap=Math.min(Math.sqrt(area/blocks.length)*.065,3);
    // Test row breaks without changing the electrical/functional order.
    let bestScore=Infinity, best=[];
    for (const ratio of [.7,.85,1,1.15,1.3,1.55]) {
      shelf(list,Math.max(target*ratio,...list.map(c=>c.w)),gap);
      const box=bbox(list);
      const score=box.w*box.h*(1+.18*Math.abs(Math.log(box.w/box.h/1.4)));
      if (score<bestScore) { bestScore=score; best=list.map(c=>[c.x,c.y]); }
    }
    list.forEach((c,i)=>{[c.x,c.y]=best[i];});
    measure(n);
  }
  // Orientation encodes a left/right mirror followed by 0..3 clockwise turns.
  // The canvas uses positive y down. Pose is relative to the initial drawing.
  function project(dx,dy,op) {
    if (op==="clockwise") return [-dy,dx];
    if (op==="horizontal") return [-dx,dy];
    if (op==="vertical") return [dx,-dy];
    throw Error("Unknown layout transform");
  }
  function setOrientation(n, code) {
    n.orientation=code;
    const source=n.hard?n.def.layout:n.spec.size;
    if (source) {
      const swap=code%2===1;
      n.w=source[swap?1:0]; n.h=source[swap?0:1];
    }
  }
  function expand(data, seed=globalThis.INITIAL_FLOORPLAN, legacyPadding=false) {
    const all=new Map();
    function make(spec,parent) {
      const id=spec.name, path=parent ? parent.path+"/"+id : id;
      const def=data.cells[spec.master], k=def?.hard?"standard":kind(spec);
      const n={id,path,parent,master:spec.master,kind:k,spec,def,x:0,y:0,ox:0,oy:0,w:0,h:0,orientation:0,
        children:[],legacyPadding,hard:k==="standard" && !!def?.layout,signals:new Set()};
      all.set(path,n); n.signals=netSet(n);
      if (def) n.children=def.items.map(item=>make(item,n));
      if (n.hard) {
        [n.w,n.h]=def.layout;
        // The hard cell exterior is measured. Its transistor view is a logical
        // diagram, independent of its physical boundary and never editable.
        shelf(n.children,Math.sqrt(n.children.reduce((a,c)=>a+c.w*c.h,0)*1.5),.25);
      } else if (def) {
        if(seed?.revision===data.revision && seed.masters[spec.master]) {
          for(const c of n.children)[c.x,c.y]=seed.masters[spec.master][c.id];
          measure(n);
        } else place(n);
      }
      else [n.w,n.h]=spec.size;
      return n;
    }
    const root=make({name:short(data.top),master:data.top,nets:{}},null);
    return {root,all};
  }
  return {expand,measure,bbox,kinds,short,setOrientation,project};
})();
