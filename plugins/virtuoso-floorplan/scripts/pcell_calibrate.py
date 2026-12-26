"""Real PDK PCell 1:1 calibration (bBox, terminal pin boxes, and internal metal plate blockages).

Instantiates each unique leaf PCell variant once inside a temporary in-memory scratch cellView,
reads its real instantiated bBox, terminal layers/boxes, and large internal metal plates (e.g.
MIM capacitor M5/M6 plates), then purges & deletes the temporary cellView leaving 0 artifacts
and 0 .cdslck files. Results drive 1:1 web canvas sizing, device-plate short checking, and
exact 1:1 Virtuoso OA placement + terminal hookup.
"""
import json
import re
from pathlib import Path
from uuid import uuid4

METAL_NAME_RE = re.compile(r"^(?:METAL|MET|M)(\d+)$", re.I)


def normalize_metal_layer(layer_name: str) -> str | None:
    m = METAL_NAME_RE.match(str(layer_name or "").strip())
    return f"M{m.group(1)}" if m else None


def fmt_um(v: float) -> str:
    if v < 1.0:
        return f"{round(v * 1000):.0f}n"
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return s + "u"


def sk_str(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def collect_unique_pcells(design: dict, profile: dict | None = None) -> list[dict]:
    """Enumerate every unique calibratable leaf PCell variant from design.js."""
    devices_cfg = (profile or {}).get("devices", {})
    seen = {}
    for cell in design.get("cells", {}).values():
        for it in cell.get("items", []):
            kind = it.get("kind")
            master = it.get("master", "")
            if kind not in ("pmos", "nmos", "res", "cap") or "/" not in master:
                continue
            lib, cell_name = master.split("/", 1)
            rule = devices_cfg.get(master, {})
            if kind in ("pmos", "nmos") and it.get("mos"):
                m = it["mos"]
                w_s = fmt_um(m["fingerWidth"])
                l_s = fmt_um(m["length"])
                sig = f"{master}|w={w_s},l={l_s},nf=1"
                params = dict(rule.get("pcell_params", {}))
                params.setdefault("w", w_s)
                params.setdefault("wf", w_s)
                params.setdefault("l", l_s)
                params.setdefault("fingers", "1")
                # Some PDKs drive the layout multiplier from another parameter (such as simM); setting only m is ignored.
                params.setdefault(m.get("multParam") or "m", "1")
                params.setdefault("m", "1")
                seen.setdefault(sig, {"sig": sig, "kind": kind, "lib": lib, "cell": cell_name, "params": params})
            elif kind == "res" and it.get("resGeom"):
                rg = it["resGeom"]
                w_s = fmt_um(rg["w"])
                l_s = fmt_um(rg["l"])
                sp_s = fmt_um(rg["segSp"])
                srs = int(rg["series"])
                sig = f"{master}|w={w_s},l={l_s},s={srs},sp={sp_s}"
                params = dict(rule.get("pcell_params", {}))
                params.setdefault("w", w_s)
                params.setdefault("l", l_s)
                params.setdefault("segments", str(srs))
                params.setdefault("srs", str(srs))
                params.setdefault("prl", "1")
                params.setdefault("segSp", sp_s)
                params.setdefault("m", "1")
                seen.setdefault(sig, {"sig": sig, "kind": kind, "lib": lib, "cell": cell_name, "params": params})
            elif kind == "cap":
                cg = it.get("capGeom") or {}
                if cg.get("w") and cg.get("l"):
                    w_s, l_s = fmt_um(cg["w"]), fmt_um(cg["l"])
                    sig = f"{master}|w={w_s},l={l_s}"
                    params = dict(rule.get("pcell_params", {}))
                    params.setdefault("w", w_s)
                    params.setdefault("l", l_s)
                    params.setdefault("wt", w_s)
                    params.setdefault("lt", l_s)
                    params.setdefault("m", "1")
                else:
                    sig = f"{master}|unit"
                    params = dict(rule.get("pcell_params", {}))
                    params.setdefault("m", "1")
                seen.setdefault(sig, {"sig": sig, "kind": kind, "lib": lib, "cell": cell_name, "params": params})
    return list(seen.values())


def make_calibration_skill(work_lib: str, variants: list[dict], remote_out: str) -> str:
    """Generate a self-cleaning SKILL script that probes real PCell bBox, terminals & internal metal plates."""
    tmp_cell = f"__fp_pcell_cal_{uuid4().hex[:8]}"
    lines = [
        ";;; Virtuoso Floorplan v1.3.0 — Real PDK PCell 1:1 Calibration Probe",
        ";;; Uses a temporary scratch cellView and deletes it in unwindProtect (0 artifacts, 0 .cdslck).",
        f'let((cv tmpLib tmpCell outPort inst bb x0 y0 x1 y1 area tpins sh sbb sarea lyr)',
        f'  tmpLib = {sk_str(work_lib)}',
        f'  tmpCell = {sk_str(tmp_cell)}',
        f'  outPort = outfile({sk_str(remote_out)} "w")',
        '  unless(outPort error("Cannot open calibration output file"))',
        '  unwindProtect(',
        '    progn(',
        '      cv = dbOpenCellViewByType(tmpLib tmpCell "layout" "maskLayout" "w")',
        '      unless(cv error("Cannot open scratch calibration cellView"))',
    ]
    for idx, v in enumerate(variants):
        plist = " ".join(f'list({sk_str(k)} "string" {sk_str(val)})' for k, val in sorted(v["params"].items()))
        lines.append(
            f'      inst = dbCreateParamInstByMasterName(cv {sk_str(v["lib"])} {sk_str(v["cell"])} "layout" '
            f'{sk_str(f"CAL_{idx}")} list(0.0 0.0) "R0" 1 list({plist}))'
        )
        lines.append('      when(inst')
        lines.append('        bb = inst~>bBox')
        lines.append('        x0 = caar(bb)  y0 = cadar(bb)  x1 = caadr(bb)  y1 = cadadr(bb)')
        lines.append('        area = max(1e-6 (x1 - x0) * (y1 - y0))')
        lines.append(f'        fprintf(outPort "PCELL\\t%s\\t%s\\t%.4f\\t%.4f\\t%.4f\\t%.4f\\n" {sk_str(v["sig"])} {sk_str(v["kind"])} x0 y0 x1 y1)')
        lines.append('        foreach(term inst~>master~>terminals')
        lines.append('          foreach(pin term~>pins')
        lines.append('            when(pin~>fig && pin~>fig~>bBox')
        lines.append('              sbb = pin~>fig~>bBox')
        lines.append('              fprintf(outPort "TERM\\t%s\\t%s\\t%s\\t%.4f\\t%.4f\\t%.4f\\t%.4f\\n" '
                     f'{sk_str(v["sig"])} term~>name (pin~>fig~>layerName || "") caar(sbb) cadar(sbb) caadr(sbb) cadadr(sbb))')
        lines.append('            )')
        lines.append('          )')
        lines.append('        )')
        lines.append('        foreach(sh inst~>master~>shapes')
        lines.append('          when(sh~>bBox && sh~>layerName')
        lines.append('            lyr = sh~>layerName')
        lines.append('            sbb = sh~>bBox')
        lines.append('            sarea = (caadr(sbb) - caar(sbb)) * (cadadr(sbb) - cadar(sbb))')
        lines.append('            when(sarea >= area * 0.25')
        lines.append('              fprintf(outPort "PLATE\\t%s\\t%s\\t%s\\t%.4f\\t%.4f\\t%.4f\\t%.4f\\n" '
                     f'{sk_str(v["sig"])} lyr (sh~>net~>name || "") caar(sbb) cadar(sbb) caadr(sbb) cadadr(sbb))')
        lines.append('            )')
        lines.append('          )')
        lines.append('        )')
        lines.append('        dbDeleteObject(inst)')
        lines.append('      )')
    lines += [
        '    )',
        '    progn(',
        '      when(outPort close(outPort))',
        '      when(cv dbPurge(cv))',
        '      let((obj) obj = ddGetObj(tmpLib tmpCell) when(obj ddDeleteObj(obj)))',
        '    )',
        '  )',
        '  t',
        ')',
    ]
    return "\n".join(lines) + "\n"


def parse_calibration_tsv(tsv_text: str) -> dict:
    """Parse PCELL/TERM/PLATE TSV into canonical pcell-calibration.json structure.

    All local boxes are stored in BOTH:
      - oaLocalBox: [x0, y0, x1, y1] relative to bBox lower-left (0..w, 0..h, Y-up)
      - webLocalBox: [x0, y0, x1, y1] relative to bBox top-left (0..w, 0..h, Y-down)
    """
    entries = {}
    raw_terms = {}
    raw_plates = {}
    for line in tsv_text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        op = parts[0]
        if op == "PCELL" and len(parts) >= 7:
            sig, kind = parts[1], parts[2]
            x0, y0, x1, y1 = map(float, parts[3:7])
            w = round(x1 - x0, 4)
            h = round(y1 - y0, 4)
            entries[sig] = {
                "kind": kind,
                "realSize": [w, h],
                "originOffset": [round(x0, 4), round(y0, 4)],
                "rawBbox": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)],
                "terminals": {},
                "internalMetalBlockages": [],
            }
            raw_terms[sig] = []
            raw_plates[sig] = []
        elif op == "TERM" and len(parts) >= 8:
            sig, tname, lyr = parts[1], parts[2], parts[3]
            if sig in entries:
                raw_terms[sig].append((tname, lyr, tuple(map(float, parts[4:8]))))
        elif op == "PLATE" and len(parts) >= 8:
            sig, lyr, net = parts[1], parts[2], parts[3]
            if sig in entries:
                raw_plates[sig].append((lyr, net, tuple(map(float, parts[4:8]))))

    for sig, ent in entries.items():
        ox, oy = ent["originOffset"]
        w, h = ent["realSize"]

        def to_local(box):
            lx0, ly0, lx1, ly1 = round(box[0] - ox, 4), round(box[1] - oy, 4), round(box[2] - ox, 4), round(box[3] - oy, 4)
            web_box = [lx0, round(h - ly1, 4), lx1, round(h - ly0, 4)]
            return [lx0, ly0, lx1, ly1], web_box

        # Populate terminals
        term_metal_map = {}  # normalized metal -> terminal name (for matching large plates)
        for tname, lyr, box in raw_terms[sig]:
            oa_box, web_box = to_local(box)
            norm = normalize_metal_layer(lyr)
            ent["terminals"].setdefault(tname, []).append({
                "layer": lyr,
                "metal": norm,
                "oaLocalBox": oa_box,
                "webLocalBox": web_box,
            })
            # Check if terminal pin itself covers >= 25% of device area (e.g. MIM cap M5/M6 plate!)
            if norm and (oa_box[2] - oa_box[0]) * (oa_box[3] - oa_box[1]) >= 0.25 * w * h:
                term_metal_map[norm] = tname
                ent["internalMetalBlockages"].append({
                    "layer": norm,
                    "rawLayer": lyr,
                    "terminal": tname,
                    "oaLocalBox": oa_box,
                    "webLocalBox": web_box,
                })

        # Add any extra large internal metal shapes not already covered by a terminal pin
        seen_blk = {(b["layer"], tuple(b["oaLocalBox"])) for b in ent["internalMetalBlockages"]}
        for lyr, net, box in raw_plates[sig]:
            norm = normalize_metal_layer(lyr)
            if not norm:
                continue
            oa_box, web_box = to_local(box)
            key = (norm, tuple(oa_box))
            if key in seen_blk:
                continue
            seen_blk.add(key)
            ent["internalMetalBlockages"].append({
                "layer": norm,
                "rawLayer": lyr,
                "terminal": net or term_metal_map.get(norm, ""),
                "oaLocalBox": oa_box,
                "webLocalBox": web_box,
            })

    return {"version": 1, "variants": entries}
