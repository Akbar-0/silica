"use strict";
/* English UI strings, default Agent General Rules, and cross-browser
 * compatibility helpers (Firefox ESR 68+ / Linux / Chrome / Edge, zero dependencies). */
globalThis.FloorplanI18n = (() => {
  const RULES_KEY = "virtuoso-floorplan:agent-rules";

  const STRINGS = {
    brand: "Floorplan",
    toggleTree: "Hierarchy",
    agentRulesBtn: "Agent Rules",
    agentRulesTitle: "View or edit general rules sent to the AI Agent",
    savedDraft: "Local Draft",
    savedRestored: "Restored Local Draft",
    savedSession: "Session Draft",
    savedOk: "Saved Locally",
    savedNoStorage: "Session Draft · Storage Unavailable",
    sideTitle: "Hierarchy",
    mastersCount: "{n} masters",
    searchPlaceholder: "Search instances or modules",
    searchAria: "Search instances or modules",
    treeAria: "Design Hierarchy",
    sourceDate: "Captured · {date}",
    guidanceLabel: "Guidance / Requirements",
    guidanceSub: "Optional · Shared across all action buttons",
    guidancePlaceholder: "e.g., Keep differential pair interdigitated with flanking dummies; or M2/M3 symmetric routing with dual guard rings; or reverse-import existing layout",
    autoFloorplan: "Auto Floorplan",
    autoRouting: "Auto Routing",
    reverseImport: "Reverse Import",
    reverseOpt: "Include guard rings & routing",
    reverseOptTitle: "Also extract Guard Rings, metal wires, and vias when reverse-importing an existing OA layout",
    generateOa: "Generate Virtuoso Layout",
    reviewOpt: "Independent dual-agent review",
    reviewOptTitle: "Invoke a separate reviewer agent before OA generation (web audit) and after OA/Calibre signoff",
    cancelReq: "Cancel Request",
    metricLayer: "Current Layer",
    metricBoxPlan: "Floorplan Box",
    metricBoxStd: "Measured Std-Cell Box",
    metricArea: "Area",
    metricCount: "Blocks",
    drawingTitleDefault: "Layout Canvas",
    drawingTitleHard: "Std-Cell Interior · Logical View",
    drawingTitleShared: "Shared Module · {n} uses",
    showRouting: "Show Routing",
    hideRouting: "Hide Routing",
    toggleRoutingTitle: "Show or hide metal routing, vias, and Guard Rings",
    rulerBtn: "Ruler",
    rulerBtnActive: "Exit Ruler",
    rulerTitle: "K · Interactive ruler (orthogonal by default; auto-snaps to block & wire edges; hold Shift for diagonal, Alt to disable snap, Shift+K to clear)",
    clearRulers: "Clear",
    clearRulersTitle: "Shift+K · Clear all rulers in current layer",
    lockBtn: "Lock",
    unlockBtn: "Unlock",
    lockTitle: "L · Lock or unlock selected blocks (blocks manual edits & AI floorplan moves)",
    rotate: "Rotate",
    rotateTitle: "R · Rotate 90° CW",
    flipX: "Flip H",
    flipXTitle: "Shift+R · Mirror Horizontal",
    flipY: "Flip V",
    flipYTitle: "Ctrl+R · Mirror Vertical",
    undo: "Undo",
    undoTitle: "U · Undo last placement edit",
    locate: "Locate",
    locateTitle: "Zoom to selected blocks",
    zoomOut: "Zoom out",
    fit: "Fit",
    zoomIn: "Zoom in",
    canvasAria: "Interactive Layout Canvas",
    overlapWarning: "Physical overlap detected in current layer!",
    schTitle: "Schematic",
    schZoomOut: "Zoom out schematic",
    schFitTitle: "Fit schematic",
    schZoomIn: "Zoom in schematic",
    schAria: "Current Layer Schematic",
    schLoadFail: "Failed to load schematic image",
    schMissing: "No matching schematic available for this layer",
    schNetStatus: "Net {name} · {n} connected instances",
    schSelected: "Selected {n} · {names}",
    schDefaultHint: "Click a wire to trace connected devices · Scroll to zoom · Drag to pan",
    schWireAria: "Wire {name}",
    schSymAria: "Symbol {name}",
    inspectInstance: "Instance Inspector",
    inspectNet: "Net Inspector",
    enterLayer: "Enter Cell",
    methodSummary: "Sizing & Data Sources",
    methodLines: [
      "Data is captured read-only from {top}/schematic and its subcells. Inside a subcell, the canvas uses that master's local coordinates; editing inside syncs across all instantiations, while moving or mirroring an instance in its parent affects only that placement.",
      "Bounding boxes reflect actual placement. Analog MOS devices expand by multiplier and fingers; configured multi-unit passive arrays also move per unit. Identical devices snap edge-to-edge (hold Alt while dragging to disable snapping).",
      "Standard cells use measured prBoundary. Existing custom layout bBoxes appear as references in the inspector, or use Reverse Import to overlay real OA metals, vias, ports, and guard rings.",
      "All four top-right actions share the Guidance box: Auto Floorplan refines placement, Auto Routing plans guard rings and multi-layer metals, Reverse Import extracts existing OA layouts, and Generate Virtuoso Layout writes back to the controlled replica with optional dual-agent review. Use 'Agent Rules' in the header to view or customize global agent instructions."
    ],
    layerShowTitle: "Click to show {lbl}",
    layerHideTitle: "Click to hide {lbl}",
    grCount: "{n} GuardRing",
    tieLabelDefault: "body ties",
    wiresVias: "{w} wires / {v} vias",
    shortsCount: "{n} shorts",
    wireTooltip: "{net} · {lyr} ({role}) · W={w} µm",
    grTooltip: "{id} · {label} · net={net}",
    grTooltipTies: " · {n} body ties",
    portTooltip: "Port {name} ({layer}) · net={net}",
    tracingNet: "Highlighting net {name} (click again or blank space to clear)",
    treeExpandAria: "Expand or collapse {path}",
    treeTooMany: "Showing first 120 matches; refine search",
    treeNoMatch: "No matching instances",
    treeFingers: " fingers",
    treeUnits: " units",
    poseFlip: "Mirror H · ",
    poseRot: "Rot {deg}°",
    connectedCount: "{n} connected instances",
    multiSelected: "{n} instances selected",
    mixedAxes: "Selection mixes horizontal and vertical gate fingers",
    groupTransformNote: "Transforms apply around selection bounding-box center",
    srcHard: "Measured Std-Cell Box",
    srcSub: "Subcell Envelope",
    srcProbe: "Zero Area",
    srcEst: "Device Estimate",
    currentPose: "Orientation · {pose}",
    existingLayout: "Existing layout · {source} · {dims}{ref}",
    sizeRefSuffix: " (size reference)",
    directInstPins: "{insts} direct instances · {pins} schematic pins",
    axisInfo: "Layer · W {wDir} (gate) · L {lDir} (S/D)",
    dirX: "horizontal",
    dirY: "vertical",
    overlapPairsText: "{n} overlaps · {examples}{more}",
    overlapMore: " ...",
    ancestorOverlap: "Overlap in parent {path}",
    hintNoRouting: "Routing display on · No routing data for this cell ({n} routed cells in workspace; click Auto Routing or Reverse Import)",
    hintRoutingOn: "Routing & Guard Rings shown · Click wire/ring/port to cross-probe schematic · Click legend pills to toggle layers",
    hintHard: "Std-cell box from measured layout; internal MOS shown logically",
    hintDefault: "Edge snap · Hold Alt free drag · Ctrl+click/box select · R rotate · L lock · K ruler · U undo · Ctrl+E up",
    hintTouch: "Tap to select, then drag to move · Drag elsewhere to pan · Pinch to zoom · Double-tap a block to enter",
    marqueeCount: "{n} selected",
    marqueeCountAdd: "+{n}",
    marqueeSelected: "Selected {n} block(s) (drag to move group, L lock, R rotate, Ctrl+Shift+drag to append)",
    marqueeEmpty: "No blocks inside selection box",
    hintRulerMode: "Ruler mode (K) · Orthogonal by default · Auto-snaps to block/wire edges · Shift diagonal · Alt disable snap · Esc exit · Shift+K clear",
    rulerMeasured: "Ruler: {text} (click to measure again, Shift+K to clear all)",
    rulerCleared: "Cleared all rulers in current layer",
    lockedBadge: "Locked · Press L to unlock (protected from manual & AI moves)",
    lockedMsgLocked: "Locked {n} block(s) (press L to unlock)",
    lockedMsgUnlocked: "Unlocked {n} block(s)",
    lockedNoDrag: "Locked block(s) cannot be moved or transformed; press L to unlock first",
    ansLockedKeep: "Blocked: response attempted to move locked block(s) ({names}); manual layout kept.",
    stackedCycleMsg: "Cycled overlapping blocks ({idx}/{total}): {name} · Click again to cycle",
    arrayModalTitle: "Choose Array Member · {name}",
    arrayModalMeta: "{master} · {n} members · shared across {uses} uses",
    arrayModalDesc: "Editing inside any member updates all {uses} instantiations of this master; moving a single member in the parent affects only that bit.",
    arrayEnterHint: "Double-click the arrayed symbol in Schematic to pick a member to enter",
    arrayBusWarnTag: "⚠ Bus check needed",
    stopReasonPrefix: "Expansion diagnostic · ",
    stopMissingLib: "Referenced library missing or inaccessible ({lib})",
    stopMissingCell: "Cell {cell} not found in library {lib}",
    stopMissingSch: "Missing schematic view (available: {views})",
    stopOpenFailed: "Failed to open schematic view",
    busWarnSummary: "⚠ Unresolved bus port expression(s): {items}",
    undoneMsg: "Undid last placement edit",
    actFloorplan: "Auto Floorplan",
    actRouting: "Auto Routing",
    actReverse: "Reverse Import",
    actGenerateOa: "Generate Virtuoso Layout",
    actDefault: "Collaboration Request",
    actWithReview: " (with Independent Review)",
    chatReqFail: "Request failed · {status}",
    chatCancelled: "Request cancelled",
    chatThinking: "{agent} is working on {label}…",
    chatQueued: "Queued ({label}) · Waiting for active chat",
    chatNotFound: "Request not found on server; please resubmit",
    chatReconnecting: "Connecting to workbench server · retrying",
    chatResuming: "Resuming pending request…",
    chatNeedServer: "Collaboration requires the local server; open the URL printed by `bridge.py serve`.",
    chatSubmitting: "Submitting {label}…",
    chatCancelling: "Cancelling request…",
    ansExpiredDesign: "Design revision changed; this response is stale.",
    ansExpiredLayout: "Layout changed while waiting; resubmit from the current draft.",
    ansBadFormat: "Invalid response payload",
    ansBadOrient: "Invalid orientation in response; manual draft kept.",
    ansBadPos: "Invalid coordinates in response; manual draft kept.",
    ansOverlapKeep: "Proposed placement still has overlaps; manual draft kept. ",
    ansRoutingDone: "{agent} updated {cell} routing · {reason}",
    ansReverseDone: "{agent} completed reverse import · {reason}",
    ansOaDone: "{agent} finished Virtuoso layout{revTag} · {reason}",
    ansRevTag: " (Independent Review)",
    ansStillOverlap: "{n} overlaps remain; manual draft kept. ",
    ansKeepAll: "{agent} reviewed · all placements kept. ",
    ansMoved: "{agent} adjusted {n} instances · {reason}",
    rulesModalTitle: "Agent General Working Rules",
    rulesModalDesc: "Rules accompany every request. They are stored in the workspace file agent-rules.en.md. Reset loads defaults into the editor; click Save Rules to apply.",
    rulesSave: "Save Rules",
    rulesReset: "Reset Default",
    rulesClose: "Close",
    rulesSavedWorkspace: "Saved to workspace {file}",
    rulesSavedLocal: "Saved to browser storage (offline mode)",
    rulesSaveFail: "Save failed: {msg}",
    rulesResetDone: "Loaded default rules (click Save Rules to write to workspace)",
    rulesSourceWorkspace: "Source: workspace {file}",
    rulesSourceDefault: "Source: built-in defaults (unmodified)",
    kinds: {
      analog: "Analog Core", digital: "Digital Control", bias: "Bias / CMFB", buffer: "Buffer",
      register: "Register", standard: "Std Cell", nmos: "NMOS", pmos: "PMOS",
      cap: "PDK Cap", res: "PDK Res", idealC: "Ideal Cap", idealR: "Ideal Res",
      unknown: "Uncalibrated", probe: "Probe", module: "Analog Block"
    },
    defaultRules: [
      "# Layout collaboration rules",
      "",
      "1. Check the requested action, hierarchy, selection, hard-locked blocks (snapshot.locked), and current instructions against the latest snapshot. Never move or rotate any block in snapshot.locked (enforced by hard rejection in the workbench). Preserve manual anchors and out-of-scope devices. Identify all instances affected by a shared master edit. Name the devices and explain any conflict.",
      "",
      "2. Never write or sync Virtuoso OA layout early. Iterate placement, routing and design discussions locally. Reverse import is read-only. Only a user click on “Generate Virtuoso Layout” or an explicit write-back request authorizes a layout write. Verify the session and edit only a controlled same-library copy. Keep originals and their child views read-only. Schematic changes and new dummies require explicit permission. These rules grant no write access.",
      "",
      "3. Trace the signal path, feedback, bias and clocks in the netlist first. Shared sources, equal sizes and matchGroups suggest candidates only. Check G/D/S/B, polarity, loads, per-finger W/L, finger count and multiplicity. Distinguish differential pairs, mirrors, common-mode sensors, disabled switches, MOS capacitors and dummies. Preserve placement and flag uncertain roles.",
      "",
      "4. Follow signal flow and face connected pins toward each other. Align differential cores and paired pins without letting one-sided bias circuitry shift the axis. Choose interdigitation or common centroid to suit the matching ratio. Check centroids, orientations, edges and dummies. Share diffusion only when adjacent terminals share a net and process rules allow abutment.",
      "",
      "5. Plan guard rings and supply returns by well, bulk and supply domain. Budget widths, clearances, contact rows, trunks and via arrays using the PDK and measured PCells. Verify closed rings and physical ties to the correct rail. Keep clocks and switches away from high-impedance nodes. Respect actual capacitor terminals and plate layers.",
      "",
      "6. Balance differential layers, widths, via counts, returns and coupling. For straight layer transitions, keep both layers coaxial with matched widths and align dual-via centers along the routing direction (horizontal on horizontal wires, vertical on vertical wires) to avoid lateral metal protrusion. At L-bends, place vias along a leg wide enough for the array and flush outer edges into a clean L without sacrificing enclosure, connectivity or real branches. On wide wires, fill only intended same-net adjacent-layer legal overlaps with redundant vias and note any PDK or neighbor exceptions. Recheck pins after rotations or reflections and rerun connectivity checks after moves.",
      "",
      "7. Before returning routing or writing layout, recursively precheck placement and routing from the same revision. Verify calibration, hierarchy, metal, via and port coverage before checking shorts, spacing, plates, opens and floating ends. Empty or incomplete coverage cannot pass. Read back after writing, respect cluster limits and run configured signoff. Report changes, scope, evidence and unverified items. Local prechecks cannot replace signoff."
    ].join("\n")
  };

  function t(key, vars) {
    const val = STRINGS[key];
    if (typeof val !== "string") return val;
    if (!vars) return val;
    return val.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : "{" + k + "}"));
  }

  function kindLabel(kind) {
    return STRINGS.kinds[kind] || kind;
  }

  function defaultRules() {
    return STRINGS.defaultRules;
  }

  // ---- Cross-browser (Firefox ESR 68+) compatibility helpers ----
  function hasOwn(obj, key) {
    return obj != null && Object.prototype.hasOwnProperty.call(obj, key);
  }

  function last(arr) {
    return arr && arr.length ? arr[arr.length - 1] : undefined;
  }

  function clearNode(el) {
    if (!el) return;
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function uuid() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      try { return crypto.randomUUID(); } catch {}
    }
    const bytes = new Uint8Array(16);
    if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
      crypto.getRandomValues(bytes);
    } else {
      for (let i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [];
    for (let i = 0; i < 16; i++) hex.push((bytes[i] + 0x100).toString(16).slice(1));
    return hex.slice(0, 4).join("") + "-" + hex.slice(4, 6).join("") + "-" +
      hex.slice(6, 8).join("") + "-" + hex.slice(8, 10).join("") + "-" + hex.slice(10, 16).join("");
  }

  function fetchWithTimeout(url, options, timeoutMs) {
    const opts = Object.assign({}, options || {});
    const ms = timeoutMs || 6000;
    if (typeof AbortController === "undefined") {
      return fetch(url, opts);
    }
    const ctrl = new AbortController();
    opts.signal = ctrl.signal;
    const tid = setTimeout(() => { try { ctrl.abort(); } catch {} }, ms);
    return fetch(url, opts).finally(() => clearTimeout(tid));
  }

  // Two-finger pinch and pan. Register it before the element's other pointer handlers:
  // it hides both fingers from them until every finger has lifted.
  function onPinch(target, onStart, onMove) {
    const touches = new Map();
    let last = null, active = false;
    const measure = () => {
      const p = Array.from(touches.values());
      return { d: Math.max(1, Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1])), x: (p[0][0] + p[1][0]) / 2, y: (p[0][1] + p[1][1]) / 2 };
    };
    target.addEventListener("pointerdown", ev => {
      if (ev.pointerType !== "touch") return;
      touches.set(ev.pointerId, [ev.clientX, ev.clientY]);
      // Redrawing removes the touched child, so the container must hold the pointer.
      try { target.setPointerCapture(ev.pointerId); } catch {}
      if (touches.size === 2) {
        if (!active) onStart();
        active = true;
        last = measure();
      }
      if (active) ev.stopImmediatePropagation();
    }, true);
    target.addEventListener("pointermove", ev => {
      if (!touches.has(ev.pointerId)) return;
      touches.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (!active) return;
      ev.stopImmediatePropagation();
      if (touches.size !== 2) return;
      const now = measure();
      onMove(now.d / last.d, now.x, now.y, now.x - last.x, now.y - last.y);
      last = now;
    }, true);
    const end = ev => {
      if (!touches.delete(ev.pointerId) || !active) return;
      ev.stopImmediatePropagation();
      if (touches.size === 2) last = measure();
      if (!touches.size) active = false;
    };
    target.addEventListener("pointerup", end, true);
    target.addEventListener("pointercancel", end, true);
  }

  function isLocalHost() {
    if (typeof location === "undefined") return false;
    if (location.protocol !== "http:" && location.protocol !== "https:") return false;
    const h = (location.hostname || "").toLowerCase();
    return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
  }

  return {
    t,
    kindLabel,
    defaultRules,
    RULES_KEY,
    hasOwn,
    last,
    clearNode,
    uuid,
    fetchWithTimeout,
    onPinch,
    isLocalHost
  };
})();
