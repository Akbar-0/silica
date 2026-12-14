"""Generate a read-only Virtuoso export for the selected library and top."""
import re
from pathlib import PurePosixPath
from schematic_export import QUERY as SCHEMATIC, FIGURE

QUERY = r'''let((todo seen pair lib cell cv lv box shapeCount key fp cdf)
  fp=outfile("OUTPUT")
  unless(fp error("Cannot open hierarchy snapshot"))
  todo=list(list(LIBRARY TOPCELL))
  while(todo
    pair=car(todo) todo=cdr(todo) lib=car(pair) cell=cadr(pair)
    unless(member(pair seen)
      seen=cons(pair seen)
      cv=dbOpenCellViewByType(lib cell "schematic" "" "r")
      unless(cv error("Missing schematic %s/%s" lib cell))
      fprintf(fp "CELL\t%s\t%s\t%L\n" lib cell cv~>modified)
      foreach(term cv~>terminals fprintf(fp "PIN\t%s\t%s\n" term~>name term~>direction))
      when(ddGetObj(lib cell "layout")
        lv=dbOpenCellViewByType(lib cell "layout" "" "r")
        when(lv
          shapeCount=length(lv~>shapes)+length(lv~>instances)
          box=if(lv~>prBoundary then lv~>prBoundary~>bBox else lv~>bBox)
          when(box && (lv~>prBoundary || shapeCount>0)
            fprintf(fp "LAY\t%L\t%s\t%d\n" box if(lv~>prBoundary then "prBoundary" else "bBox") shapeCount))
          dbClose(lv)))
      foreach(i cv~>instances
        fprintf(fp "INST\t%s\t%s\t%s\n" i~>name i~>libName i~>cellName)
        foreach(it i~>instTerms when(it~>net fprintf(fp "NET\t%s\t%s\n" it~>name it~>net~>name)))
        if(!member(i~>libName PRIMITIVES) && !member(list(i~>libName i~>cellName) LEAFMASTERS) &&
           ddGetObj(i~>libName i~>cellName "schematic")
          then todo=cons(list(i~>libName i~>cellName) todo)
          else
            when(member(i~>libName STANDARDS) && ddGetObj(i~>libName i~>cellName "layout")
              lv=dbOpenCellViewByType(i~>libName i~>cellName "layout" "" "r")
              when(lv
                box=if(lv~>prBoundary then lv~>prBoundary~>bBox else lv~>bBox)
                when(box fprintf(fp "HARD\t%L\t%s\n" box if(lv~>prBoundary then "prBoundary" else "bBox")))
                dbClose(lv)))
            cdf=cdfGetInstCDF(i)
            when(cdf foreach(p cdf~>parameters
              when(member(p~>name append(EXTRA '("w" "wf" "fw" "l" "m" "nf" "multi" "fingers" "nfin" "wt" "lt" "wr" "lr" "c" "r" "resistance" "capacitance" "cap" "width" "length" "segments" "series" "s" "mf" "segL" "segW" "rows" "simM" "segNum" "nseg" "segN" "fr" "simR")))
                fprintf(fp "PAR\t%s\t%L\n" p~>name p~>value))))
            foreach(p i~>prop
              when(member(p~>valueType '("string" "float" "int"))
                fprintf(fp "PROP\t%s\t%L\n" p~>name p~>value)))))
      dbClose(cv)))
  close(fp) reverse(seen))'''


def literal(value):
    if not isinstance(value,str) or not value or any(ord(c)<32 for c in value):
        raise ValueError("Expected a nonempty single-line SKILL string")
    body="".join("\\"+c if c in '"\\' else c if ord(c)<127 else
                 "".join("\\%03o"%b for b in c.encode()) for c in value)
    return '"'+body+'"'


def quoted_list(values):
    return "'("+" ".join(map(literal,values))+")"


def make_query(lib,top,profile,hierarchy,graphics):
    for value in (lib,top):
        if "/" in value:raise ValueError("Library and cell are separate names")
    leaves=[]
    for name in profile.get("devices",{}):
        parts=name.split("/")
        if len(parts)!=2:raise ValueError("Use library/cell in devices")
        leaves.append("("+" ".join(map(literal,parts))+")")
    extras=sorted({v for rule in profile.get("devices",{}).values() for v in rule.get("parameters",{}).values()})
    tokens={"LIBRARY":literal(lib),"TOPCELL":literal(top),"PRIMITIVES":quoted_list(
        ["basic","analogLib",*profile.get("primitive_libraries",[])]),
        "LEAFMASTERS":"'("+" ".join(leaves)+")","STANDARDS":quoted_list(profile.get("standard_libraries",[])),
        "EXTRA":quoted_list(extras),'"OUTPUT"':literal(str(hierarchy))}
    pattern="|".join(map(re.escape,tokens))
    hierarchy_query=re.sub(pattern,lambda m:tokens[m[0]],QUERY)
    shapes=SCHEMATIC.replace("CELLS","fpMasters").replace("FIGURE",FIGURE.replace("TAG","G")).replace("SYMBOLFIG",FIGURE.replace("TAG","S"))
    shapes=shapes.replace('"OUTPUT"',literal(str(graphics)))
    return "let((fpMasters) fpMasters="+hierarchy_query+"\n"+shapes+"\n)\n"


def make_replica_skill(lib,src_cell,dst_cell,views=("schematic","symbol"),overwrite=False):
    """Generate a copy-on-write SKILL script that clones src_cell views into dst_cell in the same library.
    Original src_cell views are opened strictly read-only ("r") and closed immediately.
    """
    for value in (lib,src_cell,dst_cell):
        if "/" in value:raise ValueError("Library and cell are separate names")
    if src_cell==dst_cell:
        raise ValueError("Replica cell name must differ from original cell name")
    ow="t" if overwrite else "nil"
    return (
        "let((lib src dst copied)\n"
        f"  lib={literal(lib)} src={literal(src_cell)} dst={literal(dst_cell)} copied=nil\n"
        f"  unless({ow}\n"
        f"    when(ddGetObj(lib dst \"schematic\") error(\"Replica cell already exists: %s/%s\" lib dst)))\n"
        f"  foreach(vw {quoted_list(list(views))}\n"
        "    let((cvSrc cvDst old)\n"
        "      old=dbFindOpenCellView(ddGetObj(lib) dst vw)\n"
        "      when(old dbPurge(old))\n"
        "      when(ddGetObj(lib src vw)\n"
        "        cvSrc=dbOpenCellViewByType(lib src vw \"\" \"r\")\n"
        "        when(cvSrc\n"
        f"          cvDst=dbCopyCellView(cvSrc lib dst vw nil nil {ow})\n"
        "          dbClose(cvSrc)\n"
        "          when(cvDst dbSave(cvDst) dbPurge(cvDst) copied=cons(vw copied))))))\n"
        "  unless(member(\"schematic\" copied) error(\"Failed to create replica schematic %s/%s\" lib dst))\n"
        "  list(\"REPLICA_OK\" lib dst reverse(copied)))\n"
    )
