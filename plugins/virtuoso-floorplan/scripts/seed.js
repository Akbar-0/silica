// Inspect a fresh physical model or apply a chat-reviewed initial placement before sharing it.
"use strict";
const fs=require("node:fs"), path=require("node:path");
const [, ,work, mode="inspect",arg]=process.argv;
if(!work || !["inspect","apply"].includes(mode))throw Error("Usage: node seed.js WORK inspect [instance-path] | WORK apply edits.json");
const dist=path.resolve(work,"dist");
for(const file of ["design","initial-plan","geometry","shared-layout","physical-layout"])require(path.join(dist,file+".js"));
const data=FLOORPLAN_DATA, logical=SharedFloorplan.create(data,INITIAL_FLOORPLAN);
const model=PhysicalLayout.create(data,logical);
if(INITIAL_FLOORPLAN.physical && !model.restore(INITIAL_FLOORPLAN.physical))throw Error("Incompatible saved initial placement");
const samples=new Map();
for(const n of model.all.values())if(!n.hard && n.children.length && !samples.has(n.master))samples.set(n.master,n);
if(mode==="inspect"){
  if(!arg)console.log(JSON.stringify([...samples.values()].map(n=>({master:n.master,path:n.path,blocks:n.children.length}))));
  else{
    const layer=model.all.get(arg);
    if(!layer || layer.hard || !layer.children.length)throw Error("Expected an editable instance path");
    console.log(JSON.stringify({master:layer.master,layer:layer.path,blocks:layer.children.map(n=>({
      id:n.id,owner:PhysicalLayout.owner(n),master:n.master,kind:n.kind,nets:n.spec.nets,deviceNets:n.spec.deviceNets,
      mos:n.spec.mos,x:n.x,y:n.y,w:n.w,h:n.h,orientation:n.orientation})),
      matches:PhysicalLayout.matchReview(layer),overlaps:PhysicalLayout.overlapReport(layer).pairs}));
  }
}else{
  const edits=JSON.parse(fs.readFileSync(arg,"utf8").replace(/^\uFEFF/,""));
  const applied=new Set();
  for(const {master,moves} of edits){
    const layer=samples.get(master);
    if(!layer || applied.has(master) || !Array.isArray(moves))throw Error("Invalid or repeated editable master: "+master);
    applied.add(master);
    const seen=new Set();
    for(const {id,x,y,orientation} of moves){
      const n=layer.children.find(c=>c.id===id);
      if(!n || seen.has(id) || !Number.isFinite(x) || !Number.isFinite(y))throw Error("Invalid move in "+master);
      seen.add(id);
      if(orientation!==undefined){
        if(!Number.isInteger(orientation)||orientation<0||orientation>7)throw Error("Invalid orientation");
        n.orientation=orientation;
      }
      n.x=x;n.y=y;
    }
    model.commit(layer);
  }
  for(const layer of samples.values())if(PhysicalLayout.overlapReport(layer).pairs.length)
    throw Error("Overlapping physical leaves in "+layer.master+"; initial placement has not been saved");
  const out=path.join(dist,"initial-plan.js"),temp=out+"."+process.pid+".tmp";
  fs.writeFileSync(temp,"globalThis.INITIAL_FLOORPLAN = "+JSON.stringify({...INITIAL_FLOORPLAN,physical:model.state()})+";\n",{flag:"wx"});
  fs.renameSync(temp,out);
  console.log("Saved reviewed initial placement for "+applied.size+" masters");
}
