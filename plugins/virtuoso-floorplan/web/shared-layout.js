"use strict";
globalThis.SharedFloorplan=(()=>{
  const F=Floorplan;
  // Pose codes use a horizontal reflection followed by clockwise quarter turns.
  function compose(outer,inner) {
    const turns=(outer%4+(outer>=4 ? -1 : 1)*(inner%4)+4)%4;
    return turns+4*Number((outer>=4)!==(inner>=4));
  }
  function point(x,y,o) {
    if(o>=4)x=-x;
    switch(o%4) {
      case 1:return [-y,x];
      case 2:return [-x,-y];
      case 3:return [y,-x];
      default:return [x,y];
    }
  }
  function oriented(b,o) {
    if(!o)return {x:b.x,y:b.y,w:b.w,h:b.h};
    const [x,y]=point(b.x,b.y,o), [dx,dy]=point(b.w,b.h,o);
    return {x:x+Math.min(0,dx),y:y+Math.min(0,dy),w:Math.abs(dx),h:Math.abs(dy)};
  }
  const validPose=p=>Array.isArray(p) && p.length===3 && p.every(Number.isFinite) &&
    Number.isInteger(p[2]) && p[2]>=0 && p[2]<8;
  const samePose=(a,b)=>Math.abs(a[0]-b[0])<1e-7 && Math.abs(a[1]-b[1])<1e-7 && a[2]===b[2];
  function create(data,seed,legacyPadding=false) {
    const {root,all}=F.expand(data,seed,legacyPadding), masters=new Map();
    // A postorder walk puts a called master before every master that uses it.
    function index(n) {
      if(!n.children.length || n.hard)return;
      for(const child of n.children)index(child);
      let m=masters.get(n.master);
      if(!m) {
        m={uses:[],slots:new Map(),box:{x:n.ox,y:n.oy,w:n.w,h:n.h}};
        masters.set(n.master,m);
      }
      m.uses.push(n);
    }
    index(root);
    function localBox(n) {
      const m=masters.get(n.master);
      if(m)return m.box;
      const [w,h]=n.hard?n.def.layout:(n.spec.size || [n.w,n.h]);
      return {x:0,y:0,w,h};
    }
    function readPose(n) {
      const b=oriented(localBox(n),n.orientation);
      return [n.x-b.x,n.y-b.y,n.orientation];
    }
    for(const m of masters.values()) {
      for(const child of m.uses[0].children)m.slots.set(child.id,readPose(child));
    }
    function state() {
      return Object.fromEntries([...masters].map(([name,m])=>
        [name,Object.fromEntries([...m.slots].map(([id,p])=>[id,[...p]]))]));
    }
    let generation=0;
    function reflow() {
      generation++;
      for(const m of masters.values()) {
        const sample=m.uses[0];
        for(const child of sample.children) {
          const [tx,ty,o]=m.slots.get(child.id), b=oriented(localBox(child),o);
          child.x=tx+b.x; child.y=ty+b.y;
          child.w=b.w; child.h=b.h; child.orientation=o;
        }
        F.measure(sample);
        m.box={x:sample.ox,y:sample.oy,w:sample.w,h:sample.h};
        // Paths, parent pointers and electrical connections belong to the use.
        // Only the projection of the master's geometry is copied into each view.
        for(const n of m.uses.slice(1)) {
          n.ox=m.box.x; n.oy=m.box.y;
          n.children.forEach((c,i)=>{
            const src=sample.children[i];
            c.x=src.x; c.y=src.y; c.w=src.w; c.h=src.h; c.orientation=src.orientation;
          });
        }
      }
    }
    function restore(values) {
      if(!values || typeof values!=="object" || Array.isArray(values))return false;
      for(const [name,m] of masters) {
        if(!values[name] || [...m.slots.keys()].some(id=>!validPose(values[name][id])))return false;
      }
      for(const [name,m] of masters)for(const id of m.slots.keys())m.slots.set(id,[...values[name][id]]);
      reflow();return true;
    }
    function commit(layer) {
      const m=masters.get(layer.master);
      if(!m)return;
      for(const n of layer.children)m.slots.set(n.id,readPose(n));
      reflow();
    }
    function transformGroup(nodes,op) {
      if(!nodes.length)return;
      const parent=nodes[0].parent;
      if(!parent || parent.hard || nodes.some(n=>n.parent!==parent || !n.w || !n.h))return;
      const box=F.bbox(nodes), cx=box.x+box.w/2, cy=box.y+box.h/2;
      const operation={clockwise:1,horizontal:4,vertical:6}[op];
      for(const n of nodes) {
        const [dx,dy]=F.project(n.x+n.w/2-cx,n.y+n.h/2-cy,op);
        n.orientation=compose(operation,n.orientation);
        const b=oriented(localBox(n),n.orientation);
        n.x=cx+dx-b.w/2; n.y=cy+dy-b.h/2;
      }
      commit(parent);
    }
    function preview(parent,child) {
      const frame=oriented(localBox(parent),parent.orientation);
      const b=oriented(child,parent.orientation);
      return {...b,x:b.x-frame.x,y:b.y-frame.y};
    }

    const uses=n=>(masters.get(n.master)?.uses || []).map(use=>use.path);
    return {root,all,localBox,commit,transformGroup,preview,state,restore,uses,get generation(){return generation;}};
  }
  return {create,compose,oriented};
})();
