"""Headless high-resolution PNG renderer for floorplan & routing engineering / AI review.
Requires matplotlib (optional dependency; core floorplan workbench stays stdlib-only).
"""
import argparse
import json
import math
from pathlib import Path

import fp_lib

COLORS = {
    "pmos": ("#f8c6d0", "#c23b5a"),
    "nmos": ("#c4e2fa", "#2166ac"),
    "cap": ("#c7ebd0", "#1b7837"),
    "idealC": ("#d9f0a3", "#4d9221"),
    "res": ("#fde0b6", "#d95f02"),
    "idealR": ("#fee391", "#cc4c02"),
    "probe": ("#e0e0e0", "#666666"),
    "hard": ("#decbe4", "#6a3d9a"),
    "sub": ("#eef1f5", "#3b4c5e"),
}

METAL_COLORS = {
    "M1": "#2563eb",
    "M2": "#dc2626",
    "M3": "#9333ea",
    "M4": "#d97706",
    "M5": "#db2777",
    "M6": "#059669",
}

GR_COLORS = {
    "GUARD_NW": "#0d9488",
    "GUARD_ISO": "#db2777",
    "GUARD_PSUB": "#16a34a",
}


def render_module(
    work_dir: Path,
    master: str,
    out_png: Path,
    state_path: Path | None = None,
    title_suffix: str = "",
    highlight_nets: list[str] | None = None,
    sym_axis_x: float | None = None,
    sym_axis_y: float | None = None,
    show_routing: bool = False,
):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    work_dir = Path(work_dir)
    rep = fp_lib.report_module(work_dir, master, state_path)
    blocks = [b for b in rep["blocks"] if b["w"] > 0 and b["h"] > 0]
    if blocks:
        loc_ox = min(b["x"] for b in blocks)
        loc_oy = min(b["y"] for b in blocks)
        loc_w = max(b["x"] + b["w"] for b in blocks) - loc_ox
        loc_h = max(b["y"] + b["h"] for b in blocks) - loc_oy
        bbox = {
            "ox": round(loc_ox, 3),
            "oy": round(loc_oy, 3),
            "w": round(loc_w, 3),
            "h": round(loc_h, 3),
            "area": round(loc_w * loc_h, 2),
            "aspect": round(loc_w / max(loc_h, 1e-6), 3),
        }
        rep["bbox"] = bbox
    else:
        bbox = rep["bbox"]
    dummies = {d["owner"]: d for d in rep["dummies"]}

    routing = None
    if show_routing:
        rt_path = work_dir / "dist" / "routing-plan.js"
        if rt_path.exists():
            rt_all = fp_lib.load_js_object(rt_path)
            routing = (rt_all.get("masters") or {}).get(master)

    w, h = max(bbox["w"], 1.0), max(bbox["h"], 1.0)
    aspect = w / h
    fig_w = min(14.0, max(7.5, 8.5 * math.sqrt(max(0.4, min(2.5, aspect)))))
    fig_h = min(11.0, max(5.5, fig_w / max(0.55, min(2.2, aspect)) + 1.0))

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=150)
    ax.set_facecolor("#fafafa")

    ox, oy = bbox["ox"], bbox["oy"]
    ax.add_patch(
        patches.Rectangle((ox, oy), w, h, fill=False, edgecolor="#222222", linewidth=1.2, linestyle="--", zorder=1)
    )

    if routing:
        for gr in routing.get("guardRings", []):
            ox0, oy0, ox1, oy1 = gr["outer"]
            ix0, iy0, ix1, iy1 = gr["inner"]
            col = GR_COLORS.get(gr.get("type", "GUARD_PSUB"), "#16a34a")
            # Draw 4 frame strips so inner region stays transparent
            strips = [
                (ox0, oy0, ox1 - ox0, iy0 - oy0),
                (ox0, iy1, ox1 - ox0, oy1 - iy1),
                (ox0, iy0, ix0 - ox0, iy1 - iy0),
                (ix1, iy0, ox1 - ix1, iy1 - iy0),
            ]
            for sx, sy, sw, sh in strips:
                if sw > 0 and sh > 0:
                    ax.add_patch(patches.Rectangle((sx, sy), sw, sh, facecolor=col, edgecolor="none", alpha=0.28, zorder=1.5))
            ax.add_patch(patches.Rectangle((ox0, oy0), ox1 - ox0, oy1 - oy0, fill=False, edgecolor=col, linewidth=0.9, zorder=1.6))

    def layer_order(b):
        if b["isSub"]:
            return 0
        if b["kind"] in ("cap", "idealC", "res", "idealR"):
            return 1
        if b["hard"]:
            return 2
        return 3

    for b in sorted(blocks, key=layer_order):
        if b["isSub"]:
            fc, ec, alpha = *COLORS["sub"], 0.72
        elif b["hard"]:
            fc, ec, alpha = *COLORS["hard"], 0.85
        else:
            fc, ec = COLORS.get(b["kind"], ("#e5e5e5", "#444444"))
            alpha = 0.65 if b["kind"] in ("cap", "idealC", "res", "idealR") else 0.88

        is_dummy = b["owner"] in dummies
        ls = ":" if is_dummy else "-"
        hatch = "///" if is_dummy and dummies[b["owner"]]["status"] == "shorted" else ("..." if is_dummy else None)

        ax.add_patch(
            patches.Rectangle(
                (b["x"], b["y"]),
                b["w"],
                b["h"],
                facecolor=fc,
                edgecolor=ec,
                linewidth=0.9 if len(blocks) < 120 else 0.55,
                linestyle=ls,
                hatch=hatch,
                alpha=alpha,
                zorder=2 + layer_order(b),
            )
        )

        # Standard-cell VDD rail bar for instant R0/MY vs MX/R180 rail-abutment inspection
        if b["hard"]:
            bar_h = min(0.45, b["h"] * 0.14)
            if b["orientation"] in (0, 4):
                ax.add_patch(patches.Rectangle((b["x"], b["y"]), b["w"], bar_h, facecolor="#2e7d32", edgecolor="none", alpha=0.8, zorder=5.2))
            elif b["orientation"] in (2, 6):
                ax.add_patch(patches.Rectangle((b["x"], b["y"] + b["h"] - bar_h), b["w"], bar_h, facecolor="#2e7d32", edgecolor="none", alpha=0.8, zorder=5.2))

        rel_w, rel_h = b["w"] / w, b["h"] / h
        if rel_w > 0.018 and rel_h > 0.018:
            lbl = b["id"]
            if b["isSub"]:
                lbl = f"{b['id']}\n{b['master'].split('/')[-1]}\n{fp_lib.POSE_NAMES[b['orientation']]}"
            elif b["hard"]:
                short_m = b["master"].split("/")[-1]
                lbl = f"{b['id']}\n{short_m[:8]}" if rel_w > 0.045 and rel_h > 0.045 else b["id"]
            elif b["owner"] != b["id"]:
                lbl = b["id"].replace("@1.", ".") if "@1." in b["id"] else b["id"].replace("@", ".")
                if len(blocks) > 100:
                    lbl = b["owner"]
            elif b["orientation"] != 0:
                lbl = f"{b['id']}({fp_lib.POSE_NAMES[b['orientation']]})"
            fs = max(4.5, min(8.5, 110.0 * min(rel_w, rel_h)))
            if b["isSub"]:
                fs = max(6.5, min(9.5, fs))
            ax.text(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, lbl, ha="center", va="center", fontsize=fs, color="#111111", zorder=8, clip_on=True)

    if routing:
        for seg in routing.get("wires", []):
            lyr, _net, x0, y0, x1, y1, mw = seg[:7]
            hw = mw * 0.5
            col = METAL_COLORS.get(lyr, "#475569")
            ax.add_patch(
                patches.Rectangle(
                    (min(x0, x1) - hw, min(y0, y1) - hw),
                    abs(x1 - x0) + mw,
                    abs(y1 - y0) + mw,
                    facecolor=col,
                    edgecolor="none",
                    alpha=0.72,
                    zorder=9.2,
                )
            )
        for v in routing.get("vias", []):
            vx, vy = v[2], v[3]
            vsz = float(v[4]) if len(v) > 4 and v[4] else 0.24
            ax.add_patch(
                patches.Rectangle((vx - vsz / 2, vy - vsz / 2), vsz, vsz, facecolor="#ffffff", edgecolor="#111111", linewidth=0.4, zorder=9.6)
            )
        for p in routing.get("ports", []):
            ax.scatter([p["x"]], [p["y"]], color="#0f766e", s=18, zorder=10.5)
            ax.text(p["x"] + 0.15, p["y"] - 0.15, p["name"], fontsize=6.5, color="#0f172a", zorder=10.6)

    if sym_axis_x is not None:
        ax.axvline(sym_axis_x, color="#e31a1c", linestyle="-.", linewidth=1.0, alpha=0.75, zorder=11)
    if sym_axis_y is not None:
        ax.axhline(sym_axis_y, color="#e31a1c", linestyle="-.", linewidth=1.0, alpha=0.75, zorder=11)

    for ov in rep["overlapPairs"]:
        ax.add_patch(
            patches.Rectangle((ov["x"], ov["y"]), ov["w"], ov["h"], facecolor="red", edgecolor="darkred", alpha=0.55, linewidth=1.5, zorder=15)
        )

    nets_to_draw = highlight_nets if highlight_nets is not None else ([] if routing else [n["net"] for n in rep["topNets"][:5]])
    fly_colors = ["#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b"]
    if nets_to_draw and len(blocks) <= 250:
        for idx, net in enumerate(nets_to_draw[:6]):
            pts = [(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2) for b in blocks if net in b["nets"].values()]
            if len(pts) < 2 or len(pts) > 35:
                continue
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            col = fly_colors[idx % len(fly_colors)]
            for px, py in pts:
                ax.plot([cx, px], [cy, py], color=col, linewidth=0.7, alpha=0.45, linestyle="--", zorder=7)
            ax.scatter([cx], [cy], color=col, s=16, zorder=10, label=f"net:{net} ({len(pts)})")

    vx0, vy0, vx1, vy1 = ox, oy, ox + w, oy + h
    if routing:
        for gr in routing.get("guardRings", []):
            gx0, gy0, gx1, gy1 = gr["outer"]
            vx0, vy0, vx1, vy1 = min(vx0, gx0), min(vy0, gy0), max(vx1, gx1), max(vy1, gy1)
        for seg in routing.get("wires", []):
            _, _, x0, y0, x1, y1, mw = seg[:7]
            hw = mw * 0.5
            vx0, vy0 = min(vx0, min(x0, x1) - hw), min(vy0, min(y0, y1) - hw)
            vx1, vy1 = max(vx1, max(x0, x1) + hw), max(vy1, max(y0, y1) + hw)
        for p in routing.get("ports", []):
            vx0, vy0 = min(vx0, p["x"]), min(vy0, p["y"])
            vx1, vy1 = max(vx1, p["x"]), max(vy1, p["y"])
    vw, vh = max(vx1 - vx0, 1.0), max(vy1 - vy0, 1.0)
    pad_x, pad_y = vw * 0.08, vh * 0.08
    ax.set_xlim(vx0 - pad_x, vx1 + pad_x)
    ax.set_ylim(vy1 + pad_y, vy0 - pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X (µm)")
    ax.set_ylabel("Y (µm) [top-down]")
    ax.grid(True, linestyle=":", linewidth=0.4, alpha=0.5)

    m = rep["metrics"]
    rt_note = f" | Routing: {len(routing.get('wires', []))}W/{len(routing.get('vias', []))}V" if routing else ""
    ax.set_title(
        f"{master} {title_suffix}\n"
        f"Box: {bbox['w']:.2f} x {bbox['h']:.2f} µm (AR={bbox['aspect']:.2f}) | "
        f"Blocks: {len(blocks)} | Overlaps: {rep['overlaps']} | "
        f"SigHPWL: {m['signalHpwl']:.1f} µm{rt_note}",
        fontsize=10,
        fontweight="bold",
    )
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="upper right", fontsize=7, framealpha=0.85)

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
    return rep


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--master", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--title", default="")
    parser.add_argument("--routing", action="store_true", help="overlay Guard Rings, wires, vias, and ports from routing-plan.js")
    parser.add_argument("--sym-x", type=float)
    parser.add_argument("--sym-y", type=float)
    parser.add_argument("--nets", nargs="*")
    args = parser.parse_args()
    rep = render_module(
        args.work,
        args.master,
        args.out,
        state_path=args.state,
        title_suffix=args.title,
        highlight_nets=args.nets,
        sym_axis_x=args.sym_x,
        sym_axis_y=args.sym_y,
        show_routing=args.routing,
    )
    print(json.dumps({"out": str(args.out.resolve()), "bbox": rep["bbox"], "overlaps": rep["overlaps"], "hpwl": rep["metrics"]["signalHpwl"]}))


if __name__ == "__main__":
    main()
