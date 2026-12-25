"use strict";
globalThis.PlacementReview=(()=>{
  function revisedSeed(base,review) {
    if(base?.revision!==review?.revision || !review)return base;
    const masters={...base.masters};
    for(const [name,patch] of Object.entries(review.positions))
      masters[name]={...masters[name],...patch};
    return {...base,masters};
  }
  // Untouched masters adopt the reviewed seed. Keep the complete internal
  // arrangement of a hand-edited master, including placements of its neighbours.
  function upgrade(saved,oldSeed,newSeed) {
    const result=JSON.parse(JSON.stringify(newSeed));
    for(const [name,initial] of Object.entries(oldSeed)) {
      const draft=saved?.[name];
      if(!draft)continue;
      const modified=Object.entries(initial).some(([id,p])=>
        !Array.isArray(draft[id]) || p.some((v,i)=>Math.abs(draft[id][i]-v)>1e-7));
      if(modified)result[name]=draft;
    }
    return result;
  }
  function classifyDummy(kind,nets={}) {
    if(!nets)return null;
    const wired=v=>typeof v==="string" && v.trim().length>0;
    if(kind==="res" || kind==="idealR") {
      if(wired(nets.PLUS) && nets.PLUS===nets.MINUS)
        return {status:"shorted",label:"Dummy resistor",reason:"PLUS = MINUS = "+nets.PLUS};
      return null;
    }
    if(kind!=="nmos" && kind!=="pmos")return null;
    const {D,G,S,B}=nets;
    if(![D,G,S,B].every(wired))return null;
    if(S===B && S===G) {
      if(D===S)return {status:"shorted",label:"Dummy MOS",reason:"D = G = S = B = "+S};
      return {status:"gate-tied",label:"Off-state dummy",reason:"S = G = B = "+S+", D = "+D+"; check the drain load before placement"};
    }
    if(D===S && S===B)
      return {status:"capacitive",label:"MOS capacitor candidate",reason:"D = S = B = "+S+", G = "+G+"; keep the gate load and confirm its purpose"};
    return null;
  }
  // Report each schematic instance once even when the layout has many fingers.
  function dummyDevices(items) {
    return items.flatMap(item=>{
      const role=classifyDummy(item.kind,item.deviceNets || item.nets);
      return role?[{owner:item.name,...role}]:[];
    });
  }
  function metrics(blocks,devices=[]) {
    const nets=new Map(), digital=blocks.filter(b=>b.kind==="standard");
    const shorted=new Set(devices.filter(d=>d.status==="shorted").map(d=>d.owner));
    for(const b of blocks) {
      const pins=b.nets || {}, signals=new Set(Object.values(pins));
      if(shorted.size && shorted.has(b.owner || b.path.split("/").pop()))
        signals.delete((b.deviceNets || pins).PLUS ?? (b.deviceNets || pins).S);
      for(const net of signals) {
        if(/^(?:0|GND|VSS|VDD|VSSA|VDDA|VDDD|VSSD|GNDA|GNDD|AVDD18|AVSS)!?$/i.test(net))continue;
        if(!nets.has(net))nets.set(net,[]);
        nets.get(net).push([b.x+b.w/2,b.y+b.h/2]);
      }
    }
    let hpwl=0,count=0;
    for(const pins of nets.values()) {
      if(pins.length<2)continue;
      const xs=pins.map(p=>p[0]),ys=pins.map(p=>p[1]);
      hpwl+=Math.max(...xs)-Math.min(...xs)+Math.max(...ys)-Math.min(...ys);count++;
    }
    const box=Floorplan.bbox(blocks),db=digital.length?Floorplan.bbox(digital):null;
    return {width:box.w,height:box.h,signalHpwl:Math.round(hpwl*100)/100,signalNetCount:count,
      standardCells:digital.length,standardCellRows:new Set(digital.map(b=>Math.round(b.y*1000))).size,
      standardCellBox:db?[db.w,db.h]:null};
  }
  function inspect(blocks,notes,devices=[]) {
    const current=metrics(blocks,devices), reference=metrics(blocks.map(b=>{
      const [x,y,w,h]=b.initial;
      return {...b,x,y,w,h};
    }),devices);
    const observations=[];
    if(current.standardCells>=6 && current.standardCellRows===1 && current.standardCellBox[0]>4*current.standardCellBox[1])
      observations.push("Many standard cells sit in one long row. Check drive loads, the mixed-signal boundary, and functional groups that could be folded.");
    if(reference.signalHpwl>0 && current.signalHpwl>reference.signalHpwl*1.2)
      observations.push("Total center-based signal HPWL is more than 20% above the initial reference placement. Check for connections that take long detours.");
    return {current,reference,observations,referenceIntent:notes || "",
      wireMetric:"HPWL (µm) of non-supply nets, estimated from the centers of instances in the same layer. Shorted dummy terminals are excluded from signal wirelength. Separate body terminals, off-device drains, and suspected MOS capacitor loads are kept."};
  }
  const intent="Read userGuidance and agentRules first, then adjust only devices within the current scope. Apply this round's guidance using the current coordinates and selection, and state the result or the specific conflict in the reply. Identify edge devices from the terminal evidence in dummyDevices, and check device model, unit size, parent array, and the environment on both sides before placing them symmetrically. Keep the drain loads of off devices and the gate loads of suspected MOS capacitors; never infer a matching group from shorted terminals alone. Organize functional regions and digital rows by signal flow, feedback, bias, and supply domains; face connected pins toward each other and isolate clocks from high-impedance nodes. Budget well spacing, single/dual/outer guard rings, wide power trunks, and via arrays using the PDK and measured PCells. Verify matchGroups per finger against G/D/S/B, loads, and polarity to exclude distinct roles such as common-mode sensors before checking ratios, centroids, edges, and pin symmetry. Preserve manual anchors and check underlying devices, guard rings, ports, metal blockages, and routing channels whenever subcell envelopes overlap; never judge a conflict or a pass from the envelopes alone.";
  return {revisedSeed,upgrade,inspect,metrics,classifyDummy,dummyDevices,intent};
})();
