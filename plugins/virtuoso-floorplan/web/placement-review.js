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
        return {status:"shorted",label:"Dummy 电阻",reason:"PLUS = MINUS = "+nets.PLUS};
      return null;
    }
    if(kind!=="nmos" && kind!=="pmos")return null;
    const {D,G,S,B}=nets;
    if(![D,G,S,B].every(wired))return null;
    if(S===B && S===G) {
      if(D===S)return {status:"shorted",label:"Dummy MOS",reason:"D = G = S = B = "+S};
      return {status:"gate-tied",label:"关断型 Dummy",reason:"S = G = B = "+S+"，D = "+D+"，摆放前核对漏端负载"};
    }
    if(D===S && S===B)
      return {status:"capacitive",label:"MOS 电容候选",reason:"D = S = B = "+S+"，G = "+G+"，保留栅端负载并复核用途"};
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
      observations.push("多个标准单元集中于一条长行，请核对驱动负载、混合信号边界及可折返的功能组。");
    if(reference.signalHpwl>0 && current.signalHpwl>reference.signalHpwl*1.2)
      observations.push("当前信号网中心半周长总和比参考初排高出 20% 以上，请检查绕远的连线。");
    return {current,reference,observations,referenceIntent:notes || "",
      wireMetric:"使用同层实例中心估计非电源网 HPWL（µm），略去 dummy 短接端对信号线长的贡献。保留独立体端、关断管漏端与疑似 MOS 电容负载。"};
  }
  const intent="仅在本轮摆放范围内调整器件。按主信号、反馈、偏置和实际电源域安排功能区与数字行，优先让相连端口相向，隔离时钟与高阻节点。按 PDK 和实测 PCell 预留井距、单环或双环、外环、宽电源干线及过孔阵。matchGroups 中的匹配候选要沿网表逐指核对 G/D/S/B、负载和极性，排除共模检测等不同功能支路，再检查匹配比、重心、两侧边缘及端口对称性。保留手摆锚点。模块外框重叠时展开检查底层器件、护环、端口、金属阻挡和布线通道，不能仅按外框判定冲突或通过。";
  const roundIntent="先读 userGuidance，结合当前坐标和选区落实本轮摆放意见，在回复中说明执行结果或具体冲突。按 dummyDevices 的端子证据辨认边缘器件，核对工艺型号、单元尺寸、所属阵列和两侧环境后再对称摆放。保留关断管的漏端负载及疑似 MOS 电容的栅端负载，不能仅凭短接推定所属匹配组。";
  const intentEn="Read userGuidance and agentRules first, then adjust only devices within the current scope. Organize functional regions and digital rows by signal flow, feedback, bias, and supply domains; face connected pins toward each other and isolate clocks from high-impedance nodes. Budget well spacing, single/dual/outer guard rings, wide power trunks, and via arrays using the PDK and measured PCells. Verify matchGroups per finger against G/D/S/B, loads, and polarity to exclude distinct roles such as common-mode sensors before checking ratios, centroids, edges, and pin symmetry. Preserve manual anchors and check underlying devices, guard rings, ports, metal blockages, and routing channels whenever subcell envelopes overlap.";
  function getIntent(lang) { return lang==="en"?intentEn:(roundIntent+intent); }
  return {revisedSeed,upgrade,inspect,metrics,classifyDummy,dummyDevices,intent:roundIntent+intent,getIntent};
})();
