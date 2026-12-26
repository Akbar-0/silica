"""Build the offline browser model from the latest read-only OA snapshot."""
from hashlib import sha256
from datetime import datetime
from pathlib import Path
import json
import math
import re
import sys

NUMERIC=r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
PREFIX = {"": 1, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9}


def number(value):
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(meg|[fpnumkg]?)", value.strip(), re.I)
    if not match:
        raise ValueError("Unresolved device value: " + value)
    return float(match[1]) * PREFIX[match[2].lower()]


def value(params, *keys, default=None):
    for key in keys:
        item = params.get(key, "")
        if item and not item.startswith("iPar("):
            return number(item)
    if default is None:
        raise ValueError("Missing " + str(keys) + " in " + str(params))
    return default


def tile(w, h, count):
    # Keep the ratio for one unit; choose a compact rectangular bank for multiples.
    count = max(1, int(count))
    cols = min(range(1, count + 1), key=lambda n: abs(math.log(w*n/(h*math.ceil(count/n)))) + (n*math.ceil(count/n)-count)/count)
    return w*cols, h*math.ceil(count/cols)


def _fmt_um(v):
    if v < 1.0:
        return f"{round(v * 1000):.0f}n"
    return f"{float(v):.4f}".rstrip("0").rstrip(".") + "u"


def leaf(i, rule, cal_variants=None):
    cal_variants = cal_variants or {}
    p=i.pop("params")
    cell=i["master"].split("/")[1].lower()
    for key, alias in rule.get("parameters",{}).items():
        if alias in p:p[key]=p[alias]
    # Resolve explicitly supplied dimensionless factors without evaluating CDF code.
    factors=rule.get("variables",{})
    for key,raw in list(p.items()):
        parts=raw.split("*")
        if len(parts)>1 and all(name.strip() in factors for name in parts[1:]):
            p[key]=str(number(parts[0])*math.prod(float(factors[name.strip()]) for name in parts[1:]))
    nets=i["nets"]
    pins=rule.get("pins",{})
    if pins:i["pinAliases"]=pins
    i["deviceNets"]={pins.get(pin,pin):net for pin,net in nets.items()}
    if len(i["deviceNets"])!=len(nets):raise ValueError("Duplicate mapped terminals: "+i["master"])
    kind=rule.get("kind")
    if not kind:
        if cell.startswith(("pmos","pch")):kind="pmos"
        elif cell.startswith(("nmos","nch")):kind="nmos"
        elif cell.startswith("mimcap"):kind="cap"
        elif cell.startswith(("rpoly","rpo","rph","rpl")):kind="res"
        elif cell=="cap":kind="idealC"
        elif cell=="res":kind="idealR"
        elif cell.endswith("probe"):kind="probe"
        else:kind="unknown"
    if kind not in {"pmos","nmos","res","cap","idealC","idealR","probe","unknown"}:
        raise ValueError("Unsupported device kind "+kind)
    try:
        mult_param=next((k for k in ("simM","multi","m") if p.get(k) and not p[k].startswith("iPar(")),"m")
        m=value(p,"simM","multi","m",default=1)
        if not 1<=m<=4096 or int(m)!=m:raise ValueError("invalid multiplier")
        m=int(m)
        if kind in {"pmos","nmos"}:
            nf=value(p,"fingers","nf",default=1)
            if nf<1 or int(nf)!=nf or nf*m>4096:raise ValueError("invalid finger count")
            nf=int(nf)
            scale=rule.get("length_scale_um",1e6)
            length=value(p,"l")*scale
            width=(value(p,"wf") if p.get("wf") else value(p,"w")/nf)*scale
            if min(length,width)<=0:raise ValueError("nonpositive W/L")
            sig=f"{i['master']}|w={_fmt_um(width)},l={_fmt_um(length)},nf=1"
            cal=cal_variants.get(sig)
            if cal and cal.get("realSize"):
                unit=[round(float(cal["realSize"][0]),4),round(float(cal["realSize"][1]),4)]
                i["pcellCal"]=sig
                note=f"Finger W/L {width:g}/{length:g} µm · {nf} fingers × m={m} · measured PCell 1:1 ({unit[0]:g}×{unit[1]:g} µm)"
            else:
                unit=rule.get("unit_size_um",[length+.96,width+.8])
                note=f"Finger W/L {width:g}/{length:g} µm · {nf} fingers × m={m} · estimated box"
            i["mos"]=dict(fingers=nf,copies=m,length=length,fingerWidth=width,unitSize=unit,multParam=mult_param)
            w,h=tile(unit[0]*nf,unit[1],m)
        elif "size_um" in rule:
            scale=rule.get("length_scale_um",1e6)
            sig=f"{i['master']}|unit"
            if kind=="cap":
                try:
                    cw,cl=value(p,"w")*scale,value(p,"l")*scale
                    i["capGeom"]=dict(w=round(cw,4),l=round(cl,4))
                    sig=f"{i['master']}|w={_fmt_um(cw)},l={_fmt_um(cl)}"
                except ValueError:
                    pass
            cal=cal_variants.get(sig) or cal_variants.get(f"{i['master']}|unit")
            if cal and cal.get("realSize"):
                uw,uh=round(float(cal["realSize"][0]),4),round(float(cal["realSize"][1]),4)
                i["pcellCal"]=sig if sig in cal_variants else f"{i['master']}|unit"
                src_note="Measured PCell 1:1"
            else:
                uw,uh=rule["size_um"]
                src_note="PDK profile"
            if rule.get("split_units") and m>1:
                i["unitArray"]=dict(count=m,unitSize=[uw,uh],label=f"{uw:g}×{uh:g} µm")
                w,h=tile(uw,uh,m)
                note=f"{src_note} multi-unit array · {m} units × {uw:g}×{uh:g} µm"
            else:
                w,h=uw,uh;note=f"{src_note} instance box ({uw:g}×{uh:g} µm)"
        elif kind in {"res","cap"}:
            scale=rule.get("length_scale_um",1e6)
            w,h=value(p,"w")*scale,value(p,"l")*scale
            if kind=="res":
                par=value(p,"prl",default=1);segments=value(p,"segments",default=1)
                series=value(p,"srs",default=segments/par)
                if min(par,series)<1 or int(par)!=par or int(series)!=series:raise ValueError("invalid resistor segments")
                default_sp=rule.get("seg_sp_um",.25)/scale
                gap=value(p,"segSp",default=default_sp)*scale
                lm,wm=rule.get("res_margin_um",[1.2,.6])
                i["resGeom"]=dict(w=round(w,4),l=round(h,4),series=int(series),parallel=int(par),segSp=round(gap,4),margins=[lm,wm])
                sig=f"{i['master']}|w={_fmt_um(w)},l={_fmt_um(h)},s={int(series)},sp={_fmt_um(gap)}"
                cal=cal_variants.get(sig)
                if cal and cal.get("realSize"):
                    uw,uh=round(float(cal["realSize"][0]),4),round(float(cal["realSize"][1]),4)
                    i["pcellCal"]=sig
                    note=f"Measured PCell 1:1 resistor ({uw:g}×{uh:g} µm)"
                else:
                    uw,uh=h+lm,series*w+(series-1)*gap+wm
                    note="Estimated from schematic geometry plus empirical lead-out margin"
                if rule.get("split_units") and m*int(par)>1:
                    i["unitArray"]=dict(count=m*int(par),unitSize=[round(uw,4),round(uh,4)],label="Segmented resistor unit")
                w,h=tile(uw,uh,m*int(par))
            else:
                i["capGeom"]=dict(w=round(w,4),l=round(h,4))
                sig=f"{i['master']}|w={_fmt_um(w)},l={_fmt_um(h)}"
                cal=cal_variants.get(sig)
                if cal and cal.get("realSize"):
                    uw,uh=round(float(cal["realSize"][0]),4),round(float(cal["realSize"][1]),4)
                    i["pcellCal"]=sig
                    note=f"Measured PCell 1:1 capacitor ({uw:g}×{uh:g} µm)"
                else:
                    uw,uh=w+1,h+1
                    note="Estimated from schematic geometry plus empirical lead-out margin"
                if rule.get("split_units") and m>1:
                    i["unitArray"]=dict(count=m,unitSize=[round(uw,4),round(uh,4)],label="Unit capacitor")
                w,h=tile(uw,uh,m)
        elif kind in {"idealC","idealR"}:
            w=h=math.sqrt(value(p,"c")*1e15*m/2 if kind=="idealC" else value(p,"r")*m/1000)
            note="Ideal device equal-area estimate, 2 fF/µm² or 1 kΩ/□"
        elif kind=="probe":w=h=0;note="Zero-area probe"
        else:raise ValueError("unmapped master")
        if not math.isfinite(w+h) or (kind!="probe" and min(w,h)<=0):raise ValueError("invalid size")
    except (ValueError,KeyError,ZeroDivisionError) as exc:
        if rule:raise ValueError(f"{i['master']} / {i['name']}: {exc}") from exc
        i.pop("mos",None)
        w=h=2;kind="unknown";note=f"Uncalibrated placeholder 2 × 2 µm · {exc}"
    return dict(i,size=[w,h],kind=kind,note=note)


def vector(s):
    match = re.fullmatch(r"([^<>,{}]+)<(\d+):(\d+)(?::(\d+))?>", s)
    if not match:
        return [s]
    a, b = int(match[2]), int(match[3])
    stride = int(match[4]) if match[4] else 1
    if stride <= 0:
        return [s]
    step = stride if a <= b else -stride
    return [f"{match[1]}<{n}>" for n in range(a, b + (1 if step > 0 else -1), step)]


def resolve_port_nets(net, count):
    """Expand a Virtuoso net expression across an arrayed instance of width `count`.
    Returns (list_of_len_count, optional_warning_reason).
    Complex/concatenated/multi-dimensional/mismatched bus expressions are preserved
    as-is AND flagged with a warning reason so callers never silently assume bit-exact routing.
    """
    if count <= 1:
        return [net], None
    repeat = re.fullmatch(r"<\*(\d+)>(.+)", net)
    if repeat:
        nrep = int(repeat[1])
        inner = repeat[2]
        if nrep == count and not any(ch in inner for ch in ",{}") and inner.count("<") <= 1:
            return [inner] * count, None
        return [net] * count, f"repeat_count_mismatch:{nrep}!={count}"
    if any(ch in net for ch in ",{}") or net.count("<") > 1 or net.count(">") > 1:
        return [net] * count, "complex_bus_expr"
    bus = vector(net)
    if len(bus) == count:
        return bus, None
    if len(bus) > 1:
        return [net] * count, f"bus_width_mismatch:{len(bus)}!={count}"
    if ":" in net and "<" in net and ">" in net:
        return [net] * count, "unparsed_bus_expr"
    return [net] * count, None


def expand(i, bus_warnings=None, cell_key=None):
    names = vector(i["name"])
    count = len(names)
    port_expanded = {}
    item_warnings = []
    for port, raw_net in i["nets"].items():
        vals, warn = resolve_port_nets(raw_net, count)
        port_expanded[port] = vals
        if warn:
            wrec = dict(port=port, expr=raw_net, instanceCount=count, reason=warn)
            item_warnings.append(wrec)
            if bus_warnings is not None:
                bus_warnings.append(dict(cell=cell_key or "", instance=i["name"], master=i["master"], **wrec))
    for index, name in enumerate(names):
        nets = {port: port_expanded[port][index] for port in i["nets"]}
        result = dict(i, name=name, nets=nets)
        if item_warnings:
            result["busWarnings"] = item_warnings
        if "deviceNets" in i:
            aliases = i.get("pinAliases", {})
            result["deviceNets"] = {aliases.get(pin, pin): net for pin, net in nets.items()}
        yield result


def build(source, lib, top, profile):
    cells = {}
    hard_leaves = {}
    capture_warnings = []
    unresolved_stops = []
    bus_warnings = []
    for line in source.read_text(encoding="utf-8").splitlines():
        op, *fields = line.split("\t")
        if op == "CELL":
            key = "/".join(fields[:2])
            if key in cells:
                raise ValueError("Duplicate schematic " + key)
            cells[key] = current = dict(pins=[], items=[], modified=fields[2] != "nil")
        elif op == "PIN":
            current["pins"].append(fields[0])
        elif op == "LAY":
            x, y, right, upper = map(float,re.findall(NUMERIC,fields[0]))
            current["layout"] = [round(right-x,4), round(upper-y,4), fields[1]]
        elif op == "INST":
            item = dict(name=fields[0],master="/".join(fields[1:]),params={},nets={})
            if fields[1] != "basic":
                current["items"].append(item)
        elif op == "HARD":
            coords = list(map(float, re.findall(NUMERIC, fields[0])))
            x,y,r,t = coords
            hard_leaves[item["master"]] = dict(pins=[],items=[],hard=True,layoutOnly=True,layout=[r-x,t-y,fields[1]])
        elif op == "STOP":
            reason = fields[0] if fields else "unknown"
            stop_info = dict(
                reason=reason,
                lib=fields[1] if len(fields) > 1 else "",
                cell=fields[2] if len(fields) > 2 else "",
                symView=fields[3] if len(fields) > 3 else "",
                availViews=[v for v in (fields[4].split(",") if len(fields) > 4 and fields[4] else []) if v],
            )
            item["stop"] = stop_info
            if reason in {"missing_library", "missing_cell", "missing_schematic_view", "open_failed"}:
                unresolved_stops.append(dict(parent=key, instance=item["name"], master=item["master"], **stop_info))
        elif op == "WARN":
            capture_warnings.append(dict(
                reason=fields[0] if fields else "warn",
                lib=fields[1] if len(fields) > 1 else "",
                cell=fields[2] if len(fields) > 2 else "",
                view=fields[3] if len(fields) > 3 else "",
            ))
        elif op == "NET":
            item["nets"][fields[0]] = fields[1]
        elif op in ("PAR","PROP"):
            item["params"][fields[0]] = fields[1].strip('"')
        else:
            raise ValueError(op)
    if next(iter(cells),None) != lib+"/"+top:
        raise ValueError("Snapshot root differs from requested library/TOP")
    cells.update({k:v for k,v in hard_leaves.items() if k not in cells})
    std=set(profile.get("standard_libraries",[]))
    for key,cell in cells.items():
        if key.split("/")[0] in std:
            if "layout" not in cell: raise ValueError("Standard cell has no measured outline: "+key)
            cell["hard"]=True
        items = []
        for i in cell["items"]:
            if i["master"] in cells:
                del i["params"]
            else:
                if i["master"].split("/")[0] in std:
                    raise ValueError("No measured layout for standard cell "+i["master"])
                i = leaf(i,profile.get("devices",{}).get(i["master"],{}),profile.get("pcell_calibration",{}).get("variants",{}))
            items.extend(expand(i, bus_warnings=bus_warnings, cell_key=key))
        if len(items) != len({i["name"] for i in items}):
            raise ValueError("Duplicate instance")
        cell["items"] = items
    for key, pairs in profile.get("match_pairs",{}).items():
        if key not in cells: continue
        parts={i["name"]:i for i in cells[key]["items"]}
        seen=set()
        for a,b in pairs:
            if a==b or a in seen or b in seen or a not in parts or b not in parts:
                raise ValueError(f"Invalid or repeated pair in {key}: {a}, {b}")
            p,q=parts[a],parts[b]
            if not p.get("mos") or p["master"]!=q["master"] or p["mos"]!=q.get("mos"):
                raise ValueError(f"Pair has incompatible units in {key}: {a}, {b}")
            seen.update([a,b])
        cells[key]["matchPairs"]=pairs
    visited=set()
    def visit(key,active):
        if key in active: raise ValueError("Recursive schematic hierarchy at "+key)
        if key in visited:return
        active.add(key)
        for item in cells[key]["items"]:
            if item["master"] in cells:visit(item["master"],active)
        active.remove(key);visited.add(key)
    visit(lib+"/"+top,set())
    if visited!=set(cells):raise ValueError("Snapshot contains unrelated cells")
    # Capture visits the selected top before traversing its child masters.
    diagnostics = dict(
        unresolvedStops=unresolved_stops,
        captureWarnings=capture_warnings,
        busWarnings=bus_warnings,
    )
    return dict(top=next(iter(cells)), stamp=datetime.now().strftime("%Y%m%d"), revision=sha256(source.read_bytes()).hexdigest()[:16], cells=cells, diagnostics=diagnostics)


