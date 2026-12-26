"""Prepare and read Cadence PVS DRC/LVS runs.

PVS control files and the auCdl si.env differ between sites, so this copies them
from a run that already works there and changes only the cell name and paths.
"""
import json
from pathlib import Path
import re
import shlex


def _abs(value, name):
    if not value or not str(value).startswith("/") or any(c in str(value) for c in "'\"\n\\!"):
        raise ValueError(f"{name} must be an absolute path without quotes: {value!r}")
    return str(value)


def _retarget(text, old_cell, cell, old_dirs, run_dir):
    for old in sorted({d.rstrip("/") for d in old_dirs if d}, key=len, reverse=True):
        text = re.sub(re.escape(old) + r"(?=[/\"'\s;]|$)", lambda _: run_dir, text)
    return re.sub(r"(?<![A-Za-z0-9_])" + re.escape(old_cell) + r"(?![A-Za-z0-9_])", lambda _: cell, text)


def prepare(lib, cell, old_cell, out_dir, run_dir, cds_dir, setup, drc_rules, lvs_rules, drc_control,
            lvs_control, si_env, layer_map, tech_lib, old_dirs=(), power=(), ground=()):
    for value in (lib, cell, old_cell, tech_lib):
        if not re.fullmatch(r"[A-Za-z0-9_]+", value or ""):
            raise ValueError(f"Invalid library or cell name: {value!r}")
    for net in (*power, *ground):
        if not re.fullmatch(r"[A-Za-z0-9_]+!?", net):
            raise ValueError(f"Invalid supply net: {net!r}")
    run_dir = _abs(run_dir, "run directory").rstrip("/")
    paths = {k: _abs(v, k) for k, v in dict(cds_dir=cds_dir, setup=setup, drc_rules=drc_rules, lvs_rules=lvs_rules, layer_map=layer_map).items()}
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise ValueError(f"Output directory is not empty: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir.chmod(0o700)

    def copy(src, name, extra=""):
        text = _retarget(Path(src).read_text(encoding="utf-8", errors="surrogateescape"), old_cell, cell, old_dirs, run_dir)
        if extra:
            text = text.rstrip("\n") + "\n" + extra
        (out_dir / name).write_text(text, encoding="utf-8", errors="surrogateescape", newline="\n")
        return text

    copy(drc_control, "pvsdrcctl")
    supplies = "".join(f"lvs_power_name {n};\n" for n in power) + "".join(f"lvs_ground_name {n};\n" for n in ground)
    lvs_text = copy(lvs_control, "pvslvsctl", supplies)
    env = copy(si_env, "si.env")
    for key, value in (("simLibName", lib), ("simCellName", cell), ("simViewName", "schematic")):
        env, n = re.subn(rf"(?m)^{key}\s*=.*$", f'{key} = "{value}"', env)
        if not n:
            env = env.rstrip("\n") + f'\n{key} = "{value}"\n'
    (out_dir / "si.env").write_text(env, encoding="utf-8", errors="surrogateescape", newline="\n")
    (out_dir / "control").write_text("", encoding="utf-8")  # si stops without this file

    q = shlex.quote
    script = f"""#!/bin/csh -f
# Usage: csh -f run_pvs.csh export|drc|lvs|all      Libraries are only read.
if ($#argv != 1) then
  echo "Usage: run_pvs.csh export|drc|lvs|all"; exit 2
endif
set stage = $1
set path = (/usr/local/bin /usr/bin /bin /usr/sbin /sbin)
source {q(paths['setup'])}
if (! $?PVS_HOME) then
  echo "PVS_HOME is not set. Note: plain 'pvs' may be the Linux LVM tool."; exit 3
endif
set run = {q(run_dir)}
if ($stage == export || $stage == all) then
  cd {q(paths['cds_dir'])} || exit 4
  strmout -library {lib} -topCell {cell} -view layout -techLib {tech_lib} -strmFile $run/{cell}.gds \\
    -runDir $run -logFile $run/strmout.log -layerMap {q(paths['layer_map'])} -hierDepth 32 -labelDepth 32 \\
    -maxVertices 2048 -case Preserve -convertDot node -convertPin geometry -pinAttNum 0 -strmVersion 5
  if ($status) exit 5
  si -batch $run >& $run/si.run.log
  if ($status || ! -s $run/netlist) then
    echo "Netlisting failed, see $run/si.run.log"; exit 6
  endif
  cp $run/netlist $run/{cell}.cdl
endif
if ($stage == drc || $stage == all) then
  cd $run && $PVS_HOME/bin/pvs -drc -top_cell {cell} -ui_data -control $run/pvsdrcctl {q(paths['drc_rules'])} >& $run/drc.log
  if ($status) exit 7
endif
if ($stage == lvs || $stage == all) then
  cd $run && $PVS_HOME/bin/pvs -lvs -top_cell {cell} -source_top_cell {cell} -spice $run/{cell}.spi \\
    -control $run/pvslvsctl -ui_data -gdb_data {q(paths['lvs_rules'])} >& $run/lvs.log
  if ($status) exit 8
endif
"""
    (out_dir / "run_pvs.csh").write_text(script, encoding="utf-8", newline="\n")
    for f in out_dir.iterdir():
        f.chmod(0o700 if f.suffix == ".csh" else 0o600)
    leftovers = sorted({p for p in re.findall(r'"(/[^"\n]+)"', (out_dir / "pvsdrcctl").read_text(errors="replace") + lvs_text) if not p.startswith(run_dir)})
    return {"runDir": run_dir, "script": "run_pvs.csh", "stages": ["export", "drc", "lvs"],
            "supplies": {"power": list(power), "ground": list(ground)}, "pathsStillOutsideRunDir": leftovers}


def parse(drc=None, lvs=None, ignore=()):
    """Summaries only. Text that is not recognized is reported as unknown, never as a pass."""
    out = {"drc": None, "lvs": None}
    if drc:
        text = Path(drc).read_text(encoding="utf-8", errors="replace")
        rows = re.findall(r"(?m)^\s*RULECHECK\s+(\S+?)[\s.]*(?:Total\s+Results?|TOTAL\s+Result\s+Count\s*=)\s*(\d+)", text)
        found = {name: int(n) for name, n in rows if int(n)}
        real = {k: v for k, v in found.items() if k not in set(ignore)}
        out["drc"] = {"recognized": bool(rows), "rulesChecked": len(rows), "violations": real,
                      "ignored": {k: v for k, v in found.items() if k not in real}, "clean": bool(rows) and not real}
    if lvs:
        text = Path(lvs).read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?im)^[\s#*|]*(?:run|comparison|lvs)?\s*result\s*[:=]\s*(MISMATCH|MATCH)\b", text)
        out["lvs"] = {"recognized": bool(m), "match": bool(m and m[1].upper() == "MATCH")}
    checked = [v for v in out.values() if v]
    out["overallPass"] = bool(out["drc"] and out["lvs"] and out["drc"]["clean"] and out["lvs"]["match"])
    out["unrecognized"] = any(not v["recognized"] for v in checked)
    return out
