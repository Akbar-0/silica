"""Read OA schematic graphics without opening a window. Rebuild SVGs from a saved capture."""
from pathlib import Path
import json
import math
import re
import sys
import xml.etree.ElementTree as ET

from build_model import vector, expand


QUERY = r'''let((fp cv syms sid count m)
  fp=outfile("OUTPUT") unless(fp error("Cannot write schematic snapshot"))
  syms=makeTable('fpSymbolIds nil) count=0
  foreach(pair CELLS
    cv=dbOpenCellViewByType(car(pair) cadr(pair) "schematic" "" "r")
    unless(cv error("Missing schematic %L" pair))
    fprintf(fp "CELL\t%L\n" list(car(pair) cadr(pair) cv~>bBox))
    foreach(f cv~>shapes FIGURE)
    foreach(f cv~>shapes
      when(f~>layerName=="wire" && member(f~>objType '("line" "path"))
        fprintf(fp "WIRE\t%L\n" list(f~>net~>name f~>points))))
    foreach(i cv~>instances
      m=i~>master sid=syms[m]
      unless(sid
        count=count+1 sid=count syms[m]=sid
        fprintf(fp "SYM\t%L\n" list(sid m~>bBox length(m~>instances)))
        foreach(f m~>shapes SYMBOLFIG))
      fprintf(fp "INST\t%L\n" list(i~>name i~>libName i~>cellName sid i~>transform i~>bBox))
      unless(i~>libName=="basic"
        fprintf(fp "PINS\t%L\n" list(i~>name foreach(mapcar it setof(ti i~>instTerms ti~>net)
          list(it~>name it~>net~>name))))))
    dbClose(cv))
  close(fp) length(CELLS))'''
FIGURE = r'''fprintf(fp "TAG\t%L\n"
  list(f~>objType f~>layerName f~>purpose
    case(f~>objType
      (("line" "path" "polygon") f~>points)
      ("arc" list(f~>ellipseBBox f~>startAngle f~>stopAngle))
      (("label" "textDisplay") list(f~>xy f~>height f~>justify f~>orient
        if(f~>objType=="label" then f~>theLabel else f~>associate~>name) f~>labelType))
      (t f~>bBox))))'''


def parse_list(raw):
    # OA %L writes quoted/escaped strings and nested coordinate lists.
    stack = [[]]
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', raw):
        token = match[0]
        if token == "(":
            item = []
            stack[-1].append(item)
            stack.append(item)
        elif token == ")":
            stack.pop()
        elif token.startswith('"'):
            stack[-1].append(re.sub(r'\\(.)', lambda m: {"n":"\n","t":"\t","r":"\r"}.get(m[1],m[1]),token[1:-1]))
        else:
            stack[-1].append(None if token == "nil" else float(token))
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("Incomplete OA record")
    return stack[0][0]


def read_graphics(source):
    cells, symbols = {}, {}
    for line in source.read_text(encoding="utf-8").splitlines():
        tag, raw = line.split("\t",1)
        row = parse_list(raw)
        if tag == "CELL":
            key = "/".join(row[:2])
            cells[key] = cell = {"box":row[2], "shapes":[], "instances":[], "wires":[], "pins":{}}
        elif tag == "SYM":
            sid, bounds, nested = row
            if nested:
                print(f"Symbol {sid:g}: rendering top-level graphics and instance bounds only", file=sys.stderr)
            symbols[sid] = symbol = {"box":bounds, "shapes":[]}
        elif tag == "INST":
            cell["instances"].append(row)
        elif tag == "G":
            cell["shapes"].append(row)
        elif tag == "WIRE":
            cell["wires"].append(row)
        elif tag == "PINS":
            cell["pins"][row[0]] = dict(row[1] or [])
        elif tag == "S":
            symbol["shapes"].append(row)
        else:
            raise ValueError(tag)
    return cells,symbols


AXES = {"R0":(1,0,0,1), "R90":(0,1,-1,0), "R180":(-1,0,0,-1), "R270":(0,-1,1,0),
        "MX":(1,0,0,-1), "MY":(-1,0,0,1), "MXR90":(0,1,1,0), "MYR90":(0,-1,-1,0)}
IDENTITY = ((0,0),"R0",1)


def num(x):
    return f"{x:.6f}".rstrip("0").rstrip(".") or "0"


def transform(point, pose):
    (tx,ty),orient,mag = pose
    a,b,c,d = AXES[orient]
    x,y = point
    return tx+mag*(a*x+c*y), ty+mag*(b*x+d*y)


def screen_box(box, pose):
    # The same reflected coordinate system is used for SVG and hit rectangles.
    (x,y),(u,v) = [transform(p,pose) for p in box]
    return [min(x,u),-max(y,v),abs(u-x),abs(v-y)]


def tag(parent, kind, **attrs):
    return ET.SubElement(parent,kind,{k.replace("_","-"):num(v) if isinstance(v,(float,int)) else v for k,v in attrs.items()})


def draw_label(svg, spec, layer, pose, inst, cell):
    pos,height,justify,orient,value,label_type = spec
    if not value or not pos:
        return
    if label_type in {"ILLabel","NLPLabel"}:
        value = {"cdsName()":inst,"[@instanceName]":inst,"[@cellName]":cell,"[@partName]":cell}.get(value)
    if not value:
        return
    x,y = transform(pos,pose)
    a,b,c,d = AXES[pose[1]]
    e,f,g,h = AXES[orient]
    ux,uy,vx,vy = a*e+c*f,b*e+d*f,a*g+c*h,b*g+d*h
    horizontal = ux!=0
    reverse = (ux if horizontal else uy)<0
    flip_y = (vy if horizontal else -vx)<0
    align = justify.lower()
    anchor = "middle"
    if align.endswith(("left","right")):
        anchor = "start" if align.endswith("left")!=reverse else "end"
    size=height*pose[2]
    offset = (0.34 if align.startswith("center") else
              0.78 if align.startswith("upper")!=flip_y else 0)
    t = tag(svg,"text",transform=f"translate({num(x)} {num(-y)})"+("" if horizontal else " rotate(-90)"),
            y=offset*size,font_size=size,text_anchor=anchor,
            fill={"wire":"#b3dfb8","device":"#ecd99c","pin":"#e0cc93","instance":"#ffe2ad"}.get(layer,"#c5d6de"))
    for i,line in enumerate(value.splitlines()):
        if i: tag(t,"tspan",x=0,dy=size*1.15).text=line
        else: t.text=line


def draw_shape(group, svg, shape, pose, inst="", cell=""):
    kind,layer,purpose,geo = shape
    if kind in ("label","textDisplay"):
        draw_label(svg,geo,layer,pose,inst,cell)
        return
    if layer=="instance" and kind=="rect":
        return  # OA selection boundary, drawn separately only when selected.
    color={"wire":"#81c799","device":"#a6d5e7","pin":"#dcc58c","text":"#98aebc"}.get(layer,"#acc5d1")
    style={"fill":"none","stroke":color,"stroke_width":.024 if kind=="path" else .0125}
    if kind in ("line","path","polygon"):
        if kind=="polygon" and layer=="pin":style["fill"]=color
        tag(group,"polygon" if kind=="polygon" else "polyline",
            points=" ".join(num(x)+","+num(y) for x,y in geo),**style)
    elif kind in ("rect","ellipse"):
        (x,y),(u,v)=geo
        if layer=="pin" or (layer=="wire" and kind=="ellipse"):style["fill"]=color
        if kind=="rect":tag(group,"rect",x=x,y=y,width=u-x,height=v-y,**style)
        else:tag(group,"ellipse",cx=(x+u)/2,cy=(y+v)/2,rx=(u-x)/2,ry=(v-y)/2,**style)
    elif kind=="arc":
        ((x,y),(u,v)),start,end=geo
        rx,ry=(u-x)/2,(v-y)/2
        def endpoint(theta):
            return num(x+rx+rx*math.cos(theta))+" "+num(y+ry+ry*math.sin(theta))
        large=int((end-start)%(2*math.pi)>math.pi)
        tag(group,"path",d=f"M {endpoint(start)} A {num(rx)} {num(ry)} 0 {large} 1 {endpoint(end)}",**style)
    else:
        # OA provides the bounding box for other display-only primitives.
        (x,y),(u,v)=geo
        tag(group,"rect",x=x,y=y,width=u-x,height=v-y,**style)


def draw_set(svg, labels, shapes, pose, inst="", cell=""):
    (tx,ty),orientation,mag=pose
    a,b,c,d=AXES[orientation]
    matrix=" ".join(num(v) for v in (a*mag,-b*mag,c*mag,-d*mag,tx,-ty))
    grp=tag(svg,"g",transform="matrix("+matrix+")")
    for shape in shapes:
        draw_shape(grp,labels,shape,pose,inst,cell)


def members(expression):
    result = []
    for part in expression.split(","):
        repeat = re.fullmatch(r"<\*(\d+)>(.+)",part)
        result.extend(vector(repeat[2])*int(repeat[1]) if repeat else vector(part))
    return result


def wire_manifest(cell, items):
    wires = {}
    for name,points in cell["wires"]:
        if name and len(points)>=2:
            wires.setdefault(name,[]).append([[x,-y] for x,y in points])
    if not wires:
        return []
    pins = {}
    for name,nets in cell["pins"].items():
        for item in expand({"name":name,"nets":nets}):
            pins[item["name"]] = item["nets"]
    if pins != {item["name"]:item["nets"] for item in items}:
        raise ValueError("Wire and hierarchy snapshots disagree on instance connectivity")
    endpoints = {}
    for inst,nets in pins.items():
        for port,net in nets.items():
            bits,terminals = members(net),members(port)
            for index,bit in enumerate(bits):
                pin = terminals[index] if len(terminals)==len(bits) else port
                endpoints.setdefault(bit,{}).setdefault(inst,set()).add(pin)
    result = []
    for name,paths in wires.items():
        bits = list(dict.fromkeys(members(name)))
        connected = {}
        for bit in bits:
            for inst,ports in endpoints.get(bit,{}).items():
                connected.setdefault(inst,set()).update(ports)
        result.append({"name":name,"bits":bits,"paths":paths,
                       "pins":{inst:sorted(ports) for inst,ports in connected.items()}})
    return result


def build(model, source, dist):
    cells,symbols=read_graphics(source)
    if cells.keys()!={k for k,v in model["cells"].items() if not v.get("layoutOnly")}:raise ValueError("Hierarchy and schematic masters differ")
    out=dist/"schematics"
    out.mkdir(exist_ok=True)
    manifest={"revision":model["revision"],"source":source.name,"cells":{}}
    for key,cell in cells.items():
        bounds=screen_box(cell["box"],IDENTITY)
        svg=ET.Element("svg",{"xmlns":"http://www.w3.org/2000/svg","viewBox":" ".join(map(num,bounds)),
                              "font-family":"Consolas,monospace","stroke-linejoin":"round","stroke-linecap":"round"})
        labels=ET.Element("g")
        draw_set(svg,labels,cell["shapes"],IDENTITY)
        hits=[]
        expected={i["name"]:i["master"] for i in model["cells"][key]["items"]}
        actual={}
        for name,lib,master,sid,pose,full_box in cell["instances"]:
            symbol=symbols[sid]
            draw_set(svg,labels,symbol["shapes"],pose,name,master)
            if lib=="basic":continue
            boxes=[g[3] for g in symbol["shapes"] if g[:3]==["rect","instance","drawing"]]
            box=screen_box(boxes[0],pose) if boxes else screen_box(full_box,IDENTITY)
            ids=vector(name)
            for ident in ids:
                if ident in actual:raise ValueError(f"Duplicate symbol {key}/{ident}")
                actual[ident]=lib+"/"+master
            hits.append({"name":name,"ids":ids,"box":[round(n,7) for n in box]})
        if actual!=expected:raise ValueError(f"Instance bindings differ in {key}")
        svg.append(labels)
        from hashlib import sha256
        asset=sha256(key.encode()).hexdigest()[:24]+".svg"
        if not re.fullmatch(r"[\w.-]+",asset):raise ValueError(key)
        (out/asset).write_bytes(ET.tostring(svg,encoding="utf-8"))
        manifest["cells"][key]={"src":"schematics/"+asset,"bounds":bounds,"hits":hits,
                                "wires":wire_manifest(cell,model["cells"][key]["items"])}
    (dist/"schematic-data.js").write_text("globalThis.SCHEMATICS = "+json.dumps(manifest,ensure_ascii=False,separators=(",",":"))+";\n",encoding="utf-8")
    print(len(cells),"schematics;",len(symbols),"symbol definitions;",sum(len(c["hits"]) for c in manifest["cells"].values()),"instance symbols")


