"""Virtuoso OA layout generation blueprint (v1.1.0):
- Uses live browser snapshot.blocks as coordinate truth when --snapshot is provided (no stale disk drift).
- Enforces copy-on-write naming (<orig>_<agent> or <orig>_<agent>_vN).
- Carries upfront DRC/LVS/Antenna/PEX rulefiles from profile.json / dist/signoff-config.json.
- Auto-detects abutted MOS rows (shared-diffusion pitch) and resistor + dummy stacks (native w + segSp pitch)
  so real OA PCell placement matches web adjacency without artificial gaps.
"""
import argparse
import json
import re
from pathlib import Path

import fp_lib

SIGN_OFF_STEPS = [
    {"id": "drc_main", "name": "Main Metal/FEOL DRC", "ruleKey": "drc_rules", "required": True, "criterion": "0 top/design geometric violations (document foundry IO/density waivers separately)"},
    {"id": "drc_antenna", "name": "Multi-Layer Antenna DRC", "ruleKey": "antenna_rules", "required": True, "criterion": "0 antenna violations (add upper-metal jumpers or diodes as needed)"},
    {"id": "lvs", "name": "LVS (Layout vs Schematic)", "ruleKey": "lvs_rules", "required": True, "criterion": "CORRECT (100% ports, nets, and reduced devices matched)"},
    {"id": "erc", "name": "Explicit Power/Ground ERC", "ruleKey": "lvs_rules", "required": True, "criterion": "All power/ground PATHCHK checks executed with 0 top-level floating well/substrate errors"},
    {"id": "pex", "name": "RC/RCC Parasitic Extraction (xRC)", "ruleKey": "pex_rules", "required": True, "criterion": "Internal LVS CORRECT; audit differential cap mismatch and clock-to-analog coupling"},
    {"id": "lock_audit", "name": "OA Lock Cleanup", "ruleKey": None, "required": True, "criterion": "0 lingering .cdslck files on created cellviews"},
]


def safe_copy_name(original_cell: str, agent_tag: str = "ai", version: int = 1) -> str:
    """Enforce copy-on-write naming (<orig>_<agent> or <orig>_<agent>_vN) so originals remain strictly read-only."""
    tag = re.sub(r"[^a-z0-9]+", "", agent_tag.lower()) or "ai"
    if version < 1:
        raise ValueError("version must be >= 1")
    suffix = f"_{tag}" if version == 1 else f"_{tag}_v{version}"
    if original_cell.endswith(suffix):
        return original_cell
    return original_cell + suffix


def _load_signoff_config(work_dir: Path, profile_path: Path | None = None) -> dict:
    cfg = {"signoff": {}, "metal_rules": {}, "devices": {}}
    ws_cfg = work_dir / "dist" / "signoff-config.json"
    if ws_cfg.exists():
        raw = json.loads(ws_cfg.read_text(encoding="utf-8-sig"))
        for k in ("signoff", "metal_rules", "devices"):
            if isinstance(raw.get(k), dict):
                cfg[k].update(raw[k])
    if profile_path and Path(profile_path).exists():
        raw = json.loads(Path(profile_path).read_text(encoding="utf-8-sig"))
        for k in ("signoff", "metal_rules", "devices"):
            if isinstance(raw.get(k), dict):
                cfg[k].update(raw[k])
    return cfg


def _load_snapshot(snapshot_path: Path) -> dict:
    raw = Path(snapshot_path).read_text(encoding="utf-8-sig").strip()
    start = raw.index("{")
    end = raw.rindex("}") + 1
    obj = json.loads(raw[start:end])
    return obj["snapshot"] if isinstance(obj.get("snapshot"), dict) else obj


def _compute_abutments(oa_blocks: list[dict], design_items: dict, device_rules: dict) -> dict:
    """Detect abutted MOS rows and resistor+dummy stacks and attach oaAlignedCenter to affected blocks."""
    mos_groups = []
    res_groups = []
    by_id = {b["id"]: b for b in oa_blocks}

    # 1. Abutted same-master MOS rows (same y-center within 0.05, same height, horizontal edge gap <= 0.06 um)
    mos_blocks = [b for b in oa_blocks if b["kind"] in ("pmos", "nmos")]
    mos_blocks.sort(key=lambda b: (b["master"], round(0.5 * (b["oaBbox"][1] + b["oaBbox"][3]), 2), b["oaBbox"][0]))
    visited = set()
    for b in mos_blocks:
        if b["id"] in visited:
            continue
        x0, y0, x1, y1 = b["oaBbox"]
        cy = 0.5 * (y0 + y1)
        h = y1 - y0
        row = [b]
        visited.add(b["id"])
        # Sweep rightward for immediately abutted same-master units
        while True:
            tail = row[-1]
            tx1 = tail["oaBbox"][2]
            nxt = None
            for cand in mos_blocks:
                if cand["id"] in visited or cand["master"] != b["master"]:
                    continue
                cx0, cy0, cx1, cy1 = cand["oaBbox"]
                if abs(0.5 * (cy0 + cy1) - cy) <= 0.05 and abs((cy1 - cy0) - h) <= 0.05 and abs(cx0 - tx1) <= 0.06:
                    nxt = cand
                    break
            if not nxt:
                break
            row.append(nxt)
            visited.add(nxt["id"])
        if len(row) >= 2:
            rule = device_rules.get(b["master"], {})
            unit_w = round(row[0]["oaBbox"][2] - row[0]["oaBbox"][0], 4)
            pitch = round(float(rule.get("abut_pitch_um", unit_w)), 4)
            row_center_x = 0.5 * (row[0]["oaBbox"][0] + row[-1]["oaBbox"][2])
            start_cx = row_center_x - 0.5 * (len(row) - 1) * pitch
            members = []
            for idx, m in enumerate(row):
                acx = round(start_cx + idx * pitch, 4)
                acy = round(cy, 4)
                m["oaAlignedCenter"] = [acx, acy]
                members.append({"id": m["id"], "owner": m["owner"], "oaAlignedCenter": [acx, acy]})
            mos_groups.append({
                "master": b["master"],
                "kind": b["kind"],
                "count": len(row),
                "pitchUm": pitch,
                "rowCenterY": round(cy, 4),
                "members": members,
            })

    # 2. Vertical resistor + resistor-dummy stacks (same master, overlapping X, vertical edge gap <= 0.60 um)
    res_blocks = [b for b in oa_blocks if b["kind"] == "res"]
    res_blocks.sort(key=lambda b: (b["master"], round(0.5 * (b["oaBbox"][0] + b["oaBbox"][2]), 1), b["oaBbox"][1]))
    r_visited = set()
    for b in res_blocks:
        if b["id"] in r_visited:
            continue
        stack = [b]
        r_visited.add(b["id"])
        while True:
            top = stack[-1]
            tx0, ty0, tx1, ty1 = top["oaBbox"]
            nxt = None
            for cand in res_blocks:
                if cand["id"] in r_visited or cand["master"] != b["master"]:
                    continue
                cx0, cy0, cx1, cy1 = cand["oaBbox"]
                x_ov = min(tx1, cx1) - max(tx0, cx0)
                if x_ov > 0.5 * min(tx1 - tx0, cx1 - cx0) and -0.05 <= (cy0 - ty1) <= 0.60:
                    nxt = cand
                    break
            if not nxt:
                break
            stack.append(nxt)
            r_visited.add(nxt["id"])
        if len(stack) >= 2:
            rule = device_rules.get(b["master"], {})
            default_sp = float(rule.get("seg_sp_um", 0.25))

            def poly_span_y(blk):
                it = design_items.get(blk["owner"], {})
                rg = it.get("resGeom")
                if rg:
                    return rg["series"] * rg["w"] + (rg["series"] - 1) * rg["segSp"], rg["segSp"]
                # Fallback: strip estimated margin (default 0.60 um)
                lm, wm = rule.get("res_margin_um", [1.2, 0.6])
                raw_h = blk["oaBbox"][3] - blk["oaBbox"][1]
                return max(0.2, raw_h - wm), default_sp

            # Anchor the stack on its tallest (primary active) resistor; snap neighbors symmetrically at exact native segSp!
            anchor_idx = max(range(len(stack)), key=lambda i: stack[i]["oaBbox"][3] - stack[i]["oaBbox"][1])
            anchor = stack[anchor_idx]
            ax0, ay0, ax1, ay1 = anchor["oaBbox"]
            anchor_cx = round(0.5 * (ax0 + ax1), 4)
            anchor_cy = round(0.5 * (ay0 + ay1), 4)
            spans = [poly_span_y(blk) for blk in stack]
            aligned_y = [0.0] * len(stack)
            aligned_y[anchor_idx] = anchor_cy
            for i in range(anchor_idx + 1, len(stack)):
                prev_span, prev_sp = spans[i - 1]
                cur_span, cur_sp = spans[i]
                sp = min(prev_sp, cur_sp)
                aligned_y[i] = round(aligned_y[i - 1] + 0.5 * (prev_span + cur_span) + sp, 4)
            for i in range(anchor_idx - 1, -1, -1):
                next_span, next_sp = spans[i + 1]
                cur_span, cur_sp = spans[i]
                sp = min(next_sp, cur_sp)
                aligned_y[i] = round(aligned_y[i + 1] - 0.5 * (next_span + cur_span) - sp, 4)

            members = []
            for idx, blk in enumerate(stack):
                blk["oaAlignedCenter"] = [anchor_cx, aligned_y[idx]]
                members.append({
                    "id": blk["id"],
                    "owner": blk["owner"],
                    "polySpanY": round(spans[idx][0], 4),
                    "segSpUm": round(spans[idx][1], 4),
                    "oaAlignedCenter": [anchor_cx, aligned_y[idx]],
                })
            res_groups.append({
                "master": b["master"],
                "anchor": anchor["id"],
                "segSpUm": round(spans[anchor_idx][1], 4),
                "members": members,
            })

    return {"mosGroups": mos_groups, "resistorGroups": res_groups}


def export_oa_blueprint(
    work_dir: Path,
    master: str,
    out_path: Path,
    agent_tag: str = "ai",
    version: int = 1,
    independent_review: bool = True,
    state_path: Path | None = None,
    snapshot_path: Path | None = None,
    profile_path: Path | None = None,
) -> dict:
    """Convert live web snapshot (or workspace state) top-down coords into OA bottom-up blueprint
    with copy-on-write target, upfront signoff rulefiles, and native-pitch abutment calibration.
    """
    work_dir = Path(work_dir)
    design = fp_lib.load_design(work_dir)
    if master not in design["cells"]:
        raise ValueError(f"Master {master!r} not found in workspace design.js")
    design_items = {it["name"]: it for it in design["cells"][master].get("items", [])}
    signoff_cfg = _load_signoff_config(work_dir, profile_path)

    coord_source = "workspace_state"
    if snapshot_path:
        snap = _load_snapshot(snapshot_path)
        if snap.get("master") and snap["master"] != master:
            raise ValueError(f"Snapshot master {snap['master']!r} differs from requested {master!r}")
        if snap.get("overlapPairs"):
            raise ValueError(f"Refusing to build OA blueprint: {len(snap['overlapPairs'])} overlaps remain in live snapshot")
        raw_blocks = []
        for b in snap["blocks"]:
            if b["w"] <= 0 or b["h"] <= 0:
                continue
            bid = b["path"].split("/")[-1]
            raw_blocks.append({
                "id": bid,
                "owner": b.get("owner") or bid,
                "master": b["master"],
                "kind": b["kind"],
                "orientation": int(b["orientation"]),
                "x": float(b["x"]),
                "y": float(b["y"]),
                "w": float(b["w"]),
                "h": float(b["h"]),
                "nets": b.get("nets", {}),
            })
        ox = min(b["x"] for b in raw_blocks)
        oy = min(b["y"] for b in raw_blocks)
        w = max(b["x"] + b["w"] for b in raw_blocks) - ox
        h = max(b["y"] + b["h"] for b in raw_blocks) - oy
        coord_source = "live_browser_snapshot"
    else:
        rep = fp_lib.report_module(work_dir, master, state_path)
        if rep["overlaps"] > 0:
            raise ValueError(f"Refusing to build OA blueprint: {rep['overlaps']} physical overlaps remain in {master}")
        bbox = rep["bbox"]
        ox, oy, w, h = bbox["ox"], bbox["oy"], bbox["w"], bbox["h"]
        raw_blocks = [b for b in rep["blocks"] if b["w"] > 0 and b["h"] > 0]

    lib, cell = master.split("/", 1)
    target_cell = safe_copy_name(cell, agent_tag=agent_tag, version=version)

    def y_to_oa(y_web: float) -> float:
        return round((oy + h) - y_web, 4)

    def x_to_oa(x_web: float) -> float:
        return round(x_web - ox, 4)

    cal_file = work_dir / "dist" / "pcell-calibration.json"
    cal_variants = (json.loads(cal_file.read_text(encoding="utf-8-sig")).get("variants", {}) if cal_file.exists() else {})

    def _transform_oa_local_box(lbox, rw, rh, orient, oa_bb):
        # Transform local OA Y-up box [0..rw, 0..rh] into placed oaBbox according to web orientation index 0..7
        cx_l, cy_l = rw / 2.0, rh / 2.0
        ocx, ocy = 0.5 * (oa_bb[0] + oa_bb[2]), 0.5 * (oa_bb[1] + oa_bb[3])
        pts = []
        for px, py in ((lbox[0], lbox[1]), (lbox[2], lbox[1]), (lbox[2], lbox[3]), (lbox[0], lbox[3])):
            dx = -(px - cx_l) if orient >= 4 else (px - cx_l)
            dy = py - cy_l
            r = orient % 4
            # Note: web clockwise 90 deg == OA Y-up counter-clockwise -90 deg
            if r == 1:
                rx, ry = dy, -dx
            elif r == 2:
                rx, ry = -dx, -dy
            elif r == 3:
                rx, ry = -dy, dx
            else:
                rx, ry = dx, dy
            pts.append((ocx + rx, ocy + ry))
        return [
            round(min(p[0] for p in pts), 4),
            round(min(p[1] for p in pts), 4),
            round(max(p[0] for p in pts), 4),
            round(max(p[1] for p in pts), 4),
        ]

    oa_blocks = []
    cal_blocks = 0
    max_mismatch = 0.0
    for b in raw_blocks:
        oa_bb = [x_to_oa(b["x"]), y_to_oa(b["y"] + b["h"]), x_to_oa(b["x"] + b["w"]), y_to_oa(b["y"])]
        it_spec = design_items.get(b["owner"], {})
        cal_key = it_spec.get("pcellCal")
        cal = cal_variants.get(cal_key) if cal_key else None
        blk_entry = {
            "id": b["id"],
            "owner": b["owner"],
            "master": b["master"],
            "kind": b["kind"],
            "orientation": fp_lib.POSE_NAMES[b["orientation"]],
            "webBbox": [round(b["x"], 4), round(b["y"], 4), round(b["x"] + b["w"], 4), round(b["y"] + b["h"], 4)],
            "oaBbox": oa_bb,
            "oaCenter": [round(0.5 * (oa_bb[0] + oa_bb[2]), 4), round(0.5 * (oa_bb[1] + oa_bb[3]), 4)],
            "nets": b["nets"],
        }
        if cal:
            cal_blocks += 1
            rw, rh = cal["realSize"]
            ow, oh = oa_bb[2] - oa_bb[0], oa_bb[3] - oa_bb[1]
            # Account for 90/270 deg rotations swapping w/h
            exp_w, exp_h = (rh, rw) if (b["orientation"] % 2 == 1) else (rw, rh)
            mismatch = round(max(abs(ow - exp_w), abs(oh - exp_h)), 4)
            max_mismatch = max(max_mismatch, mismatch)
            blk_entry["pcellCal"] = cal_key
            blk_entry["realSize"] = cal["realSize"]
            blk_entry["originOffset"] = cal["originOffset"]
            blk_entry["sizeMismatchUm"] = mismatch
            oa_terms = {}
            for tname, tpins in cal.get("terminals", {}).items():
                oa_terms[tname] = [
                    {
                        "layer": tp["layer"],
                        "metal": tp.get("metal"),
                        "oaBox": _transform_oa_local_box(tp["oaLocalBox"], rw, rh, b["orientation"], oa_bb),
                    }
                    for tp in tpins
                ]
            blk_entry["oaTerminals"] = oa_terms
        oa_blocks.append(blk_entry)

    abutment = _compute_abutments(oa_blocks, design_items, signoff_cfg.get("devices", {}))

    rt_path = work_dir / "dist" / "routing-plan.js"
    oa_routing = {"guardRings": [], "wires": [], "vias": [], "ports": []}
    if rt_path.exists():
        rt_all = fp_lib.load_js_object(rt_path)
        rt = (rt_all.get("masters") or {}).get(master)
        if rt:
            for gr in rt.get("guardRings", []):
                ox0, oy0, ox1, oy1 = gr["outer"]
                ix0, iy0, ix1, iy1 = gr["inner"]
                oa_routing["guardRings"].append({
                    "id": gr["id"],
                    "type": gr["type"],
                    "net": gr["net"],
                    "oaOuter": [x_to_oa(ox0), y_to_oa(oy1), x_to_oa(ox1), y_to_oa(oy0)],
                    "oaInner": [x_to_oa(ix0), y_to_oa(iy1), x_to_oa(ix1), y_to_oa(iy0)],
                })
            for seg in rt.get("wires", []):
                lyr, net, x0, y0, x1, y1, mw = seg[:7]
                role = seg[7] if len(seg) > 7 else "sig"
                oa_routing["wires"].append({
                    "layer": lyr, "net": net,
                    "p1": [x_to_oa(x0), y_to_oa(y0)],
                    "p2": [x_to_oa(x1), y_to_oa(y1)],
                    "width": round(float(mw), 4),
                    "role": role,
                })
            for v in rt.get("vias", []):
                vtype, net, vx, vy = v[:4]
                vsz = float(v[4]) if len(v) > 4 and v[4] else 0.24
                oa_routing["vias"].append({
                    "vtype": vtype, "net": net, "xy": [x_to_oa(vx), y_to_oa(vy)], "size": round(vsz, 4),
                })
            for p in rt.get("ports", []):
                oa_routing["ports"].append({
                    "name": p["name"], "net": p["net"], "xy": [x_to_oa(p["x"]), y_to_oa(p["y"])],
                    "layer": p.get("layer", "M2"),
                })

    signoff_rules = signoff_cfg.get("signoff", {})
    checklist = []
    missing_rules = []
    for step in SIGN_OFF_STEPS:
        rk = step["ruleKey"]
        rpath = signoff_rules.get(rk) if rk else None
        if rk and not rpath and rk not in missing_rules:
            missing_rules.append(rk)
        checklist.append({**step, "ruleFile": rpath})

    blueprint = {
        "schema": "oa-blueprint-v1.3",
        "coordinateSource": coord_source,
        "sourceMaster": master,
        "copyOnWriteTarget": {"lib": lib, "cell": target_cell, "view": "layout", "originalReadOnly": True},
        "dimensionsUm": {"width": round(w, 4), "height": round(h, 4), "area": round(w * h, 2)},
        "calibrationAudit": {
            "calibratedBlocks": cal_blocks,
            "totalBlocks": len(oa_blocks),
            "maxSizeMismatchUm": round(max_mismatch, 4),
            "isStrictOneToOne": cal_blocks > 0 and max_mismatch <= 0.05,
        },
        "blocks": oa_blocks,
        "abutment": abutment,
        "routing": oa_routing,
        "signoffConfig": signoff_rules,
        "missingSignoffRules": missing_rules,
        "signoffChecklist": checklist,
        "independentReview": {
            "enabled": bool(independent_review),
            "rounds": [
                {
                    "round": 1,
                    "stage": "pre_oa_web_review",
                    "scope": "Independent agent audits web floorplan symmetry, matching centroids, abutment groups, guard rings, metal rules, and cross-hierarchy DRC before writing OA.",
                    "gate": "APPROVE or CONDITIONAL_APPROVE with 0 P0",
                },
                {
                    "round": 2,
                    "stage": "post_oa_silicon_review",
                    "scope": "Independent agent audits generated OA/GDS against web blueprint, Calibre DRC/Antenna/LVS/ERC/PEX reports, and verifies 0 .cdslck & untouched originals.",
                    "gate": "APPROVE with 0 P0/P1",
                },
            ] if independent_review else [],
        },
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(blueprint, indent=2, ensure_ascii=False), encoding="utf-8")
    return blueprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--master", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--agent-tag", default="ai")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--no-independent-review", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--snapshot", type=Path, help="live browser snapshot JSON (takes priority over workspace state)")
    parser.add_argument("--profile", type=Path, help="optional PDK profile JSON with signoff rulefiles & pitch calibration")
    args = parser.parse_args()
    bp = export_oa_blueprint(
        args.work,
        args.master,
        args.out,
        agent_tag=args.agent_tag,
        version=args.version,
        independent_review=not args.no_independent_review,
        state_path=args.state,
        snapshot_path=args.snapshot,
        profile_path=args.profile,
    )
    print(json.dumps({
        "out": str(args.out.resolve()),
        "coordinateSource": bp["coordinateSource"],
        "target": bp["copyOnWriteTarget"],
        "blocks": len(bp["blocks"]),
        "mosAbuttedGroups": len(bp["abutment"]["mosGroups"]),
        "resistorAbuttedGroups": len(bp["abutment"]["resistorGroups"]),
        "wires": len(bp["routing"]["wires"]),
        "missingSignoffRules": bp["missingSignoffRules"],
        "independentReview": bp["independentReview"]["enabled"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
