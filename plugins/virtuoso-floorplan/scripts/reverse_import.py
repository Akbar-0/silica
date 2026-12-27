"""Generic read-only OA layout reverse-importer:
1. Emits read-only SKILL (`dbOpenCellViewByType ... "r"`) to dump an existing layout cellview's
   instances, vias, labels, rectangles, paths, and orthogonal polygons.
2. Parses the dump, decomposes orthogonal polygons into exact disjoint horizontal scanline rectangles,
   normalizes coordinates into web top-down coordinates, and writes `dist/routing-plan.js`.
"""
import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import fp_lib

SCRIPTS_DIR = Path(__file__).resolve().parent
ENGINE_JS = SCRIPTS_DIR / "engine.js"

# Web orientation enum (0..7) for OA orientation under Y-flip (wy = y_max - y)
OA_ORIENT_TO_WEB = {
    "R0": 0, "R90": 1, "R180": 2, "R270": 3,
    "MY": 4, "MXR90": 5, "MX": 6, "MYR90": 7,
}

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
    let((vb vname vnet)
      vb = v~>bBox
      vname = (v~>viaHeader~>viaDefName || "VIA")
      vnet = (v~>net~>name || "")
      fprintf(fp "VIA %s %g %g %g %g %g %g %s\\n"
        vname car(v~>origin) cadr(v~>origin) caar(vb) cadar(vb) caadr(vb) cadadr(vb) if(vnet != "" vnet "-"))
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
          fprintf(fp "RECT %s %s %g %g %g %g %s\\n" lyr purp caar(sb) cadar(sb) caadr(sb) cadadr(sb) if(netName != "" netName "-"))
        )
        (ot == "path"
          fprintf(fp "PATH %s %s %g %g %g %g %g %s" lyr purp (sh~>width || 0.2) caar(sb) cadar(sb) caadr(sb) cadadr(sb) if(netName != "" netName "-"))
          foreach(pt sh~>points fprintf(fp " %g,%g" car(pt) cadr(pt)))
          fprintf(fp "\\n")
        )
        (ot == "pathSeg"
          let((bp ep)
            bp = sh~>beginPt
            ep = sh~>endPt
            when(bp && ep
              fprintf(fp "PATHSEG %s %s %g %g %g %g %g %s\\n"
                lyr purp (sh~>width || 0.2) car(bp) cadr(bp) car(ep) cadr(ep) if(netName != "" netName "-"))
            )
          )
        )
        (ot == "polygon"
          fprintf(fp "POLY %s %s %g %g %g %g %s" lyr purp caar(sb) cadar(sb) caadr(sb) cadadr(sb) if(netName != "" netName "-"))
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
                "insts": [], "vias": [], "lbls": [], "rects": [], "paths": [], "pathsegs": [], "polys": [],
            }
        elif k == "INST":
            cells[cur]["insts"].append({
                "name": toks[1], "cell": toks[2], "orient": toks[3],
                "xy": (float(toks[4]), float(toks[5])),
                "bb": [float(x) for x in toks[6:10]],
            })
        elif k == "VIA":
            net = toks[8] if len(toks) > 8 and toks[8] != "-" else ""
            cells[cur]["vias"].append({
                "vdef": toks[1], "xy": (float(toks[2]), float(toks[3])),
                "bb": [float(x) for x in toks[4:8]], "net": net,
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
        elif k == "PATHSEG":
            net = toks[8] if len(toks) > 8 and toks[8] != "-" else ""
            cells[cur]["pathsegs"].append({
                "lyr": toks[1], "purp": toks[2], "w": float(toks[3]),
                "p0": (float(toks[4]), float(toks[5])),
                "p1": (float(toks[6]), float(toks[7])),
                "net": net,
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

        for ps in cell_data.get("pathsegs", []):
            if ps["purp"].lower() not in ("drawing", "pin", "net"):
                continue
            ml = _map_layer(ps["lyr"], lmap)
            if not ml:
                continue
            x0, y0 = to_web_pt(*ps["p0"])
            x1, y1 = to_web_pt(*ps["p1"])
            mw = _r3(max(ps["w"], 0.1))
            net = infer_net(ml, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), ps.get("net", ""))
            wires.append([ml, net, x0, y0, x1, y1, mw, "imported_pathseg"])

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
            vnet = v.get("net", "") or "IMPORTED"
            vias.append([vtype, vnet, wx, wy, vsz])

        # Auto-detect rectangular guard rings formed by tap-bar instances (e.g. M1_NACTIVE / M1_PACTIVE)
        gr_bars = defaultdict(list)
        for inst in cell_data.get("insts", []):
            cname = inst["cell"].upper()
            if any(tok in cname for tok in ("NACTIVE", "NWELL", "NTAP", "NW_GR")):
                gtype = "GUARD_NW"
            elif any(tok in cname for tok in ("PACTIVE", "PSUB", "PTAP", "PSUB_GR")):
                gtype = "GUARD_PSUB"
            else:
                continue
            gr_bars[gtype].append(to_web_rect(*inst["bb"]))
        # Infer default supply net names from NWELL/PIMP rects or pin labels
        nwell_net = next((r["net"] for r in cell_data["rects"] if "NWELL" in r["lyr"].upper() and r.get("net")), "")
        port_nets = [p["name"] for p in ports]
        def _default_gr_net(gtype: str) -> str:
            if gtype == "GUARD_NW":
                if nwell_net:
                    return nwell_net
                for cand in port_nets:
                    if any(k in cand.upper() for k in ("VDD", "AVDD", "DVDD", "VCC")):
                        return cand
                return "VDD"
            for cand in port_nets:
                if any(k in cand.upper() for k in ("VSS", "AVSS", "DVSS", "GND")):
                    return cand
            return "VSS"
        for gtype, rects in gr_bars.items():
            if len(rects) < 4:
                continue
            ox0 = min(r[0] for r in rects)
            oy0 = min(r[1] for r in rects)
            ox1 = max(r[2] for r in rects)
            oy1 = max(r[3] for r in rects)
            mid_x, mid_y = 0.5 * (ox0 + ox1), 0.5 * (oy0 + oy1)
            horiz = [r for r in rects if (r[2] - r[0]) >= (r[3] - r[1]) * 1.4]
            vert = [r for r in rects if (r[3] - r[1]) >= (r[2] - r[0]) * 1.4]
            top_bars = [r for r in horiz if 0.5 * (r[1] + r[3]) < mid_y]
            bot_bars = [r for r in horiz if 0.5 * (r[1] + r[3]) >= mid_y]
            left_bars = [r for r in vert if 0.5 * (r[0] + r[2]) < mid_x]
            right_bars = [r for r in vert if 0.5 * (r[0] + r[2]) >= mid_x]
            if top_bars and bot_bars and left_bars and right_bars:
                ix0 = max(r[2] for r in left_bars)
                ix1 = min(r[0] for r in right_bars)
                iy0 = max(r[3] for r in top_bars)
                iy1 = min(r[1] for r in bot_bars)
                if ix1 > ix0 + 0.1 and iy1 > iy0 + 0.1:
                    guard_rings.append({
                        "id": f"GR_{len(guard_rings) + 1}",
                        "type": gtype,
                        "net": _default_gr_net(gtype),
                        "outer": [_r3(ox0), _r3(oy0), _r3(ox1), _r3(oy1)],
                        "inner": [_r3(ix0), _r3(iy0), _r3(ix1), _r3(iy1)],
                        "ties": [],
                    })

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


def extract_instance_placements(work_dir: Path, cell_data: dict, target_master: str, target_layer: str | None = None) -> dict:
    """Match dumped OA INST bounding boxes to expanded workspace blocks in web top-down coordinates."""
    work_dir = Path(work_dir)
    proc = subprocess.run(
        ["node", str(ENGINE_JS), str(work_dir), "report", "-", target_master],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    rep = json.loads(proc.stdout)
    blocks = rep.get("blocks", [])
    x_min, y_min, x_max, y_max = cell_data["bbox"]

    def to_web_rect(x0: float, y0: float, x1: float, y1: float):
        wx0, wy0 = x0 - x_min, y_max - y1
        wx1, wy1 = x1 - x_min, y_max - y0
        return (_r3(min(wx0, wx1)), _r3(min(wy0, wy1)), _r3(max(wx0, wx1)), _r3(max(wy0, wy1)))

    insts = {}
    by_base = defaultdict(list)
    for idx_i, raw in enumerate(cell_data.get("insts", [])):
        wx0, wy0, wx1, wy1 = to_web_rect(*raw["bb"])
        name = raw["name"]
        uid = name if name not in insts else f"{name}#{idx_i}"
        rec = {
            "uid": uid, "name": name, "cell": raw["cell"], "orient": raw["orient"],
            "x0": wx0, "y0": wy0, "x1": wx1, "y1": wy1,
            "w": _r3(wx1 - wx0), "h": _r3(wy1 - wy0),
        }
        insts[uid] = rec
        by_base[name.split(".")[0]].append(rec)

    blk_by_base = defaultdict(list)
    for b in blocks:
        short = b["id"]
        base = short.split("@")[0]
        blk_by_base[base].append(b)

    moves = []
    orientations = {}
    slots = {}
    used_uids = set()

    def _oriented_offset(w: float, h: float, o: int) -> tuple[float, float]:
        # Matches SharedFloorplan.oriented({x:0, y:0, w, h}, o)
        x, y = w, h
        if o >= 4:
            x = -x
        rem = o % 4
        if rem == 1:
            dx, dy = -y, x
        elif rem == 2:
            dx, dy = -x, -y
        elif rem == 3:
            dx, dy = y, -x
        else:
            dx, dy = x, y
        return (min(0.0, dx), min(0.0, dy))

    def _place(b: dict, x: float, y: float, orient_str: str):
        o = OA_ORIENT_TO_WEB.get(orient_str, 0)
        rx, ry = _r3(x), _r3(y)
        # Unrotated local width/height of block b
        bo = int(b.get("orientation", 0) or 0)
        uw, uh = (b["h"], b["w"]) if bo % 2 == 1 else (b["w"], b["h"])
        fx, fy = _oriented_offset(uw, uh, o)
        path = f"{target_layer}/{b['id']}" if target_layer else b["path"]
        moves.append({"path": path, "x": rx, "y": ry})
        orientations[path] = o
        slots[b["id"]] = [_r3(rx - fx), _r3(ry - fy), o]

    def _center_fit(b: dict, r: dict) -> tuple[float, float]:
        # Standard cells & calibrated PCells often have symmetric well/implant bBox overhang outside prBoundary;
        # centering the web prBoundary block inside the dumped graphic bBox avoids a half-overhang shift!
        o = OA_ORIENT_TO_WEB.get(r["orient"], 0)
        bo = int(b.get("orientation", 0) or 0)
        uw, uh = (b["h"], b["w"]) if bo % 2 == 1 else (b["w"], b["h"])
        bw, bh = (uh, uw) if o % 2 == 1 else (uw, uh)
        dx = (r["w"] - bw) * 0.5 if r["w"] > bw + 0.05 else 0.0
        dy = (r["h"] - bh) * 0.5 if r["h"] > bh + 0.05 else 0.0
        return r["x0"] + dx, r["y0"] + dy

    def assign_group(b_list: list[dict], i_list: list[dict]):
        i_sorted = sorted(i_list, key=lambda r: (round(r["y0"], 2), round(r["x0"], 2)))
        n_b = len(b_list)
        if not i_sorted or not n_b:
            return
        if n_b == len(i_sorted):
            name_map = {r["name"]: r for r in i_sorted}
            rem_b = []
            used_local = set()
            for b in b_list:
                short = b["id"]
                m = re.match(r"^([^@]+)@(\d+)\.(\d+)$", short)
                target = None
                if short in name_map:
                    target = name_map[short]
                elif m and f"{m.group(1)}.{int(m.group(2))}" in name_map:
                    target = name_map[f"{m.group(1)}.{int(m.group(2))}"]
                if target and target["uid"] not in used_local:
                    used_local.add(target["uid"])
                    used_uids.add(target["uid"])
                    px, py = _center_fit(b, target)
                    _place(b, px, py, target["orient"])
                else:
                    rem_b.append(b)
            rem_i = [r for r in i_sorted if r["uid"] not in used_local]
            for b, r in zip(rem_b, rem_i):
                used_uids.add(r["uid"])
                px, py = _center_fit(b, r)
                _place(b, px, py, r["orient"])
            return

        per = max(1, n_b // len(i_sorted))
        idx = 0
        for j, r in enumerate(i_sorted):
            used_uids.add(r["uid"])
            cnt = (n_b - idx) if j == len(i_sorted) - 1 else min(per, n_b - idx)
            if cnt <= 0:
                continue
            bw = b_list[idx]["w"]
            step_x = (r["w"] - bw) / max(1, cnt - 1) if cnt > 1 else 0.0
            for k in range(cnt):
                b = b_list[idx]
                idx += 1
                _place(b, r["x0"] + k * step_x, r["y0"], r["orient"])

    unmatched_bases = []
    for base, b_list in blk_by_base.items():
        if base in by_base:
            assign_group(b_list, by_base[base])
        else:
            unmatched_bases.append((base, b_list))

    rem_insts = sorted(
        [r for uid, r in insts.items() if uid not in used_uids],
        key=lambda r: (round(r["y0"], 2), round(r["x0"], 2)),
    )
    rem_by_size = defaultdict(list)
    for r in rem_insts:
        rem_by_size[(round(r["w"], 2), round(r["h"], 2))].append(r)

    still_unmatched = []
    for base, b_list in unmatched_bases:
        sz = (round(b_list[0]["w"], 2), round(b_list[0]["h"], 2))
        avail = [r for r in rem_by_size.get(sz, []) if r["uid"] not in used_uids]
        if len(avail) >= len(b_list):
            assign_group(b_list, avail[:len(b_list)])
        else:
            still_unmatched.append((base, b_list))

    rem_all = [r for r in rem_insts if r["uid"] not in used_uids]
    park_idx = 0
    for base, b_list in still_unmatched:
        bh = round(b_list[0]["h"], 2)
        cands = [r for r in rem_all if r["uid"] not in used_uids and (
            abs(r["h"] - bh) < 0.05 or (b_list[0].get("kind") == "res" and "poly" in r["cell"])
        )]
        if cands:
            # Take only the needed count for 1-to-1 resistors or all multi-finger chunks for MOS
            take = cands[:len(b_list)] if b_list[0].get("kind") == "res" else cands
            assign_group(b_list, take)
        else:
            for b in b_list:
                _place(b, -4.0 - b["w"], park_idx * (b["h"] + 1.0), "R0")
                park_idx += 1

    return {
        "moves": moves,
        "orientations": orientations,
        "slots": slots,
        "parkedBlocks": park_idx,
        "matchedBlocks": len(moves) - park_idx,
        "totalBlocks": len(blocks),
        "usedInstances": len(used_uids),
        "totalInstances": len(insts),
    }


def import_dump_to_workspace(
    work_dir: Path,
    dump_path: Path,
    target_master: str,
    source_cell: str | None = None,
    layer_map: dict | None = None,
    via_map: dict | None = None,
    include_routing: bool = True,
    moves_out: Path | None = None,
    apply_placement: bool = False,
    target_layer: str | None = None,
    view_only: bool = False,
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

    placement = None
    if parsed[cell_key].get("insts") and (moves_out is not None or apply_placement):
        # First, if apply_placement is requested, backfill real measured sizes for any uncalibrated
        # placeholder items (kind=="unknown", e.g. external hard subcells or unmapped PDK resistors)
        # directly from the dumped OA INST bounding boxes so they render at 1:1 true size!
        if apply_placement:
            x_min, y_min, x_max, y_max = parsed[cell_key]["bbox"]
            inst_by_name = {r["name"]: r for r in parsed[cell_key]["insts"]}
            design_changed = False
            for it in design["cells"][target_master].get("items", []):
                if it.get("kind") == "unknown" and it["name"] in inst_by_name:
                    ib = inst_by_name[it["name"]]["bb"]
                    o = OA_ORIENT_TO_WEB.get(inst_by_name[it["name"]]["orient"], 0)
                    rw = _r3(abs(ib[2] - ib[0]))
                    rh = _r3(abs(ib[3] - ib[1]))
                    uw, uh = (rh, rw) if o % 2 == 1 else (rw, rh)
                    if uw > 0.05 and uh > 0.05:
                        it["size"] = [uw, uh]
                        if "/" in it.get("master", "") and not it["master"].lower().startswith(("analoglib/", "basic/")):
                            it["kind"] = "analog"
                        it["note"] = f"{it['name']} · reverse-imported, measured {uw} × {uh} µm"
                        design_changed = True
            if design_changed:
                fp_lib.save_js_object(work_dir / "dist" / "design.js", "FLOORPLAN_DATA", design)
        placement = extract_instance_placements(work_dir, parsed[cell_key], target_master, target_layer=target_layer)
        if moves_out is not None:
            moves_out = Path(moves_out)
            moves_out.parent.mkdir(parents=True, exist_ok=True)
            reply_payload = {
                "moves": placement["moves"],
                "orientations": placement["orientations"],
                "reloadRouting": True,
                "reason": (
                    f"Reverse-imported {cell_key} strictly read-only: "
                    f"restored {placement['usedInstances']}/{placement['totalInstances']} real layout device positions at 1:1, "
                    f"{len(rt_entry['wires'])} metal shapes and {len(rt_entry['vias'])} vias."
                ),
            }
            moves_out.write_text(json.dumps(reply_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if apply_placement:
            tmp_state = work_dir / ".reverse_import_state.tmp.json"
            try:
                subprocess.run(
                    ["node", str(ENGINE_JS), str(work_dir), "dump-baseline", str(tmp_state)],
                    check=True, capture_output=True, text=True, encoding="utf-8",
                )
                st = json.loads(tmp_state.read_text(encoding="utf-8-sig"))
                st.setdefault("masters", {})[target_master] = placement["slots"]
                tmp_state.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
                subprocess.run(
                    ["node", str(ENGINE_JS), str(work_dir), "export", str(tmp_state),
                     str(work_dir / "dist" / "physical-plan.js"), "-", "finished-view" if view_only else "reverse-import-v1"],
                    check=True, capture_output=True, text=True, encoding="utf-8",
                )
            finally:
                if tmp_state.exists():
                    tmp_state.unlink()

    out = {
        "master": target_master,
        "sourceCell": cell_key,
        "wires": len(rt_entry["wires"]),
        "vias": len(rt_entry["vias"]),
        "ports": len(rt_entry["ports"]),
        "routingFile": str(rt_path.resolve()),
    }
    if placement is not None:
        out["matchedBlocks"] = placement["matchedBlocks"]
        out["parkedBlocks"] = placement["parkedBlocks"]
        out["usedInstances"] = placement["usedInstances"]
        out["totalInstances"] = placement["totalInstances"]
        out["placementApplied"] = bool(apply_placement)
        if moves_out is not None:
            out["movesFile"] = str(Path(moves_out).resolve())
    return out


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
    imp.add_argument("--moves-out", type=Path, help="optional JSON reply file with 1:1 web-aligned instance moves")
    imp.add_argument("--apply-placement", action="store_true", help="also export aligned instance positions into dist/physical-plan.js")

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
            moves_out=args.moves_out,
            apply_placement=args.apply_placement,
        )
        print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
