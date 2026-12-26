"use strict";
// Generic recursive cross-hierarchy routing & configurable DRC pre-checker.
const fs = require("node:fs");
const path = require("node:path");
const { loadWorkspace } = require("./engine.js");

const DEFAULT_RULES = {
  minWidth: { M1: 0.20, M2: 0.24, M3: 0.24, M4: 0.28, M5: 0.36, M6: 1.50 },
  minSpacing: { M1: 0.20, M2: 0.24, M3: 0.24, M4: 0.28, M5: 0.36, M6: 1.50 },
  viaSize: { VIA12: 0.22, VIA23: 0.22, VIA34: 0.22, VIA45: 0.22, VIA56: 0.36 },
  viaSpacing: { VIA12: 0.24, VIA23: 0.24, VIA34: 0.24, VIA45: 0.24, VIA56: 0.36 },
  viaEnclosure: { M1: 0.05, M2: 0.05, M3: 0.05, M4: 0.05, M5: 0.05, M6: 0.30 },
  tolerance: 1e-4
};

function loadRules(rulesPath, workDist) {
  let user = null;
  if (rulesPath) {
    user = JSON.parse(fs.readFileSync(rulesPath, "utf8").replace(/^\uFEFF/, ""));
    if (user.metal_rules) user = user.metal_rules;
  } else if (workDist) {
    const sc = path.join(workDist, "signoff-config.json");
    if (fs.existsSync(sc)) {
      const parsed = JSON.parse(fs.readFileSync(sc, "utf8").replace(/^\uFEFF/, ""));
      if (parsed && parsed.metal_rules) user = parsed.metal_rules;
    }
  }
  if (!user) return DEFAULT_RULES;
  return {
    minWidth: { ...DEFAULT_RULES.minWidth, ...(user.minWidth || {}) },
    minSpacing: { ...DEFAULT_RULES.minSpacing, ...(user.minSpacing || {}) },
    viaSize: { ...DEFAULT_RULES.viaSize, ...(user.viaSize || {}) },
    viaSpacing: { ...DEFAULT_RULES.viaSpacing, ...(user.viaSpacing || {}) },
    viaEnclosure: { ...DEFAULT_RULES.viaEnclosure, ...(user.viaEnclosure || {}) },
    // Optional: these run only when the process profile supplies them.
    grid: user.grid || null,
    minArea: user.minArea || null,
    minJog: user.minJog || null,
    gateContacts: Boolean(user.gateContacts),
    tolerance: user.tolerance ?? DEFAULT_RULES.tolerance
  };
}

function transformPoint(x, y, o) {
  let tx = o >= 4 ? -x : x;
  let ty = y;
  const r = o % 4;
  if (r === 1) return [-ty, tx];
  if (r === 2) return [-tx, -ty];
  if (r === 3) return [ty, -tx];
  return [tx, ty];
}

function transformRect(x0, y0, x1, y1, tx, ty, o) {
  const [ax, ay] = transformPoint(x0, y0, o);
  const [bx, by] = transformPoint(x1, y1, o);
  return [
    Math.min(ax, bx) + tx,
    Math.min(ay, by) + ty,
    Math.max(ax, bx) + tx,
    Math.max(ay, by) + ty
  ];
}

function boxGap(a, b) {
  const dx = Math.max(0, Math.max(a[0] - b[2], b[0] - a[2]));
  const dy = Math.max(0, Math.max(a[1] - b[3], b[1] - a[3]));
  if (dx === 0 && dy === 0) return -Math.min(Math.min(a[2], b[2]) - Math.max(a[0], b[0]), Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  return Math.hypot(dx, dy);
}

function resolveNet(localNet, netMap, prefix) {
  if (netMap && Object.hasOwn(netMap, localNet)) return netMap[localNet];
  return prefix ? `${prefix}/${localNet}` : localNet;
}

const SUPPLY_NET = /^(?:[AD]?V(?:DD|SS)[A-Z0-9_]*|[AD]?GND[A-Z0-9_]*|VCC|VEE|0)!?$/i;

// Supplies are often global rather than wired through a pin. Treat an unmapped
// supply name as the same net everywhere, so equal supplies do not look shorted.
function resolveRingNet(localNet, netMap, prefix) {
  if (netMap && Object.hasOwn(netMap, localNet)) return netMap[localNet];
  if (SUPPLY_NET.test(String(localNet || ""))) return localNet;
  return resolveNet(localNet, netMap, prefix);
}

// A ring is a frame: four bars between its outer and inner boxes.
function ringBars([ox0, oy0, ox1, oy1], [ix0, iy0, ix1, iy1]) {
  return [[ox0, oy0, ox1, iy0], [ox0, iy1, ox1, oy1], [ox0, iy0, ix0, iy1], [ix1, iy0, ox1, iy1]]
    .filter(b => b[2] > b[0] && b[3] > b[1]);
}

// Deepest overlap between two sets of boxes, as { depth, box }, or null.
function deepestOverlap(as, bs, tol) {
  let best = null;
  for (const a of as) for (const b of bs) {
    const box = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
    const depth = Math.min(box[2] - box[0], box[3] - box[1]);
    if (depth > tol && (!best || depth > best.depth)) best = { depth, box };
  }
  return best;
}

// A contact between M1 and the gate poly, listed in `vias` like any other cut.
const GATE_CONTACT = /^(?:M1_PO|PO_M1|CO_PO|POCO)$/i;

function touching(a, b, tol) {
  return Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > -tol && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > -tol;
}

function clusterRects(items, tol) {
  const left = items.slice(), out = [];
  while (left.length) {
    const group = [left.pop()];
    for (let i = 0; i < group.length; i++) {
      for (let j = left.length - 1; j >= 0; j--) {
        if (touching(group[i].rect, left[j].rect, tol)) group.push(...left.splice(j, 1));
      }
    }
    out.push(group);
  }
  return out;
}

// Area and boundary corners of a union of rectangles, by coordinate compression.
function unionShape(rects) {
  const key = v => Math.round(v * 1e5) / 1e5;
  const xs = [...new Set(rects.flatMap(r => [key(r[0]), key(r[2])]))].sort((a, b) => a - b);
  const ys = [...new Set(rects.flatMap(r => [key(r[1]), key(r[3])]))].sort((a, b) => a - b);
  const filled = (i, j) => i >= 0 && j >= 0 && i < xs.length - 1 && j < ys.length - 1 &&
    rects.some(r => key(r[0]) <= xs[i] && key(r[2]) >= xs[i + 1] && key(r[1]) <= ys[j] && key(r[3]) >= ys[j + 1]);
  let area = 0;
  for (let i = 0; i < xs.length - 1; i++) for (let j = 0; j < ys.length - 1; j++) {
    if (filled(i, j)) area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]);
  }
  const edges = [];
  const run = (outer, inner, side, make) => {
    for (let a = 0; a < outer.length; a++) {
      let start = null, last = 0;
      for (let b = 0; b <= inner.length - 1; b++) {
        const s = b < inner.length - 1 ? side(a, b) : 0;
        if (s !== last) {
          if (last) edges.push(make(outer[a], inner[start], inner[b]));
          start = b; last = s;
        }
      }
    }
  };
  run(ys, xs, (j, i) => (filled(i, j) ? 1 : 0) - (filled(i, j - 1) ? 1 : 0), (y, x0, x1) => ({ ends: [[x0, y], [x1, y]], len: x1 - x0 }));
  run(xs, ys, (i, j) => (filled(i, j) ? 1 : 0) - (filled(i - 1, j) ? 1 : 0), (x, y0, y1) => ({ ends: [[x, y0], [x, y1]], len: y1 - y0 }));
  const corners = new Map();
  for (const e of edges) for (const p of e.ends) {
    const k = p.join(",");
    if (!corners.has(k)) corners.set(k, { p, lens: [] });
    corners.get(k).lens.push(e.len);
  }
  return { area, corners: [...corners.values()] };
}

function flattenRouting(model, routingPlan, node, tx, ty, outerO, netMap, prefix, outMetals, outVias, outRings, outDevices, outContacts) {
  const rt = routingPlan?.masters?.[node.master];
  if (rt) {
    for (const seg of rt.wires || []) {
      const [layer, localNet, x0, y0, x1, y1, width, role = "sig"] = seg;
      const hw = width * 0.5;
      const rx0 = Math.min(x0, x1) - hw;
      const ry0 = Math.min(y0, y1) - hw;
      const rx1 = Math.max(x0, x1) + hw;
      const ry1 = Math.max(y0, y1) + hw;
      const rect = transformRect(rx0, ry0, rx1, ry1, tx, ty, outerO);
      outMetals.push({
        layer,
        net: resolveNet(localNet, netMap, prefix),
        rect,
        width,
        role,
        source: prefix || node.id
      });
    }
    for (const v of rt.vias || []) {
      const [vtype, localNet, vx, vy, vszRaw] = v;
      const [px, py] = transformPoint(vx, vy, outerO);
      (GATE_CONTACT.test(String(vtype)) ? outContacts : outVias).push({
        vtype,
        net: resolveNet(localNet, netMap, prefix),
        x: px + tx,
        y: py + ty,
        size: Number.isFinite(vszRaw) ? vszRaw : null,
        source: prefix || node.id
      });
    }
  }
  for (const gr of rt?.guardRings || []) {
    if (!Array.isArray(gr?.outer) || !Array.isArray(gr?.inner)) continue;
    outRings.push({
      id: prefix ? `${prefix}/${gr.id}` : gr.id,
      type: gr.type,
      net: resolveRingNet(gr.net, netMap, prefix),
      source: prefix || node.id,
      bars: ringBars(gr.outer, gr.inner).map(b => transformRect(...b, tx, ty, outerO))
    });
  }
  if (node.hard || !node.children.length) return;
  for (const child of node.children) {
    if ((!child.children.length || child.hard) && child.w > 0 && child.h > 0) {
      outDevices.push({
        id: prefix ? `${prefix}/${child.id}` : child.id,
        source: prefix || node.id,
        gate: rt && /^[np]mos$/.test(child.kind || "") ? resolveNet((child.spec?.deviceNets || {}).G, netMap, prefix) : null,
        rect: transformRect(child.x, child.y, child.x + child.w, child.y + child.h, tx, ty, outerO)
      });
    }
    if (!child.children.length || child.hard) continue;
    const childO = SharedFloorplan.compose(outerO, child.orientation);
    const childLocal = model.localBox(child);
    const orientedChild = SharedFloorplan.oriented(childLocal, child.orientation);
    // Child local origin in parent frame is (child.x - orientedChild.x, child.y - orientedChild.y)
    const cxLocal = child.x - orientedChild.x;
    const cyLocal = child.y - orientedChild.y;
    const [dx, dy] = transformPoint(cxLocal, cyLocal, outerO);
    const childNetMap = {};
    for (const [pin, parentLocalNet] of Object.entries(child.spec.nets || {})) {
      childNetMap[pin] = resolveNet(parentLocalNet, netMap, prefix);
    }
    const childPrefix = prefix ? `${prefix}/${child.id}` : child.id;
    flattenRouting(model, routingPlan, child, tx + dx, ty + dy, childO, childNetMap, childPrefix, outMetals, outVias, outRings, outDevices, outContacts);
  }
}

function auditWorkspace(workDir, rulesPath, targetMaster) {
  const { dist, model } = loadWorkspace(workDir);
  const rtFile = path.join(dist, "routing-plan.js");
  if (!fs.existsSync(rtFile)) {
    return { ok: true, routedMasters: 0, checks: {}, violations: [] };
  }
  delete require.cache[require.resolve(rtFile)];
  require(rtFile);
  const routingPlan = globalThis.ROUTING_PLAN || globalThis.GEMINI_ROUTING_PLAN || { masters: {} };
  const rules = loadRules(rulesPath, dist);
  const tol = rules.tolerance;

  const rootNode = targetMaster
    ? [...model.all.values()].find(n => n.master === targetMaster && !n.hard)
    : model.root;
  if (!rootNode) throw new Error("Target master not found: " + targetMaster);

  const metals = [];
  const vias = [];
  const rings = [];
  const devices = [];
  const contacts = [];
  flattenRouting(model, routingPlan, rootNode, 0, 0, 0, null, "", metals, vias, rings, devices, contacts);

  // Inject calibrated device-internal metal plate blockages (e.g. MIM capacitor M5 bottom / M6 top plates)
  const calFile = path.join(dist, "pcell-calibration.json");
  const pcellCal = fs.existsSync(calFile) ? JSON.parse(fs.readFileSync(calFile, "utf8").replace(/^\uFEFF/, "")) : null;
  const calVariants = pcellCal?.variants || {};
  let devicePlateCount = 0;
  for (const child of rootNode.children || []) {
    const calKey = child.spec?.pcellCal;
    const cal = calKey && calVariants[calKey];
    if (!cal || !cal.internalMetalBlockages?.length) continue;
    const cw = child.w, ch = child.h;
    const [rw, rh] = cal.realSize || [cw, ch];
    for (const blk of cal.internalMetalBlockages) {
      if (!blk.layer || !blk.webLocalBox) continue;
      const [bx0, by0, bx1, by1] = blk.webLocalBox;
      // Rotate local box within [0..rw, 0..rh] into child's oriented frame and shift by (child.x, child.y)
      const pts = [[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]].map(([px, py]) => {
        const [rx, ry] = transformPoint(px - rw / 2, py - rh / 2, child.orientation || 0);
        return [rx + child.x + cw / 2, ry + child.y + ch / 2];
      });
      const rect = [
        Math.min(...pts.map(p => p[0])),
        Math.min(...pts.map(p => p[1])),
        Math.max(...pts.map(p => p[0])),
        Math.max(...pts.map(p => p[1])),
      ];
      const net = (blk.terminal && child.spec?.nets?.[blk.terminal]) || `${child.id}/${blk.terminal || blk.layer}`;
      metals.push({
        layer: blk.layer,
        net,
        rect,
        width: Math.min(rect[2] - rect[0], rect[3] - rect[1]),
        role: "device_plate",
        source: child.id
      });
      devicePlateCount++;
    }
  }

  const violations = [];
  const advisories = [];
  const counts = {
    width: 0, short: 0, spacing: 0, viaSpacing: 0, viaEnclosure: 0,
    crossHierarchyShort: 0, devicePlateShort: 0, openNet: 0, floatingDrop: 0, guardRingShort: 0, guardRingBlock: 0, offGrid: 0, minArea: 0, importedInternal: 0
  };
  const advisoryCounts = {
    viaEnclosureMargin: 0, viaOrientation: 0, transitionAlignment: 0, lCornerStub: 0, underfilledViaOverlap: 0,
    guardRingOverlap: 0, guardRingDevice: 0, smallJog: 0, minAreaAtDevice: 0, gateContactMissing: 0
  };

  // 1. Minimum metal width
  for (const m of metals) {
    const minW = rules.minWidth[m.layer];
    if (minW && m.width + tol < minW) {
      counts.width++;
      if (violations.length < 100) {
        violations.push({ type: "min_width", layer: m.layer, net: m.net, source: m.source, width: m.width, minWidth: minW });
      }
    }
  }

  // 2. Same-layer different-net shorts & spacing (sweep-line on x0)
  const byLayer = new Map();
  for (const m of metals) {
    if (!byLayer.has(m.layer)) byLayer.set(m.layer, []);
    byLayer.get(m.layer).push(m);
  }
  for (const [layer, list] of byLayer.entries()) {
    const minS = rules.minSpacing[layer] ?? 0.20;
    list.sort((a, b) => a.rect[0] - b.rect[0]);
    for (let i = 0; i < list.length; i++) {
      const a = list[i];
      for (let j = i + 1; j < list.length; j++) {
        const b = list[j];
        if (b.rect[0] - a.rect[2] >= minS - tol) break;
        if (a.net === b.net) continue;
        const g = boxGap(a.rect, b.rect);
        if (g < -tol) {
          const isImportedInternal = a.source === b.source && (a.net.endsWith("/IMPORTED") || b.net.endsWith("/IMPORTED"));
          if (isImportedInternal) { counts.importedInternal++; continue; }
          counts.short++;
          if (a.role === "device_plate" || b.role === "device_plate") counts.devicePlateShort++;
          else if (a.source !== b.source) counts.crossHierarchyShort++;
          if (violations.length < 100) {
            violations.push({ type: (a.role === "device_plate" || b.role === "device_plate") ? "device_plate_short" : "short", layer, netA: a.net, netB: b.net, srcA: a.source, srcB: b.source, overlap: Math.round(-g * 1000) / 1000 });
          }
        } else if (g + tol < minS) {
          const isImportedInternal = a.source === b.source && (a.net.endsWith("/IMPORTED") || b.net.endsWith("/IMPORTED"));
          if (isImportedInternal) { counts.importedInternal++; continue; }
          counts.spacing++;
          if (violations.length < 100) {
            violations.push({ type: "spacing", layer, netA: a.net, netB: b.net, srcA: a.source, srcB: b.source, gap: Math.round(g * 1000) / 1000, minSpacing: minS });
          }
        }
      }
    }
  }

  // 3. Same-vtype via spacing
  const byVtype = new Map();
  for (const v of vias) {
    if (!byVtype.has(v.vtype)) byVtype.set(v.vtype, []);
    byVtype.get(v.vtype).push(v);
  }
  for (const [vtype, list] of byVtype.entries()) {
    const sz = rules.viaSize[vtype] ?? 0.24;
    const minS = rules.viaSpacing[vtype] ?? 0.24;
    list.sort((a, b) => a.x - b.x);
    for (let i = 0; i < list.length; i++) {
      const a = list[i];
      const sa = a.size ?? sz;
      const ra = [a.x - sa / 2, a.y - sa / 2, a.x + sa / 2, a.y + sa / 2];
      for (let j = i + 1; j < list.length; j++) {
        const b = list[j];
        const sb = b.size ?? sz;
        if (b.x - sb / 2 - (a.x + sa / 2) >= minS - tol) break;
        const rb = [b.x - sb / 2, b.y - sb / 2, b.x + sb / 2, b.y + sb / 2];
        const g = boxGap(ra, rb);
        if (g + tol < minS) {
          const isImportedInternal = a.source === b.source && (a.net.endsWith("/IMPORTED") || b.net.endsWith("/IMPORTED"));
          if (isImportedInternal) { counts.importedInternal++; continue; }
          counts.viaSpacing++;
          if (violations.length < 100) {
            violations.push({ type: "via_spacing", vtype, netA: a.net, netB: b.net, srcA: a.source, srcB: b.source, gap: Math.round(g * 1000) / 1000, minSpacing: minS });
          }
        }
      }
    }
  }

  // 3b. Guard rings against other guard rings, and against placed devices and hard cells
  const r3 = v => Math.round(v * 1000) / 1000;
  const describe = hit => ({ overlap: r3(hit.depth), box: hit.box.map(r3) });
  for (let i = 0; i < rings.length; i++) {
    const a = rings[i];
    for (let j = i + 1; j < rings.length; j++) {
      const b = rings[j];
      const hit = deepestOverlap(a.bars, b.bars, tol);
      if (!hit) continue;
      const found = { ringA: a.id, ringB: b.id, netA: a.net, netB: b.net, typeA: a.type, typeB: b.type, ...describe(hit) };
      if (a.net !== b.net) {
        counts.guardRingShort++;
        if (violations.length < 100) violations.push({ type: "guard_ring_short", ...found });
      } else {
        // Sharing a ring can be intentional, but only the PDK can say whether this overlap is legal.
        advisoryCounts.guardRingOverlap++;
        if (advisories.length < 100) advisories.push({ type: "guard_ring_overlap", ...found });
      }
    }
    for (const d of devices) {
      const hit = deepestOverlap(a.bars, [d.rect], tol);
      if (!hit) continue;
      const found = { ring: a.id, net: a.net, block: d.id, ...describe(hit) };
      if (d.source !== a.source) {
        counts.guardRingBlock++;
        if (violations.length < 100) violations.push({ type: "guard_ring_block", ...found });
      } else {
        // In its own cell a PCell box can include well or implant that a ring may legally touch.
        advisoryCounts.guardRingDevice++;
        if (advisories.length < 100) advisories.push({ type: "guard_ring_device", ...found });
      }
    }
  }

  // 3c. Checks that run only when the process profile supplies their rule
  const notChecked = [];
  const report = (list, item) => { if (list.length < 100) list.push(item); };
  if (rules.grid) {
    const off = v => Math.abs(v / rules.grid - Math.round(v / rules.grid)) * rules.grid > 1e-5;
    const check = (kind, net, box) => {
      if (!box.some(off)) return;
      counts.offGrid++;
      report(violations, { type: "off_grid", shape: kind, net, box: box.map(v => Math.round(v * 1e5) / 1e5) });
    };
    for (const m of metals) if (m.role !== "device_plate") check(m.layer, m.net, m.rect);
    for (const v of [...vias, ...contacts]) {
      const h = (v.size ?? rules.viaSize[v.vtype] ?? 0) / 2;
      check(v.vtype, v.net, [v.x - h, v.y - h, v.x + h, v.y + h]);
    }
    for (const r of rings) for (const b of r.bars) check("guard_ring", r.net, b);
  } else notChecked.push("grid");
  if (!rules.minArea) notChecked.push("minArea");
  if (!rules.minJog) notChecked.push("minJog");
  if (rules.minArea || rules.minJog) {
    const groups = new Map();
    for (const m of metals) {
      if (m.role === "device_plate") continue;
      const k = JSON.stringify([m.layer, m.net]);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(m);
    }
    for (const list of groups.values()) for (const group of clusterRects(list, tol)) {
      const { layer, net } = group[0], shape = unionShape(group.map(m => m.rect));
      const minA = rules.minArea?.[layer], jog = typeof rules.minJog === "number" ? rules.minJog : rules.minJog?.[layer];
      if (minA && shape.area + 1e-6 < minA) {
        // The PCell's own metal may add area here, so only a patch clear of every device is a certain error.
        const near = devices.some(d => group.some(m => touching(m.rect, d.rect, tol)));
        if (near) advisoryCounts.minAreaAtDevice++; else counts.minArea++;
        report(near ? advisories : violations, { type: near ? "min_area_at_device" : "min_area", layer, net, area: Math.round(shape.area * 1e5) / 1e5, minArea: minA, box: group[0].rect.map(r3) });
      }
      if (jog) for (const c of shape.corners) {
        if (c.lens.length === 2 && c.lens.every(l => l + tol < jog)) {
          advisoryCounts.smallJog++;
          report(advisories, { type: "small_jog", layer, net, at: c.p.map(r3), edges: c.lens.map(r3) });
        }
      }
    }
  }
  if (rules.gateContacts) {
    for (const d of devices) {
      if (!d.gate) continue;
      const reach = [d.rect[0] - 0.6, d.rect[1] - 0.6, d.rect[2] + 0.6, d.rect[3] + 0.6];
      if (contacts.some(c => c.net === d.gate && touching([c.x, c.y, c.x, c.y], reach, tol))) continue;
      advisoryCounts.gateContactMissing++;
      report(advisories, { type: "gate_contact_missing", device: d.id, net: d.gate });
    }
  } else notChecked.push("gateContacts");

  // 4. Top-level net connectivity (open islands & floating wire drops)
  const topRt = routingPlan?.masters?.[rootNode.master];
  if (topRt && (topRt.wires || []).length) {
    const netWires = new Map();
    const netVias = new Map();
    const netPorts = new Map();
    const netBoxes = new Map();
    for (const child of rootNode.children || []) {
      if (child.w <= 0 || child.h <= 0) continue;
      const box = [child.x, child.y, child.x + child.w, child.y + child.h];
      for (const n of Object.values(child.spec?.nets || {})) {
        if (!n) continue;
        if (!netBoxes.has(n)) netBoxes.set(n, []);
        netBoxes.get(n).push(box);
      }
    }
    for (const gr of topRt.guardRings || []) {
      if (!gr.net || !gr.outer) continue;
      if (!netBoxes.has(gr.net)) netBoxes.set(gr.net, []);
      netBoxes.get(gr.net).push(gr.outer);
    }
    for (const p of topRt.ports || []) {
      if (!p.net) continue;
      if (!netPorts.has(p.net)) netPorts.set(p.net, []);
      netPorts.get(p.net).push([p.x, p.y]);
    }
    for (const seg of topRt.wires || []) {
      const [layer, net, x0, y0, x1, y1, width, role = "sig"] = seg;
      if (!net || net === "IMPORTED") continue;
      const hw = width * 0.5;
      const rect = [Math.min(x0, x1) - hw, Math.min(y0, y1) - hw, Math.max(x0, x1) + hw, Math.max(y0, y1) + hw];
      if (!netWires.has(net)) netWires.set(net, []);
      netWires.get(net).push({ layer, x0, y0, x1, y1, width, role, rect });
    }
    for (const v of topRt.vias || []) {
      const [vtype, net, vx, vy, vszRaw] = v;
      if (!net || net === "IMPORTED") continue;
      const m = /^VIA(\d+)(\d+)$/i.exec(String(vtype || ""));
      const layers = m ? [`M${m[1]}`, `M${m[2]}`] : [];
      if (!netVias.has(net)) netVias.set(net, []);
      netVias.get(net).push({ vtype, x: vx, y: vy, size: Number.isFinite(vszRaw) ? vszRaw : 0.36, layers });
    }
    const POWER_NETS = new Set(["VDD", "GND", "VSS", "AVDD", "AVSS", "DVDD", "DVSS"]);
    for (const [net, wlist] of netWires.entries()) {
      const vlist = netVias.get(net) || [];
      const plist = netPorts.get(net) || [];
      const blist = netBoxes.get(net) || [];
      // Union-find across wire segments
      const parent = wlist.map((_, i) => i);
      const find = i => (parent[i] === i ? i : (parent[i] = find(parent[i])));
      const unite = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) parent[ra] = rb; };
      for (let i = 0; i < wlist.length; i++) {
        for (let j = i + 1; j < wlist.length; j++) {
          if (wlist[i].layer === wlist[j].layer && boxGap(wlist[i].rect, wlist[j].rect) <= tol + 1e-3) {
            unite(i, j);
          }
        }
      }
      for (const v of vlist) {
        if (!v.layers.length) continue;
        const touching = [];
        for (let i = 0; i < wlist.length; i++) {
          const w = wlist[i];
          if (!v.layers.includes(w.layer)) continue;
          const pad = v.size * 0.5 + tol + 0.05;
          if (v.x >= w.rect[0] - pad && v.x <= w.rect[2] + pad && v.y >= w.rect[1] - pad && v.y <= w.rect[3] + pad) {
            touching.push(i);
          }
        }
        for (let k = 1; k < touching.length; k++) unite(touching[0], touching[k]);
      }
      // Stacked vias of the same net at the same (x,y) sharing an intermediate metal layer connect their touching wires
      for (let a = 0; a < vlist.length; a++) {
        for (let b = a + 1; b < vlist.length; b++) {
          const va = vlist[a], vb = vlist[b];
          if (Math.hypot(va.x - vb.x, va.y - vb.y) > Math.max(va.size, vb.size) * 0.5 + 0.15) continue;
          if (!va.layers.some(l => vb.layers.includes(l))) continue;
          const touchAll = [];
          for (const v of [va, vb]) {
            const pad = v.size * 0.5 + tol + 0.05;
            for (let i = 0; i < wlist.length; i++) {
              const w = wlist[i];
              if (v.layers.includes(w.layer) && v.x >= w.rect[0] - pad && v.x <= w.rect[2] + pad && v.y >= w.rect[1] - pad && v.y <= w.rect[3] + pad) {
                touchAll.push(i);
              }
            }
          }
          for (let k = 1; k < touchAll.length; k++) unite(touchAll[0], touchAll[k]);
        }
      }
      const roots = new Set(wlist.map((_, i) => find(i)));
      if (roots.size > 1 && !POWER_NETS.has(net)) {
        counts.openNet++;
        if (violations.length < 100) {
          violations.push({ type: "open_net", net, islands: roots.size, wireCount: wlist.length });
        }
      }
      if (POWER_NETS.has(net)) continue;
      const subMetals = metals.filter(m => m.source !== rootNode.id && m.net === net);
      const topBounds = model.localBox(rootNode);
      for (let i = 0; i < wlist.length; i++) {
        const w = wlist[i];
        const eps = [[w.x0, w.y0], [w.x1, w.y1]];
        for (const [ex, ey] of eps) {
          const atVia = vlist.some(v => v.layers.includes(w.layer) && Math.hypot(v.x - ex, v.y - ey) <= Math.max(w.width, v.size) * 0.75 + 0.15);
          if (atVia) continue;
          const atPort = plist.some(([px, py]) => Math.hypot(px - ex, py - ey) <= w.width * 0.75 + 0.25);
          if (atPort) continue;
          const atPeer = wlist.some((o, j) => j !== i && o.layer === w.layer &&
            ex >= o.rect[0] - 0.12 && ex <= o.rect[2] + 0.12 && ey >= o.rect[1] - 0.12 && ey <= o.rect[3] + 0.12);
          if (atPeer) continue;
          const atSub = subMetals.some(m => m.layer === w.layer &&
            ex >= m.rect[0] - 0.3 && ex <= m.rect[2] + 0.3 && ey >= m.rect[1] - 0.3 && ey <= m.rect[3] + 0.3);
          if (atSub) continue;
          const atBoundary = ex < topBounds.x || ex > topBounds.x + topBounds.w || ey < topBounds.y || ey > topBounds.y + topBounds.h;
          if (atBoundary && (w.role || "").includes("dig")) continue;
          const inBlock = blist.some(([bx0, by0, bx1, by1]) => ex >= bx0 - 0.8 && ex <= bx1 + 0.8 && ey >= by0 - 0.8 && ey <= by1 + 0.8);
          if (!inBlock) {
            counts.floatingDrop++;
            if (violations.length < 100) {
              violations.push({ type: "floating_drop", layer: w.layer, net, x: ex, y: ey });
            }
          }
        }
      }
    }

    // 5. Via enclosure (hard DRC when cut protrudes outside covering same-net metal; margin advisory if < viaEnclosure),
    //    plus structured style advisories (inline dual-via direction, coaxial/matched-width transitions,
    //    un-flushed L-corner stubs, and underfilled wide adjacent-layer overlaps).
    const adjPair = (l1, l2) => {
      const m1 = /^M(\d+)$/i.exec(l1 || ""), m2 = /^M(\d+)$/i.exec(l2 || "");
      return Boolean(m1 && m2 && Math.abs(Number(m1[1]) - Number(m2[1])) === 1);
    };
    const isHoriz = w => Math.abs(w.x1 - w.x0) >= Math.abs(w.y1 - w.y0);
    const segLen = w => Math.hypot(w.x1 - w.x0, w.y1 - w.y0);
    const rectInter = (a, b) => {
      const x0 = Math.max(a[0], b[0]), y0 = Math.max(a[1], b[1]);
      const x1 = Math.min(a[2], b[2]), y1 = Math.min(a[3], b[3]);
      return (x1 > x0 + tol && y1 > y0 + tol) ? [x0, y0, x1, y1] : null;
    };
    const round3 = v => Math.round(v * 1000) / 1000;

    for (const [net, wlist] of netWires.entries()) {
      const vlist = netVias.get(net) || [];
      const plist = netPorts.get(net) || [];
      const blist = netBoxes.get(net) || [];
      const subMetalsNet = metals.filter(m => m.source !== rootNode.id && m.net === net);

      // 5a. Via enclosure check on explicit same-net wires covering each via
      for (const v of vlist) {
        const sz = v.size ?? (rules.viaSize[v.vtype] ?? 0.22);
        const hsz = sz * 0.5;
        const vBox = [v.x - hsz, v.y - hsz, v.x + hsz, v.y + hsz];
        for (const lyr of v.layers) {
          const sameLayerWires = wlist.filter(w => w.layer === lyr);
          if (!sameLayerWires.length) continue;
          // Find same-net wires on this layer that overlap/touch the via cut (or nearest within half-wire + via)
          let bestEnc = -Infinity;
          let bestWire = null;
          let touchAny = false;
          for (const w of sameLayerWires) {
            const g = boxGap(vBox, w.rect);
            if (g <= sz * 1.5) {
              touchAny = true;
              const enc = Math.min(
                vBox[0] - w.rect[0],
                w.rect[2] - vBox[2],
                vBox[1] - w.rect[1],
                w.rect[3] - vBox[3]
              );
              if (enc > bestEnc) { bestEnc = enc; bestWire = w; }
            }
          }
          if (!touchAny) continue;
          const minEnc = rules.viaEnclosure[lyr] ?? 0.05;
          if (bestEnc < -tol) {
            counts.viaEnclosure++;
            if (violations.length < 100) {
              violations.push({
                type: "via_enclosure", layer: lyr, vtype: v.vtype, net,
                x: round3(v.x), y: round3(v.y), enclosure: round3(bestEnc), minEnclosure: minEnc
              });
            }
          } else if (bestEnc + tol < minEnc && bestWire) {
            // Check whether end-of-line asymmetric enclosure (one axis >= minEnc) is satisfied
            const encX = Math.min(vBox[0] - bestWire.rect[0], bestWire.rect[2] - vBox[2]);
            const encY = Math.min(vBox[1] - bestWire.rect[1], bestWire.rect[3] - vBox[3]);
            if (Math.max(encX, encY) + tol < minEnc) {
              advisoryCounts.viaEnclosureMargin++;
              if (advisories.length < 100) {
                advisories.push({
                  type: "via_enclosure_margin", layer: lyr, vtype: v.vtype, net,
                  x: round3(v.x), y: round3(v.y), enclosure: round3(bestEnc), minEnclosure: minEnc
                });
              }
            }
          }
        }
      }

      // 5b. Pairwise adjacent-layer overlaps with explicit via intent (style & fill checks)
      const checkedPairs = new Set();
      for (let i = 0; i < wlist.length; i++) {
        for (let j = i + 1; j < wlist.length; j++) {
          const a = wlist[i], b = wlist[j];
          if (!adjPair(a.layer, b.layer)) continue;
          const ov = rectInter(a.rect, b.rect);
          if (!ov) continue;
          const ovVias = vlist.filter(v =>
            v.layers.includes(a.layer) && v.layers.includes(b.layer) &&
            v.x >= ov[0] - 0.5 && v.x <= ov[2] + 0.5 && v.y >= ov[1] - 0.5 && v.y <= ov[3] + 0.5
          );
          if (!ovVias.length) continue;
          const pairKey = `${i}:${j}`;
          if (checkedPairs.has(pairKey)) continue;
          checkedPairs.add(pairKey);

          const vtype = ovVias[0].vtype;
          const sz = rules.viaSize[vtype] ?? ovVias[0].size ?? 0.22;
          const sp = rules.viaSpacing[vtype] ?? 0.24;
          const enc = Math.max(rules.viaEnclosure[a.layer] ?? 0.05, rules.viaEnclosure[b.layer] ?? 0.05);
          const ow = ov[2] - ov[0], oh = ov[3] - ov[1];

          // (i) Underfilled wide overlap check (only where explicit via intent already exists)
          const availW = ow - 2 * enc;
          const availH = oh - 2 * enc;
          const maxCols = availW + tol >= sz ? Math.floor((availW + sp + tol) / (sz + sp)) : 0;
          const maxRows = availH + tol >= sz ? Math.floor((availH + sp + tol) / (sz + sp)) : 0;
          const capacity = maxCols * maxRows;
          if (capacity >= 4 && ovVias.length < Math.min(capacity, Math.max(2, Math.floor(capacity * 0.5)))) {
            advisoryCounts.underfilledViaOverlap++;
            if (advisories.length < 100) {
              advisories.push({
                type: "underfilled_via_overlap", net, layers: [a.layer, b.layer], vtype,
                overlapSize: [round3(ow), round3(oh)], actualVias: ovVias.length, maxCapacity: capacity,
                center: [round3((ov[0] + ov[2]) * 0.5), round3((ov[1] + ov[3]) * 0.5)]
              });
            }
          }

          // (ii) Straight collinear transition: dual-via inline direction & coaxial/matched-width check
          const aH = isHoriz(a), bH = isHoriz(b);
          if (aH === bH && segLen(a) > a.width * 0.5 && segLen(b) > b.width * 0.5) {
            if (ovVias.length >= 2) {
              const vxMin = Math.min(...ovVias.map(v => v.x)), vxMax = Math.max(...ovVias.map(v => v.x));
              const vyMin = Math.min(...ovVias.map(v => v.y)), vyMax = Math.max(...ovVias.map(v => v.y));
              const spanX = vxMax - vxMin, spanY = vyMax - vyMin;
              // Single-row / dual-via array oriented perpendicular to straight wire direction
              if (aH && spanY > spanX + 0.05 && spanX < sz * 0.5) {
                advisoryCounts.viaOrientation++;
                if (advisories.length < 100) {
                  advisories.push({
                    type: "via_orientation", net, layers: [a.layer, b.layer], vtype,
                    wireAxis: "horizontal", viaSpan: [round3(spanX), round3(spanY)],
                    center: [round3((vxMin + vxMax) * 0.5), round3((vyMin + vyMax) * 0.5)]
                  });
                }
              } else if (!aH && spanX > spanY + 0.05 && spanY < sz * 0.5) {
                advisoryCounts.viaOrientation++;
                if (advisories.length < 100) {
                  advisories.push({
                    type: "via_orientation", net, layers: [a.layer, b.layer], vtype,
                    wireAxis: "vertical", viaSpan: [round3(spanX), round3(spanY)],
                    center: [round3((vxMin + vxMax) * 0.5), round3((vyMin + vyMax) * 0.5)]
                  });
                }
              }
            }
            const centerA = aH ? (a.y0 + a.y1) * 0.5 : (a.x0 + a.x1) * 0.5;
            const centerB = bH ? (b.y0 + b.y1) * 0.5 : (b.x0 + b.x1) * 0.5;
            const centerOffset = Math.abs(centerA - centerB);
            const widthDiff = Math.abs(a.width - b.width);
            if (centerOffset > 0.05 || widthDiff > 0.05) {
              advisoryCounts.transitionAlignment++;
              if (advisories.length < 100) {
                advisories.push({
                  type: "transition_alignment", net, layers: [a.layer, b.layer],
                  wireAxis: aH ? "horizontal" : "vertical",
                  centerOffset: round3(centerOffset), widthDiff: round3(widthDiff)
                });
              }
            }
          }

          // (iii) Orthogonal L-corner short protruding stub check (preserving real branches!)
          if (aH !== bH && segLen(a) > a.width * 0.5 && segLen(b) > b.width * 0.5) {
            const hWire = aH ? a : b;
            const vWire = aH ? b : a;
            const hIdx = aH ? i : j;
            const vIdx = aH ? j : i;
            const isConnectedEnd = (ex, ey, lyr, selfIdx) => (
              plist.some(([px, py]) => Math.hypot(px - ex, py - ey) <= Math.max(hWire.width, vWire.width) * 0.75 + 0.25) ||
              wlist.some((o, k) => k !== selfIdx && o.layer === lyr && ex >= o.rect[0] - 0.12 && ex <= o.rect[2] + 0.12 && ey >= o.rect[1] - 0.12 && ey <= o.rect[3] + 0.12) ||
              subMetalsNet.some(m => m.layer === lyr && ex >= m.rect[0] - 0.3 && ex <= m.rect[2] + 0.3 && ey >= m.rect[1] - 0.3 && ey <= m.rect[3] + 0.3) ||
              blist.some(([bx0, by0, bx1, by1]) => ex >= bx0 - 0.4 && ex <= bx1 + 0.4 && ey >= by0 - 0.4 && ey <= by1 + 0.4)
            );
            // Check whether vertical wire protrudes slightly past horizontal wire's top or bottom outer edge
            const vBottomOver = hWire.rect[1] - vWire.rect[1];
            const vTopOver = vWire.rect[3] - hWire.rect[3];
            const vLowY = Math.min(vWire.y0, vWire.y1), vHighY = Math.max(vWire.y0, vWire.y1);
            if (vBottomOver > 0.05 && vBottomOver <= 1.5 && !isConnectedEnd(vWire.x0, vLowY, vWire.layer, vIdx)) {
              advisoryCounts.lCornerStub++;
              if (advisories.length < 100) {
                advisories.push({ type: "l_corner_stub", net, layer: vWire.layer, side: "bottom", overhang: round3(vBottomOver) });
              }
            }
            if (vTopOver > 0.05 && vTopOver <= 1.5 && !isConnectedEnd(vWire.x0, vHighY, vWire.layer, vIdx)) {
              advisoryCounts.lCornerStub++;
              if (advisories.length < 100) {
                advisories.push({ type: "l_corner_stub", net, layer: vWire.layer, side: "top", overhang: round3(vTopOver) });
              }
            }
            // Check whether horizontal wire protrudes slightly past vertical wire's left or right outer edge
            const hLeftOver = vWire.rect[0] - hWire.rect[0];
            const hRightOver = hWire.rect[2] - vWire.rect[2];
            const hLowX = Math.min(hWire.x0, hWire.x1), hHighX = Math.max(hWire.x0, hWire.x1);
            if (hLeftOver > 0.05 && hLeftOver <= 1.5 && !isConnectedEnd(hLowX, hWire.y0, hWire.layer, hIdx)) {
              advisoryCounts.lCornerStub++;
              if (advisories.length < 100) {
                advisories.push({ type: "l_corner_stub", net, layer: hWire.layer, side: "left", overhang: round3(hLeftOver) });
              }
            }
            if (hRightOver > 0.05 && hRightOver <= 1.5 && !isConnectedEnd(hHighX, hWire.y0, hWire.layer, hIdx)) {
              advisoryCounts.lCornerStub++;
              if (advisories.length < 100) {
                advisories.push({ type: "l_corner_stub", net, layer: hWire.layer, side: "right", overhang: round3(hRightOver) });
              }
            }
          }
        }
      }
    }
  }

  const routedMasters = Object.keys(routingPlan.masters || {}).length;
  const routedMetals = Math.max(0, metals.length - devicePlateCount);
  const emptyRouting = routedMasters === 0 || (routedMetals === 0 && vias.length === 0);
  const totalViolations = counts.width + counts.short + counts.spacing + counts.viaSpacing + counts.viaEnclosure + counts.openNet + counts.floatingDrop + counts.guardRingShort + counts.guardRingBlock + counts.offGrid + counts.minArea;
  const totalAdvisories = advisoryCounts.viaEnclosureMargin + advisoryCounts.viaOrientation + advisoryCounts.transitionAlignment + advisoryCounts.lCornerStub + advisoryCounts.underfilledViaOverlap + advisoryCounts.guardRingOverlap + advisoryCounts.guardRingDevice + advisoryCounts.smallJog + advisoryCounts.minAreaAtDevice + advisoryCounts.gateContactMissing;
  return {
    ok: !emptyRouting && totalViolations === 0,
    emptyRouting,
    root: rootNode.master,
    routedMasters,
    flattenedMetals: metals.length,
    routedMetals,
    devicePlates: devicePlateCount,
    flattenedVias: vias.length,
    flattenedGuardRings: rings.length,
    gateContacts: contacts.length,
    notChecked,
    counts,
    totalViolations,
    violations,
    advisoryCounts,
    totalAdvisories,
    advisories
  };
}

if (require.main === module) {
  const args = process.argv.slice(2);
  let workDir = null, rulesPath = null, master = null;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--rules") rulesPath = args[++i];
    else if (args[i] === "--master") master = args[++i];
    else if (!workDir) workDir = args[i];
  }
  if (!workDir) {
    console.error("Usage: node check_routing.js WORK [--rules RULES.json] [--master LIB/CELL]");
    process.exit(2);
  }
  const result = auditWorkspace(workDir, rulesPath, master);
  console.log(JSON.stringify(result, null, 2));
  if (!result.ok) process.exit(1);
}

module.exports = { auditWorkspace, loadRules };
