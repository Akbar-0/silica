"""View an existing schematic + layout hierarchy in the workbench, without a live link.

`view-export` writes read-only SKILL that the user loads in their own CIW.
`view-import` turns the resulting text files into a workspace.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

import extract
import fp_lib
import reverse_import

HIERARCHY, GRAPHICS = "hierarchy.tsv", "schematic.tsv"
_WRITES = re.compile(r"\b(?:dbSave|dbCreate\w*|dbDelete\w*|dbReopen\w*|dbCopy\w*|ddDelete\w*|ddCreate\w*|techSet\w*|techSave\w*)\b")


def _dump_name(cell: str) -> str:
    if not re.fullmatch(r"[\w.+-]+", cell):
        raise ValueError(f"Unsupported cell name {cell!r}")
    return f"layout_{cell}.dump"


def write_export(lib: str, top: str, cells: list[str], folder: Path, remote_dir: str | None, profile: dict) -> dict:
    """Write the SKILL files. `remote_dir` is the same folder as Virtuoso sees it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    remote = PurePosixPath(remote_dir or folder.resolve().as_posix())
    cells = list(dict.fromkeys([top, *cells]))
    scripts = {"schematic.il": extract.make_query(lib, top, profile, remote / HIERARCHY, remote / GRAPHICS)}
    for cell in cells:
        dump = _dump_name(cell)
        scripts[dump[:-5] + ".il"] = reverse_import.make_layout_dump_skill(lib, cell, str(remote / dump))
    for name, text in scripts.items():
        found = _WRITES.search(text)
        if found:
            raise RuntimeError(f"{name} is not read-only: {found[0]}")
        (folder / name).write_text(text, encoding="utf-8")
    run_all = "; Read-only: opens cells with \"r\" and writes text files next to this script\n" + "".join(
        f"load({reverse_import.skill_lit(str(remote / name))})\n" for name in scripts
    ) + 'printf("Silica view export finished\\n")\n'
    (folder / "run_all.il").write_text(run_all, encoding="utf-8")
    (folder / "view.json").write_text(json.dumps({"lib": lib, "top": top, "cells": cells}), encoding="utf-8")
    return {"load": f"load({reverse_import.skill_lit(str(remote / 'run_all.il'))})", "cells": cells}


def import_view(folder: Path, work: Path, profile: dict, layer_map: dict | None, publish) -> dict:
    """Build the workspace, then add the finished placement and metal of every exported cell."""
    folder = Path(folder)
    spec = json.loads((folder / "view.json").read_text(encoding="utf-8"))
    lib, top = spec["lib"], spec["top"]
    missing = [n for n in (HIERARCHY, GRAPHICS, *map(_dump_name, spec["cells"])) if not (folder / n).is_file()]
    if missing:
        raise FileNotFoundError("Load run_all.il in the CIW first. Missing: " + ", ".join(missing))
    publish(work, folder / HIERARCHY, folder / GRAPHICS, lib, top, profile)
    design = fp_lib.load_design(Path(work))
    report = {}
    for cell in spec["cells"]:
        master = f"{lib}/{cell}"
        if master not in design["cells"]:
            report[cell] = {"skipped": "not in the schematic hierarchy"}
            continue
        try:
            res = reverse_import.import_dump_to_workspace(
                work, folder / _dump_name(cell), master, layer_map=layer_map, apply_placement=True, view_only=True)
        except Exception as exc:  # one bad cell must not hide the others
            report[cell] = {"failed": f"{type(exc).__name__}: {exc}"}
            continue
        report[cell] = {
            "blocksPlaced": res.get("matchedBlocks", 0),
            "blocksNotFoundInLayout": res.get("parkedBlocks", 0),
            "layoutInstances": f"{res.get('usedInstances', 0)} of {res.get('totalInstances', 0)}",
            "wires": res["wires"], "vias": res["vias"],
        }
    return {"work": str(Path(work).resolve()), "cells": report,
            "note": "For viewing only. Sign-off results stay with your DRC/LVS runs."}
