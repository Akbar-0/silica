"""Virtuoso OA layout generation blueprint, copy-on-write naming guard, Calibre signoff checklist,
and Independent Dual-Agent Review packet builder.
"""
import argparse
import json
import re
from pathlib import Path

import fp_lib

SIGN_OFF_STEPS = [
    {"id": "drc_main", "name": "Main Metal/FEOL DRC", "required": True, "criterion": "0 top/design geometric violations (document foundry IO/density waivers separately)"},
    {"id": "drc_antenna", "name": "Multi-Layer Antenna DRC", "required": True, "criterion": "0 antenna violations (add upper-metal jumpers or diodes as needed)"},
    {"id": "lvs", "name": "LVS (Layout vs Schematic)", "required": True, "criterion": "CORRECT (100% ports, nets, and reduced devices matched)"},
    {"id": "erc", "name": "Explicit Power/Ground ERC", "required": True, "criterion": "All power/ground PATHCHK checks executed with 0 top-level floating well/substrate errors"},
    {"id": "pex", "name": "RC/RCC Parasitic Extraction (xRC)", "required": True, "criterion": "Internal LVS CORRECT; audit differential cap mismatch and clock-to-analog coupling"},
    {"id": "lock_audit", "name": "OA Lock Cleanup", "required": True, "criterion": "0 lingering .cdslck files on created cellviews"},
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


def export_oa_blueprint(
    work_dir: Path,
    master: str,
    out_path: Path,
    agent_tag: str = "ai",
    version: int = 1,
    independent_review: bool = True,
    state_path: Path | None = None,
) -> dict:
    """Convert web top-down coordinates (Y down) into OA bottom-up coordinates (Y up) for safe OA generation."""
    work_dir = Path(work_dir)
    rep = fp_lib.report_module(work_dir, master, state_path)
    if rep["overlaps"] > 0:
        raise ValueError(f"Refusing to build OA blueprint: {rep['overlaps']} physical overlaps remain in {master}")

    lib, cell = master.split("/", 1)
    target_cell = safe_copy_name(cell, agent_tag=agent_tag, version=version)
    bbox = rep["bbox"]
    ox, oy, w, h = bbox["ox"], bbox["oy"], bbox["w"], bbox["h"]

    def y_to_oa(y_web: float) -> float:
        return round((oy + h) - y_web, 4)

    def x_to_oa(x_web: float) -> float:
        return round(x_web - ox, 4)

    oa_blocks = []
    for b in rep["blocks"]:
        if b["w"] <= 0 or b["h"] <= 0:
            continue
        oa_blocks.append({
            "id": b["id"],
            "owner": b["owner"],
            "master": b["master"],
            "kind": b["kind"],
            "orientation": fp_lib.POSE_NAMES[b["orientation"]],
            "webBbox": [round(b["x"], 4), round(b["y"], 4), round(b["x"] + b["w"], 4), round(b["y"] + b["h"], 4)],
            "oaBbox": [x_to_oa(b["x"]), y_to_oa(b["y"] + b["h"]), x_to_oa(b["x"] + b["w"]), y_to_oa(b["y"])],
            "nets": b["nets"],
        })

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

    blueprint = {
        "schema": "oa-blueprint-v1",
        "sourceMaster": master,
        "copyOnWriteTarget": {"lib": lib, "cell": target_cell, "view": "layout", "originalReadOnly": True},
        "dimensionsUm": {"width": round(w, 4), "height": round(h, 4), "area": round(w * h, 2)},
        "blocks": oa_blocks,
        "routing": oa_routing,
        "signoffChecklist": SIGN_OFF_STEPS,
        "independentReview": {
            "enabled": bool(independent_review),
            "rounds": [
                {
                    "round": 1,
                    "stage": "pre_oa_web_review",
                    "scope": "Independent agent audits web floorplan symmetry, matching centroids, guard rings, metal rules, and cross-hierarchy DRC before writing OA.",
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
    args = parser.parse_args()
    bp = export_oa_blueprint(
        args.work,
        args.master,
        args.out,
        agent_tag=args.agent_tag,
        version=args.version,
        independent_review=not args.no_independent_review,
        state_path=args.state,
    )
    print(json.dumps({
        "out": str(args.out.resolve()),
        "target": bp["copyOnWriteTarget"],
        "blocks": len(bp["blocks"]),
        "wires": len(bp["routing"]["wires"]),
        "independentReview": bp["independentReview"]["enabled"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
