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

function flattenRouting(model, routingPlan, node, tx, ty, outerO, netMap, prefix, outMetals, outVias) {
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
      outVias.push({
        vtype,
        net: resolveNet(localNet, netMap, prefix),
        x: px + tx,
        y: py + ty,
        size: Number.isFinite(vszRaw) ? vszRaw : null,
        source: prefix || node.id
      });
    }
  }
  if (node.hard || !node.children.length) return;
  for (const child of node.children) {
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
    flattenRouting(model, routingPlan, child, tx + dx, ty + dy, childO, childNetMap, childPrefix, outMetals, outVias);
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
  flattenRouting(model, routingPlan, rootNode, 0, 0, 0, null, "", metals, vias);

  const violations = [];
  const counts = { width: 0, short: 0, spacing: 0, viaSpacing: 0, crossHierarchyShort: 0 };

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
          counts.short++;
          if (a.source !== b.source) counts.crossHierarchyShort++;
          if (violations.length < 100) {
            violations.push({ type: "short", layer, netA: a.net, netB: b.net, srcA: a.source, srcB: b.source, overlap: Math.round(-g * 1000) / 1000 });
          }
        } else if (g + tol < minS) {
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
          counts.viaSpacing++;
          if (violations.length < 100) {
            violations.push({ type: "via_spacing", vtype, netA: a.net, netB: b.net, srcA: a.source, srcB: b.source, gap: Math.round(g * 1000) / 1000, minSpacing: minS });
          }
        }
      }
    }
  }

  const totalViolations = counts.width + counts.short + counts.spacing + counts.viaSpacing;
  return {
    ok: totalViolations === 0,
    root: rootNode.master,
    routedMasters: Object.keys(routingPlan.masters || {}).length,
    flattenedMetals: metals.length,
    flattenedVias: vias.length,
    counts,
    totalViolations,
    violations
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
