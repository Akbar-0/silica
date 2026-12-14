"""Generic read-only OA layout reverse-importer:
1. Emits read-only SKILL (`dbOpenCellViewByType ... "r"`) to dump an existing layout cellview's
   instances, vias, labels, rectangles, paths, and orthogonal polygons.
2. Parses the dump, decomposes orthogonal polygons into exact disjoint horizontal scanline rectangles,
   normalizes coordinates into web top-down coordinates, and writes `dist/routing-plan.js`.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import fp_lib

DEFAULT_LAYER_MAP = {
    "METAL1": "M1", "MET1": "M1", "M1": "M1",
    "METAL2": "M2", "MET2": "M2", "M2": "M2",
    "METAL3": "M3", "MET3": "M3", "M3": "M3",
    "METAL4": "M4", "MET4": "M4", "M4": "M4",
    "METAL5": "M5", "MET5": "M5", "M5": "M5",
    "METAL6": "M6", "MET6": "M6", "M6": "M6",
}

DEFAULT_VIA_MAP = {
    "VIA12": "VIA12", "VIA1": "VIA12", "M2_M1": "VIA12",
    "VIA23": "VIA23", "VIA2": "VIA23", "M3_M2": "VIA23",
    "VIA34": "VIA34", "VIA3": "VIA34", "M4_M3": "VIA34",
    "VIA45": "VIA45", "VIA4": "VIA45", "M5_M4": "VIA45",
    "VIA56": "VIA56", "VIA5": "VIA56", "M6_M5": "VIA56",
}


def skill_lit(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def make_layout_dump_skill(lib: str, cell: str, out_path: str, view: str = "layout") -> str:
    """Return a strictly read-only SKILL script that dumps geometry of lib/cell/view."""
    return f"""; Read-only OA layout geometry exporter for Virtuoso Floorplan reverse-import
let((cv fp bb)
  cv = dbOpenCellViewByType({skill_lit(lib)} {skill_lit(cell)} {skill_lit(view)} "maskLayout" "r")
  when(!cv error("Cannot open read-only layout %s/%s/%s" {skill_lit(lib)} {skill_lit(cell)} {skill_lit(view)}))
  fp = outfile({skill_lit(out_path)} "w")
  when(!fp dbClose(cv) error("Cannot write %s" {skill_lit(out_path)}))
  bb = cv~>bBox
  fprintf(fp "CELL %s %g %g %g %g\\n" {skill_lit(lib + "/" + cell)} caar(bb) cadar(bb) caadr(bb) cadadr(bb))
  foreach(inst cv~>instances
    let((ib)
      ib = inst~>bBox
      fprintf(fp "INST %s %s %s %g %g %g %g %g %g\\n"
        (inst~>name || "I") (inst~>cellName || "cell") (inst~>orient || "R0")
        car(inst~>xy) cadr(inst~>xy) caar(ib) cadar(ib) caadr(ib) cadadr(ib))
    )
  )
  foreach(v cv~>vias
    let((vb vname)
      vb = v~>bBox
      vname = (v~>viaHeader~>viaDefName || "VIA")
      fprintf(fp "VIA %s %g %g %g %g %g %g\\n"
        vname car(v~>origin) cadr(v~>origin) caar(vb) cadar(vb) caadr(vb) cadadr(vb))
    )
  )
  foreach(sh cv~>shapes
    let((ot lyr purp sb netName)
      ot = sh~>objType
      lyr = (sh~>layerName || "")
      purp = (sh~>purpose || "drawing")
      sb = sh~>bBox
      netName = (sh~>net~>name || "")
      cond(
        (ot == "label"
          fprintf(fp "LBL %s %s %s %g %g\\n" lyr purp (sprintf nil "%L" (sh~>theLabel || "")) car(sh~>xy) cadr(sh~>xy))
        )
        (ot == "rect"
          fprintf(fp "RECT %s %s %g %g %g %g %s\\n" lyr purp caar(sb) cadar(sb) caadr(sb) cadadr(sb) (if(netName != "" netName "-")))
        )
        (ot == "path"
          fprintf(fp "PATH %s %s %g %g %g %g %g %s" lyr purp (sh~>width || 0.2) caar(sb) cadar(sb) caadr(sb) cadadr(sb) (if(netName != "" netName "-")))
          foreach(pt sh~>points fprintf(fp " %g,%g" car(pt) cadr(pt)))
          fprintf(fp "\\n")
        )
        (ot == "polygon"
          fprintf(fp "POLY %s %s %g %g %g %g %s" lyr purp caar(sb) cadar(sb) caadr(sb) cadadr(sb) (if(netName != "" netName "-")))
          foreach(pt sh~>points fprintf(fp " %g,%g" car(pt) cadr(pt)))
          fprintf(fp "\\n")
        )
      )
    )
  )
  close(fp)
  dbClose(cv)
  t
)
"""


def parse_dump(path: Path) -> dict:
    cells = {}
    cur = None
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        toks = raw.split()
        if not toks:
            continue
        k = toks[0]
        if k == "CELL":
            cur = toks[1]
            cells[cur] = {
                "bbox": [float(x) for x in toks[2:6]],
                "insts": [], "vias": [], "lbls": [], "rects": [], "paths": [], "polys": [],
            }
        elif k == "INST":
            cells[cur]["insts"].append({
                "name": toks[1], "cell": toks[2], "orient": toks[3],
                "xy": (float(toks[4]), float(toks[5])),
                "bb": [float(x) for x in toks[6:10]],
            })
        elif k == "VIA":
            cells[cur]["vias"].append({
                "vdef": toks[1], "xy": (float(toks[2]), float(toks[3])),
                "bb": [float(x) for x in toks[4:8]],
            })
        elif k == "LBL":
            cells[cur]["lbls"].append({
                "lyr": toks[1], "purp": toks[2], "label": toks[3].strip('"'),
                "xy": (float(toks[4]), float(toks[5])),
            })
        elif k == "RECT":
            net = toks[7] if len(toks) > 7 and toks[7] != "-" else ""
            cells[cur]["rects"].append({
                "lyr": toks[1], "purp": toks[2], "bb": [float(x) for x in toks[3:7]], "net": net,
            })
        elif k == "PATH":
            has_net = len(toks) > 8 and "," not in toks[8]
            net = toks[8] if has_net and toks[8] != "-" else ""
            pts_start = 9 if has_net else 8
            pts = [tuple(float(v) for v in t.split(",")) for t in toks[pts_start:]]
            cells[cur]["paths"].append({
                "lyr": toks[1], "purp": toks[2], "w": float(toks[3]),
                "bb": [float(x) for x in toks[4:8]], "net": net, "pts": pts,
            })
        elif k == "POLY":
            has_net = len(toks) > 7 and "," not in toks[7]
            net = toks[7] if has_net and toks[7] != "-" else ""
            pts_start = 8 if has_net else 7
            pts = [tuple(float(v) for v in t.split(",")) for t in toks[pts_start:]]
            cells[cur]["polys"].append({
                "lyr": toks[1], "purp": toks[2],
                "bb": [float(x) for x in toks[3:7]], "net": net, "pts": pts,
            })
    return cells


def poly_to_rects(pts: list[tuple[float, float]]) -> list[tuple[float, float, float, float]]:
    """Decompose an orthogonal polygon into exact disjoint horizontal scanline rectangles (x0, y0, x1, y1)."""
    if len(pts) < 4:
        return []
    p = list(pts)
    if p[0] != p[-1]:
        p.append(p[0])
    ys = sorted(set(round(pt[1], 4) for pt in p))
    vedges = []
    for i in range(len(p) - 1):
        x1, y1 = p[i]
        x2, y2 = p[i + 1]
        if abs(x1 - x2) < 1e-4 and abs(y1 - y2) > 1e-4:
            vedges.append((x1, min(y1, y2), max(y1, y2)))
    rects = []
    for k in range(len(ys) - 1):
        y_lo, y_hi = ys[k], ys[k + 1]
        if y_hi - y_lo < 1e-4:
            continue
        ym = 0.5 * (y_lo + y_hi)
        xs = sorted(vx for vx, ey0, ey1 in vedges if ey0 <= ym <= ey1)
        for i in range(0, len(xs) - 1, 2):
            if xs[i + 1] - xs[i] > 1e-4:
                rects.append((xs[i], y_lo, xs[i + 1], y_hi))
    return rects


def _map_layer(raw_layer: str, layer_map: dict) -> str | None:
    up = raw_layer.upper()
    if raw_layer in layer_map:
        return layer_map[raw_layer]
    if up in layer_map:
        return layer_map[up]
    return None


def _map_via(raw_via: str, via_map: dict) -> str:
    up = raw_via.upper()
    for k, v in via_map.items():
        if k.upper() in up:
            return v
    return "VIA12"


def _r3(v: float) -> float:
    return round(float(v), 3)


def convert_cell_to_routing(
    cell_data: dict,
    layer_map: dict | None = None,
    via_map: dict | None = None,
    include_routing: bool = True,
) -> dict:
    """Convert parsed OA layout dump of one cell into a routing-plan master entry (web top-down coords)."""
    lmap = {**DEFAULT_LAYER_MAP, **(layer_map or {})}
    vmap = {**DEFAULT_VIA_MAP, **(via_map or {})}
    x_min, y_min, x_max, y_max = cell_data["bbox"]

    def to_web_pt(x: float, y: float):
        return (_r3(x - x_min), _r3(y_max - y))

    def to_web_rect(x0: float, y0: float, x1: float, y1: float):
        wx0, wy0 = x0 - x_min, y_max - y1
        wx1, wy1 = x1 - x_min, y_max - y0
        return (_r3(min(wx0, wx1)), _r3(min(wy0, wy1)), _r3(max(wx0, wx1)), _r3(max(wy0, wy1)))

    # Index labels on metal layers for nearest-label net attribution when shapes lack explicit net names
    lbl_by_layer = defaultdict(list)
    ports = []
    for lb in cell_data["lbls"]:
        ml = _map_layer(lb["lyr"], lmap)
        wx, wy = to_web_pt(*lb["xy"])
        if ml:
            lbl_by_layer[ml].append((wx, wy, lb["label"]))
        if lb["purp"].lower() in ("pin", "label", "drawing") and lb["label"]:
            ports.append({"name": lb["label"], "net": lb["label"], "x": wx, "y": wy, "layer": ml or lb["lyr"]})

    def infer_net(ml: str, wx0: float, wy0: float, wx1: float, wy1: float, explicit: str) -> str:
        if explicit:
            return explicit
        for lx, ly, name in lbl_by_layer.get(ml, []):
            if wx0 - 0.15 <= lx <= wx1 + 0.15 and wy0 - 0.15 <= ly <= wy1 + 0.15:
                return name
        return "IMPORTED"

    wires = []
    vias = []
    guard_rings = []

    if include_routing:
        def emit_rect(ml: str, wx0: float, wy0: float, wx1: float, wy1: float, explicit_net: str, role: str):
            dx, dy = wx1 - wx0, wy1 - wy0
            if dx < 1e-4 or dy < 1e-4:
                return
            net = infer_net(ml, wx0, wy0, wx1, wy1, explicit_net)
            if dx >= dy:
                ym = _r3(0.5 * (wy0 + wy1))
                wires.append([ml, net, _r3(wx0 + dy * 0.5), ym, _r3(wx1 - dy * 0.5), ym, _r3(dy), role])
            else:
                xm = _r3(0.5 * (wx0 + wx1))
                wires.append([ml, net, xm, _r3(wy0 + dx * 0.5), xm, _r3(wy1 - dx * 0.5), _r3(dx), role])

        for r in cell_data["rects"]:
            if r["purp"].lower() not in ("drawing", "pin", "net"):
                continue
            ml = _map_layer(r["lyr"], lmap)
            if not ml:
                continue
            wx0, wy0, wx1, wy1 = to_web_rect(*r["bb"])
            emit_rect(ml, wx0, wy0, wx1, wy1, r.get("net", ""), "imported_rect")

        for p in cell_data["paths"]:
            ml = _map_layer(p["lyr"], lmap)
            if not ml:
                continue
            pts = [to_web_pt(x, y) for x, y in p["pts"]]
            mw = _r3(max(p["w"], 0.1))
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                net = infer_net(ml, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), p.get("net", ""))
                wires.append([ml, net, x0, y0, x1, y1, mw, "imported_path"])

        for poly in cell_data["polys"]:
            ml = _map_layer(poly["lyr"], lmap)
            if not ml:
                continue
            for rx0, ry0, rx1, ry1 in poly_to_rects(poly["pts"]):
                wx0, wy0, wx1, wy1 = to_web_rect(rx0, ry0, rx1, ry1)
                emit_rect(ml, wx0, wy0, wx1, wy1, poly.get("net", ""), "imported_poly")

        for v in cell_data["vias"]:
            vtype = _map_via(v["vdef"], vmap)
            wx, wy = to_web_pt(*v["xy"])
            vb = v["bb"]
            vsz = _r3(max(0.2, min(vb[2] - vb[0], vb[3] - vb[1])))
            vias.append([vtype, "IMPORTED", wx, wy, vsz])

    return {
        "guardRings": guard_rings,
        "wires": wires,
        "vias": vias,
        "ports": ports,
        "summary": {
            "guardRings": len(guard_rings),
            "bodyViaGuardRing": 0,
            "wires": len(wires),
            "vias": len(vias),
            "shorts": 0,
            "source": "reverse_import",
        },
    }


def import_dump_to_workspace(
    work_dir: Path,
    dump_path: Path,
    target_master: str,
    source_cell: str | None = None,
    layer_map: dict | None = None,
    via_map: dict | None = None,
    include_routing: bool = True,
) -> dict:
    work_dir = Path(work_dir)
    design = fp_lib.load_design(work_dir)
    if target_master not in design["cells"]:
        raise ValueError(f"Target master {target_master!r} not found in workspace design.js")
    parsed = parse_dump(dump_path)
    if not parsed:
        raise ValueError(f"No CELL records found in {dump_path}")
    cell_key = source_cell or (target_master if target_master in parsed else next(iter(parsed)))
    if cell_key not in parsed:
        raise ValueError(f"Source cell {cell_key!r} not found in dump (available: {list(parsed)})")

    rt_entry = convert_cell_to_routing(parsed[cell_key], layer_map=layer_map, via_map=via_map, include_routing=include_routing)
    rt_path = work_dir / "dist" / "routing-plan.js"
    if rt_path.exists():
        rt_plan = fp_lib.load_js_object(rt_path)
    else:
        rt_plan = {"revision": design["revision"], "edition": "reverse-import-v1", "masters": {}}
    rt_plan["revision"] = design["revision"]
    rt_plan.setdefault("masters", {})[target_master] = rt_entry
    fp_lib.save_js_object(rt_path, "ROUTING_PLAN", rt_plan)
    return {
        "master": target_master,
        "sourceCell": cell_key,
        "wires": len(rt_entry["wires"]),
        "vias": len(rt_entry["vias"]),
        "ports": len(rt_entry["ports"]),
        "routingFile": str(rt_path.resolve()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    exp = sub.add_parser("export-script", help="generate a read-only SKILL layout dump script")
    exp.add_argument("--lib", required=True)
    exp.add_argument("--cell", required=True)
    exp.add_argument("--view", default="layout")
    exp.add_argument("--remote-out", required=True)
    exp.add_argument("--out", required=True, type=Path)

    imp = sub.add_parser("import", help="import a layout dump into workspace dist/routing-plan.js")
    imp.add_argument("--work", required=True, type=Path)
    imp.add_argument("--dump", required=True, type=Path)
    imp.add_argument("--master", required=True, help="target master key in design.js (e.g. demo/input_pair)")
    imp.add_argument("--source-cell", help="optional CELL key in dump if different from --master")
    imp.add_argument("--layer-map", type=Path, help="optional JSON mapping PDK layer names to M1..Mn")
    imp.add_argument("--no-routing", action="store_true", help="import ports only without metal/via overlay")

    args = parser.parse_args()
    if args.cmd == "export-script":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(make_layout_dump_skill(args.lib, args.cell, args.remote_out, args.view), encoding="utf-8")
        print(json.dumps({"skill": str(args.out.resolve()), "remoteOut": args.remote_out}))
    else:
        lmap = json.loads(args.layer_map.read_text(encoding="utf-8-sig")) if args.layer_map else None
        res = import_dump_to_workspace(
            args.work, args.dump, args.master,
            source_cell=args.source_cell,
            layer_map=lmap,
            include_routing=not args.no_routing,
        )
        print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
