"""Generic, zero-dependency Calibre signoff deck generator and report parser.

Supports:
- Generating portable SVRF decks (Main DRC, Antenna DRC, LVS+ERC, PEX) and a POSIX /bin/sh driver script
  from workspace dist/signoff-config.json or profile.json rulefiles while enforcing cluster max_threads.
- Parsing Calibre .summary (DRC / Antenna / ERC), .lvs.report, and .pex.report / logs into structured JSON.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import sys

VALID_STAGES = ("drc", "antenna", "lvs", "pex")
STAGE_RULE_KEYS = {
    "drc": "drc_rules",
    "antenna": "antenna_rules",
    "lvs": "lvs_rules",
    "pex": "pex_rules",
}
DEFAULT_POWER_NETS = ("VDD", "VDDA", "VDDD")
DEFAULT_GROUND_NETS = ("GND", "VSS", "GNDA", "GNDD")


def _svrf_quote(value: str) -> str:
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\r\n", "\n").replace("\r", "\n"))


def load_signoff_rules(
    work_dir: Path | None = None,
    profile_path: Path | None = None,
    overrides: dict | None = None,
) -> dict:
    """Merge signoff configuration from workspace dist/signoff-config.json, profile.json, and CLI overrides."""
    merged: dict = {}
    if work_dir:
        ws_cfg = Path(work_dir) / "dist" / "signoff-config.json"
        if ws_cfg.exists():
            raw = json.loads(ws_cfg.read_text(encoding="utf-8-sig"))
            if isinstance(raw.get("signoff"), dict):
                merged.update(raw["signoff"])
    if profile_path and Path(profile_path).exists():
        raw = json.loads(Path(profile_path).read_text(encoding="utf-8-sig"))
        if isinstance(raw.get("signoff"), dict):
            merged.update(raw["signoff"])
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                merged[k] = v
    return merged


def _build_drc_svrf(cell: str, gds_path: str, rulefile: str, db_name: str, summary_name: str) -> str:
    lines = [
        f"LAYOUT PATH {_svrf_quote(gds_path)}",
        f"LAYOUT PRIMARY {_svrf_quote(cell)}",
        "LAYOUT SYSTEM GDSII",
        f"DRC RESULTS DATABASE {_svrf_quote(db_name)} ASCII",
        f"DRC SUMMARY REPORT {_svrf_quote(summary_name)}",
        "DRC MAXIMUM RESULTS ALL",
        "DRC MAXIMUM VERTEX 4096",
        f"INCLUDE {_svrf_quote(rulefile)}",
        "",
    ]
    return "\n".join(lines)


def _build_lvs_svrf(
    cell: str,
    gds_path: str,
    cdl_path: str,
    rulefile: str,
    power_nets: tuple[str, ...],
    ground_nets: tuple[str, ...],
) -> str:
    pwr = " ".join(_svrf_quote(n) for n in power_nets)
    gnd = " ".join(_svrf_quote(n) for n in ground_nets)
    lines = [
        f"LAYOUT PATH {_svrf_quote(gds_path)}",
        f"LAYOUT PRIMARY {_svrf_quote(cell)}",
        "LAYOUT SYSTEM GDSII",
        f"SOURCE PATH {_svrf_quote(cdl_path)}",
        f"SOURCE PRIMARY {_svrf_quote(cell)}",
        "SOURCE SYSTEM SPICE",
        f"LVS REPORT {_svrf_quote(cell + '.lvs.report')}",
        "LVS REPORT OPTION S",
    ]
    if pwr:
        lines.append(f"LVS POWER NAME {pwr}")
    if gnd:
        lines.append(f"LVS GROUND NAME {gnd}")
    lines.extend([
        f"ERC RESULTS DATABASE {_svrf_quote(cell + '.erc.results')} ASCII",
        f"ERC SUMMARY REPORT {_svrf_quote(cell + '.erc.summary')}",
        "ERC MAXIMUM RESULTS ALL",
        "ERC PATHCHK GROUND && !POWER",
        "ERC PATHCHK POWER && !GROUND",
        "ERC PATHCHK !POWER && !GROUND",
        f"INCLUDE {_svrf_quote(rulefile)}",
        "",
    ])
    return "\n".join(lines)


def _build_pex_svrf(cell: str, gds_path: str, cdl_path: str, rulefile: str) -> str:
    lines = [
        f"LAYOUT PATH {_svrf_quote(gds_path)}",
        f"LAYOUT PRIMARY {_svrf_quote(cell)}",
        "LAYOUT SYSTEM GDSII",
        f"SOURCE PATH {_svrf_quote(cdl_path)}",
        f"SOURCE PRIMARY {_svrf_quote(cell)}",
        "SOURCE SYSTEM SPICE",
        f"LVS REPORT {_svrf_quote(cell + '.pex.lvs.report')}",
        f"PEX NETLIST {_svrf_quote(cell + '.pex.netlist')} HSPICE 1",
        f"PEX REPORT {_svrf_quote(cell + '.pex.report')}",
        f"INCLUDE {_svrf_quote(rulefile)}",
        "",
    ]
    return "\n".join(lines)


def _build_runner_sh(cell: str, active_stages: list[str], threads: int) -> str:
    lines = [
        "#!/bin/sh",
        "set -u",
        'RUN_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"',
        'cd "$RUN_DIR" || exit 1',
        f'THREADS="${{CALIBRE_THREADS:-{threads}}}"',
        "FAIL=0",
        "",
        "run_stage() {",
        '  stage="$1"',
        '  log="$2"',
        "  shift 2",
        '  echo "[signoff] START $stage (threads=$THREADS)"',
        '  "$@" > "$log" 2>&1',
        "  rc=$?",
        '  echo "[signoff] END   $stage rc=$rc log=$log"',
        '  if [ "$rc" -ne 0 ]; then FAIL=1; fi',
        "}",
        "",
    ]
    if "drc" in active_stages:
        lines.append(f'run_stage drc "{cell}.drc.log" calibre -drc -hier -turbo "$THREADS" run_drc.svrf')
    if "antenna" in active_stages:
        lines.append(f'run_stage antenna "{cell}.ant.log" calibre -drc -hier -turbo "$THREADS" run_antenna.svrf')
    if "lvs" in active_stages:
        lines.append(f'run_stage lvs "{cell}.lvs.log" calibre -lvs -hier -turbo "$THREADS" run_lvs.svrf')
    if "pex" in active_stages:
        lines.append(f'run_stage pex_pdb "{cell}.pex_pdb.log" calibre -xrc -pdb -rc -turbo "$THREADS" run_pex.svrf')
        lines.append(f'run_stage pex_fmt "{cell}.pex_fmt.log" calibre -xrc -fmt -all run_pex.svrf')
    lines.extend([
        "",
        'exit "$FAIL"',
        "",
    ])
    return "\n".join(lines)


def build_submit_command(
    scheduler: str,
    remote_run_dir: str,
    threads: int,
    queue: str | None = None,
) -> str:
    """Build a ready-to-run shell/scheduler command for run_signoff.sh respecting thread count."""
    script_posix = str(PurePosixPath(remote_run_dir) / "run_signoff.sh")
    out_base = PurePosixPath(remote_run_dir)
    if scheduler == "local":
        return f"sh {shlex.quote(script_posix)}"
    if scheduler == "bsub":
        parts = ["bsub", "-n", str(threads), "-R", "span[hosts=1]"]
        if queue:
            parts.extend(["-q", queue])
        parts.extend([
            "-oo", str(out_base / "signoff.lsf.out"),
            "-eo", str(out_base / "signoff.lsf.err"),
            "sh", script_posix,
        ])
        return " ".join(shlex.quote(p) for p in parts)
    if scheduler == "slurm":
        parts = ["sbatch", f"--cpus-per-task={threads}"]
        if queue:
            parts.append(f"--partition={queue}")
        parts.extend([
            f"--output={out_base / 'signoff.slurm.out'}",
            f"--error={out_base / 'signoff.slurm.err'}",
            script_posix,
        ])
        return " ".join(shlex.quote(p) for p in parts)
    raise ValueError(f"Unsupported scheduler: {scheduler!r} (expected local, bsub, or slurm)")


def generate_signoff_bundle(
    out_dir: Path,
    cell: str,
    gds_path: str,
    cdl_path: str | None = None,
    work_dir: Path | None = None,
    profile_path: Path | None = None,
    rules_override: dict | None = None,
    stages: list[str] | tuple[str, ...] = ("drc", "antenna", "lvs"),
    threads: int = 1,
    scheduler: str = "local",
    remote_dir: str | None = None,
    queue: str | None = None,
    lib: str | None = None,
    power_nets: tuple[str, ...] = DEFAULT_POWER_NETS,
    ground_nets: tuple[str, ...] = DEFAULT_GROUND_NETS,
) -> dict:
    """Generate SVRF decks, POSIX runner script, and signoff_manifest.json in out_dir."""
    if not cell or not re.fullmatch(r"[A-Za-z0-9_.$:-]+", cell):
        raise ValueError(f"Invalid cell name: {cell!r}")
    norm_stages: list[str] = []
    for st in stages:
        s = st.strip().lower()
        if s == "ant":
            s = "antenna"
        if s not in VALID_STAGES:
            raise ValueError(f"Unknown signoff stage {st!r}; expected one of {VALID_STAGES}")
        if s not in norm_stages:
            norm_stages.append(s)
    if not norm_stages:
        raise ValueError("Select at least one signoff stage")

    cfg = load_signoff_rules(work_dir=work_dir, profile_path=profile_path, overrides=rules_override)
    max_threads = int(cfg.get("max_threads") or 4)
    if max_threads < 1:
        raise ValueError(f"max_threads must be >= 1, got {max_threads}")
    if threads < 1:
        raise ValueError(f"threads must be >= 1, got {threads}")
    if threads > max_threads:
        raise ValueError(f"Requested threads ({threads}) exceeds configured max_threads ({max_threads})")

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    missing_rules: list[str] = []
    generated_files: list[str] = []
    active_stages: list[str] = []
    expected_reports: dict[str, str] = {}

    for st in norm_stages:
        rkey = STAGE_RULE_KEYS[st]
        rulefile = cfg.get(rkey)
        if not rulefile:
            missing_rules.append(rkey)
            continue
        if st in ("lvs", "pex") and not cdl_path:
            raise ValueError(f"Stage {st!r} requires --cdl path")
        if st == "drc":
            deck = _build_drc_svrf(cell, gds_path, rulefile, f"{cell}.drc.results", f"{cell}.drc.summary")
            _write_lf(out_dir / "run_drc.svrf", deck)
            generated_files.append("run_drc.svrf")
            expected_reports["drc"] = f"{cell}.drc.summary"
        elif st == "antenna":
            deck = _build_drc_svrf(cell, gds_path, rulefile, f"{cell}.ant.results", f"{cell}.ant.summary")
            _write_lf(out_dir / "run_antenna.svrf", deck)
            generated_files.append("run_antenna.svrf")
            expected_reports["antenna"] = f"{cell}.ant.summary"
        elif st == "lvs":
            deck = _build_lvs_svrf(cell, gds_path, cdl_path, rulefile, power_nets, ground_nets)
            _write_lf(out_dir / "run_lvs.svrf", deck)
            generated_files.append("run_lvs.svrf")
            expected_reports["lvs"] = f"{cell}.lvs.report"
            expected_reports["erc"] = f"{cell}.erc.summary"
        elif st == "pex":
            deck = _build_pex_svrf(cell, gds_path, cdl_path, rulefile)
            _write_lf(out_dir / "run_pex.svrf", deck)
            generated_files.append("run_pex.svrf")
            expected_reports["pex"] = f"{cell}.pex.report"
        active_stages.append(st)

    if not active_stages:
        raise ValueError(f"No signoff decks could be generated; missing rulefiles: {missing_rules}")

    runner_path = out_dir / "run_signoff.sh"
    _write_lf(runner_path, _build_runner_sh(cell, active_stages, threads))
    try:
        runner_path.chmod(0o755)
    except OSError:
        pass
    generated_files.append("run_signoff.sh")

    run_dir_for_cmd = remote_dir or out_dir.as_posix()
    submit_cmd = build_submit_command(scheduler, run_dir_for_cmd, threads, queue=queue)

    manifest = {
        "schema": "calibre-signoff-v1",
        "lib": lib,
        "cell": cell,
        "gdsPath": gds_path,
        "cdlPath": cdl_path,
        "stages": active_stages,
        "missingRules": missing_rules,
        "rules": {STAGE_RULE_KEYS[s]: cfg.get(STAGE_RULE_KEYS[s]) for s in active_stages},
        "threads": threads,
        "maxThreads": max_threads,
        "scheduler": scheduler,
        "remoteDir": remote_dir,
        "submitCommand": submit_cmd,
        "generatedFiles": generated_files,
        "expectedReports": expected_reports,
    }
    _write_lf(out_dir / "signoff_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


def parse_drc_summary(path: Path) -> dict:
    """Parse a Calibre DRC / Antenna / ERC .summary report into structured violation counts."""
    path = Path(path)
    if not path.exists():
        return {"file": str(path), "exists": False, "passed": False}
    text = path.read_text(encoding="utf-8-sig", errors="replace")

    executed_m = re.search(r"TOTAL\s+(?:DRC|ERC)\s+RuleChecks\s+Executed:\s*(\d+)", text, re.I)
    total_m = re.search(r"TOTAL\s+(?:DRC|ERC)\s+Results\s+Generated:\s*(\d+)(?:\s*\((\d+)\))?", text, re.I)

    rules: list[dict] = []
    for m in re.finditer(
        r"^\s*RULECHECK\s+(\S+)\s+.*?TOTAL\s+Result\s+Count\s*=\s*(\d+)(?:\s*\((\d+)\))?",
        text,
        re.M,
    ):
        name = m.group(1)
        hier = int(m.group(2))
        flat = int(m.group(3)) if m.group(3) is not None else hier
        if hier > 0 or flat > 0:
            rules.append({"rule": name, "hier": hier, "flat": flat})
    rules.sort(key=lambda r: (-r["flat"], -r["hier"], r["rule"]))

    if total_m:
        total_hier = int(total_m.group(1))
        total_flat = int(total_m.group(2)) if total_m.group(2) is not None else total_hier
    else:
        total_hier = sum(r["hier"] for r in rules)
        total_flat = sum(r["flat"] for r in rules)

    executed = int(executed_m.group(1)) if executed_m else None
    passed = (total_m is not None or executed is not None) and total_hier == 0 and total_flat == 0
    return {
        "file": str(path),
        "exists": True,
        "ruleChecksExecuted": executed,
        "totalHier": total_hier,
        "totalFlat": total_flat,
        "failedRuleCount": len(rules),
        "rules": rules,
        "passed": passed,
    }


def _parse_lvs_object_row(text: str, label: str) -> dict | None:
    m = re.search(
        rf"^\s*{re.escape(label)}:\s*(\d+)\s+(\d+)(?:\s+(\d+))?",
        text,
        re.M,
    )
    if not m:
        return None
    layout_n = int(m.group(1))
    source_n = int(m.group(2))
    out = {"layout": layout_n, "source": source_n, "matched": layout_n == source_n}
    if m.group(3) is not None:
        out["extra"] = int(m.group(3))
    return out


def parse_lvs_report(path: Path) -> dict:
    """Parse a Calibre .lvs.report file into overall status and object counts."""
    path = Path(path)
    if not path.exists():
        return {"file": str(path), "exists": False, "status": "MISSING", "passed": False}
    text = path.read_text(encoding="utf-8-sig", errors="replace")

    status = "UNKNOWN"
    # Check INCORRECT and NOT COMPARED before CORRECT so substring matching never misclassifies.
    banner = text[:4000]
    if re.search(r"\bNOT\s+COMPARED\b", banner):
        status = "NOT_COMPARED"
    elif re.search(r"\bINCORRECT\b", banner):
        status = "INCORRECT"
    elif re.search(r"\bCORRECT\b", banner):
        status = "CORRECT"

    ports = _parse_lvs_object_row(text, "Ports")
    nets = _parse_lvs_object_row(text, "Nets")
    instances = _parse_lvs_object_row(text, "Instances")

    prop_err_m = re.search(r"Property\s+Errors\s*:\s*(\d+)", text, re.I)
    inc_nets_m = re.search(r"Incorrect\s+Nets\s*:\s*(\d+)", text, re.I)
    inc_inst_m = re.search(r"Incorrect\s+Instances\s*:\s*(\d+)", text, re.I)
    warn_m = re.search(r"Number\s+of\s+warnings\s*:\s*(\d+)", text, re.I)

    return {
        "file": str(path),
        "exists": True,
        "status": status,
        "passed": status == "CORRECT",
        "ports": ports,
        "nets": nets,
        "instances": instances,
        "propertyErrors": int(prop_err_m.group(1)) if prop_err_m else None,
        "incorrectNets": int(inc_nets_m.group(1)) if inc_nets_m else None,
        "incorrectInstances": int(inc_inst_m.group(1)) if inc_inst_m else None,
        "warnings": int(warn_m.group(1)) if warn_m else None,
    }


def parse_pex_report(path: Path) -> dict:
    """Parse a Calibre xRC / PEX report or log for completion status and extracted R/C counts."""
    path = Path(path)
    if not path.exists():
        return {"file": str(path), "exists": False, "passed": False}
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    has_err = bool(re.search(r"^\s*(?:ERROR|FATAL)\b", text, re.M | re.I))
    lvs_bad = bool(re.search(r"\bINCORRECT\b|\bNOT\s+COMPARED\b", text))
    res_m = re.search(r"(?:Total\s+)?Resistors?(?:\s+extracted)?\s*[:=]\s*(\d+)", text, re.I)
    cap_m = re.search(r"(?:Total\s+)?(?:Coupling\s+)?Capacitors?(?:\s+extracted)?\s*[:=]\s*(\d+)", text, re.I)
    passed = bool(text.strip()) and not has_err and not lvs_bad
    return {
        "file": str(path),
        "exists": True,
        "passed": passed,
        "hasErrors": has_err,
        "resistors": int(res_m.group(1)) if res_m else None,
        "capacitors": int(cap_m.group(1)) if cap_m else None,
    }


def _discover_first(run_dir: Path, patterns: tuple[str, ...]) -> Path | None:
    for pat in patterns:
        matches = sorted(run_dir.glob(pat))
        if matches:
            return matches[0]
    return None


def parse_signoff_results(
    run_dir: Path | None = None,
    drc: Path | None = None,
    antenna: Path | None = None,
    lvs: Path | None = None,
    erc: Path | None = None,
    pex: Path | None = None,
) -> dict:
    """Auto-discover (via signoff_manifest.json or standard globs) and parse Calibre signoff reports."""
    expected: dict[str, Path] = {}
    manifest = None
    if run_dir:
        run_dir = Path(run_dir).resolve()
        mf_path = run_dir / "signoff_manifest.json"
        if mf_path.exists():
            manifest = json.loads(mf_path.read_text(encoding="utf-8-sig"))
            for k, rel in (manifest.get("expectedReports") or {}).items():
                expected[k] = run_dir / rel

    targets = {
        "drc": Path(drc) if drc else expected.get("drc") or (_discover_first(run_dir, ("*.drc.summary", "*drc*.summary")) if run_dir else None),
        "antenna": Path(antenna) if antenna else expected.get("antenna") or (_discover_first(run_dir, ("*.ant.summary", "*ant*.summary")) if run_dir else None),
        "lvs": Path(lvs) if lvs else expected.get("lvs") or (_discover_first(run_dir, ("*.lvs.report", "*lvs*.report")) if run_dir else None),
        "erc": Path(erc) if erc else expected.get("erc") or (_discover_first(run_dir, ("*.erc.summary", "*erc*.summary")) if run_dir else None),
        "pex": Path(pex) if pex else expected.get("pex") or (_discover_first(run_dir, ("*.pex.report", "*pex*.report")) if run_dir else None),
    }

    stages_out: dict[str, dict] = {}
    missing_expected: list[str] = []

    for key, fpath in targets.items():
        if fpath is None:
            continue
        if key in ("drc", "antenna", "erc"):
            res = parse_drc_summary(fpath)
        elif key == "lvs":
            res = parse_lvs_report(fpath)
        else:
            res = parse_pex_report(fpath)
        stages_out[key] = res
        if key in expected and not res.get("exists"):
            missing_expected.append(key)

    overall_pass = bool(stages_out) and not missing_expected and all(v.get("passed") for v in stages_out.values())
    return {
        "schema": "calibre-signoff-report-v1",
        "runDir": str(run_dir) if run_dir else None,
        "cell": manifest.get("cell") if manifest else None,
        "overallPass": overall_pass,
        "missingExpected": missing_expected,
        "stages": stages_out,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    prep = sub.add_parser("prep", help="generate portable Calibre SVRF decks and POSIX run_signoff.sh")
    prep.add_argument("--out-dir", type=Path, required=True)
    prep.add_argument("--cell", required=True)
    prep.add_argument("--lib")
    prep.add_argument("--gds", required=True, help="GDSII path seen by the Calibre compute host")
    prep.add_argument("--cdl", help="SPICE/CDL netlist path seen by the Calibre compute host (required for lvs/pex)")
    prep.add_argument("--work", type=Path, help="optional floorplan workspace to read dist/signoff-config.json")
    prep.add_argument("--profile", type=Path, help="optional PDK profile.json with signoff rulefiles")
    prep.add_argument("--stages", default="drc,antenna,lvs", help="comma-separated stages: drc,antenna,lvs,pex")
    prep.add_argument("--threads", type=int, default=1)
    prep.add_argument("--max-threads", type=int)
    prep.add_argument("--scheduler", choices=("local", "bsub", "slurm"), default="local")
    prep.add_argument("--remote-dir", help="POSIX run directory on compute host for submitCommand")
    prep.add_argument("--queue", help="optional LSF queue or Slurm partition")
    prep.add_argument("--drc-rules")
    prep.add_argument("--antenna-rules")
    prep.add_argument("--lvs-rules")
    prep.add_argument("--pex-rules")

    prs = sub.add_parser("parse", help="parse Calibre DRC/Antenna/LVS/ERC/PEX reports into JSON")
    prs.add_argument("--dir", type=Path, help="signoff run directory containing manifest or reports")
    prs.add_argument("--drc", type=Path)
    prs.add_argument("--antenna", type=Path)
    prs.add_argument("--lvs", type=Path)
    prs.add_argument("--erc", type=Path)
    prs.add_argument("--pex", type=Path)
    prs.add_argument("--out", type=Path, help="optional JSON output file")
    prs.add_argument("--strict", action="store_true", help="exit non-zero unless overallPass is true")

    args = parser.parse_args()
    if args.cmd == "prep":
        overrides = {
            "drc_rules": args.drc_rules,
            "antenna_rules": args.antenna_rules,
            "lvs_rules": args.lvs_rules,
            "pex_rules": args.pex_rules,
            "max_threads": args.max_threads,
        }
        res = generate_signoff_bundle(
            out_dir=args.out_dir,
            cell=args.cell,
            gds_path=args.gds,
            cdl_path=args.cdl,
            work_dir=args.work,
            profile_path=args.profile,
            rules_override=overrides,
            stages=[s for s in args.stages.split(",") if s.strip()],
            threads=args.threads,
            scheduler=args.scheduler,
            remote_dir=args.remote_dir,
            queue=args.queue,
            lib=args.lib,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    res = parse_signoff_results(
        run_dir=args.dir,
        drc=args.drc,
        antenna=args.antenna,
        lvs=args.lvs,
        erc=args.erc,
        pex=args.pex,
    )
    text = json.dumps(res, indent=2, ensure_ascii=False)
    if args.out:
        _write_lf(args.out, text + "\n")
    print(text)
    if args.strict and not res["overallPass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
