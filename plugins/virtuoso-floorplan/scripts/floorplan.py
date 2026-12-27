"""Create and operate a portable Virtuoso Floorplan v1.4.1 workspace:
built-in zero-port/zero-slot NFS mailbox CIW link (no third-party bridge required),
copy-on-write replica, real PDK PCell 1:1 bBox/terminal/plate calibration (calibrate-pcells),
atomic profile rebuild (rebuild-profile), schematic capture/import, reverse-import OA layouts,
recursive DRC + device-plate + open-net/floating-drop audit, render PNGs, 1:1 OA blueprints,
and portable Calibre signoff deck generation & report parsing (signoff-prep / signoff-parse).
"""
import argparse
from datetime import datetime
import hashlib
import importlib
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
from uuid import uuid4

import build_model
import calibre_signoff
import extract
import fp_link
import oa_workflow
import pcell_calibrate
import pvs_signoff
import render_layout
import finished_view
import reverse_import
import schematic_export

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent


def script_data(path, name, value):
    path.write_text("globalThis." + name + " = " + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


def profile_at(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path else {}


def _open_client(args):
    if getattr(args, "mailbox", None):
        return fp_link.MailboxClient(
            args.mailbox,
            pid=getattr(args, "pid", None),
            mount=getattr(args, "mailbox_mount", None),
            ssh=getattr(args, "ssh", None),
            ssh_config=getattr(args, "ssh_config", None),
        )
    if getattr(args, "adapter", None):
        module, sep, name = args.adapter.partition(":")
        if not sep:
            raise ValueError("Expected module:factory for the local adapter")
        return getattr(importlib.import_module(module), name)()
    from virtuoso_bridge import VirtuosoClient
    return VirtuosoClient.from_env(profile=getattr(args, "connection", None), log_to_ciw=False)


def publish(work, hierarchy, graphics, lib, top, profile, routing_seed=None):
    work = work.resolve()
    if work.exists():
        raise ValueError(f"Choose a new workspace directory. Already exists: {work}")
    model = build_model.build(hierarchy, lib, top, profile)
    sha = hashlib.sha256()
    for content in [hierarchy.read_bytes(), graphics.read_bytes(), json.dumps(profile, sort_keys=True).encode()]:
        sha.update(len(content).to_bytes(8, "big"))
        sha.update(content)
    model["revision"] = sha.hexdigest()[:24]
    stage = work.with_name("." + work.name + "-" + uuid4().hex)
    stage.mkdir(parents=True)
    try:
        dist = stage / "dist"
        shutil.copytree(PLUGIN / "web", dist)
        schematic_export.build(model, graphics, dist)
        script_data(dist / "design.js", "FLOORPLAN_DATA", model)
        script_data(dist / "initial-plan.js", "INITIAL_FLOORPLAN", dict(revision=model["revision"], masters={}))
        script_data(dist / "reviewed-placement.js", "REVIEWED_PLACEMENT", dict(revision=model["revision"], edition="1", positions={}, notes={}))
        script_data(dist / "physical-plan.js", "PHYSICAL_PLAN", dict(revision=model["revision"], edition="initial", masters={}, notes={}))
        rt_payload = dict(revision=model["revision"], edition="empty", masters={})
        if routing_seed:
            rt_payload = dict(routing_seed, revision=model["revision"])
        script_data(dist / "routing-plan.js", "ROUTING_PLAN", rt_payload)
        # Persist upfront DRC/LVS/Antenna/PEX rulefiles, metal DRC rules, and device pitch calibrations
        signoff_cfg = {
            "signoff": profile.get("signoff", {}),
            "metal_rules": profile.get("metal_rules", {}),
            "devices": {
                k: {fk: fv for fk, fv in v.items() if fk in ("abut_pitch_um", "res_margin_um", "seg_sp_um", "size_um", "unit_size_um")}
                for k, v in profile.get("devices", {}).items()
            },
        }
        (dist / "signoff-config.json").write_text(json.dumps(signoff_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        if profile.get("pcell_calibration"):
            (dist / "pcell-calibration.json").write_text(json.dumps(profile["pcell_calibration"], indent=2, ensure_ascii=False), encoding="utf-8")
        # Cache raw capture inputs so rebuild-profile & calibrate-pcells can refresh dist/ atomically without losing schematic!
        cap_dir = stage / ".local" / "capture"
        cap_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hierarchy, cap_dir / "hierarchy.tsv")
        shutil.copy2(graphics, cap_dir / "graphics.tsv")
        (cap_dir / "profile.json").write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        (cap_dir / "meta.json").write_text(json.dumps({"lib": lib, "top": top}, indent=2, ensure_ascii=False), encoding="utf-8")
        stage.rename(work)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    unknown = sorted({i["master"] for cell in model["cells"].values() for i in cell["items"] if i.get("kind") == "unknown"})
    missing_signoff = [k for k in ("drc_rules", "lvs_rules") if not profile.get("signoff", {}).get(k)]
    diag = model.get("diagnostics", {})
    print(json.dumps(dict(
        workspace=str(work),
        top=model["top"],
        masters=len(model["cells"]),
        uncalibrated=unknown,
        missingSignoffRules=missing_signoff,
        unresolvedStops=len(diag.get("unresolvedStops", [])),
        busWarnings=len(diag.get("busWarnings", [])),
    ), ensure_ascii=False))


def _load_js_var(path):
    raw = path.read_text(encoding="utf-8-sig").strip()
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])


def rebuild_workspace(work, profile=None, pcell_cal=None, hierarchy=None, graphics=None):
    """Rebuild dist/design.js, schematic-data.js, signoff-config.json, pcell-calibration.json & web assets
    atomically while preserving physical-plan / routing-plan and keeping revisions synchronized.
    """
    work = Path(work).resolve()
    dist = work / "dist"
    cap_dir = work / ".local" / "capture"
    meta_file = cap_dir / "meta.json"
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8-sig"))
        lib, top = meta["lib"], meta["top"]
    else:
        old_design = _load_js_var(dist / "design.js")
        lib, top = old_design["top"].split("/", 1)
    h_file = Path(hierarchy) if hierarchy else (cap_dir / "hierarchy.tsv")
    g_file = Path(graphics) if graphics else (cap_dir / "graphics.tsv")
    if not h_file.exists() or not g_file.exists():
        raise FileNotFoundError(f"Missing cached capture TSVs in {cap_dir}; pass --hierarchy and --graphics")
    prof = dict(profile) if profile is not None else (
        json.loads((cap_dir / "profile.json").read_text(encoding="utf-8-sig")) if (cap_dir / "profile.json").exists() else {}
    )
    if pcell_cal is not None:
        prof["pcell_calibration"] = pcell_cal
    elif "pcell_calibration" not in prof and (dist / "pcell-calibration.json").exists():
        prof["pcell_calibration"] = json.loads((dist / "pcell-calibration.json").read_text(encoding="utf-8-sig"))

    model = build_model.build(h_file, lib, top, prof)
    sha = hashlib.sha256()
    for content in [h_file.read_bytes(), g_file.read_bytes(), json.dumps(prof, sort_keys=True).encode()]:
        sha.update(len(content).to_bytes(8, "big"))
        sha.update(content)
    model["revision"] = sha.hexdigest()[:24]

    # Refresh static web UI assets (app.js, schematic.js, etc.) without touching dist/*.js data
    for src in (PLUGIN / "web").iterdir():
        if src.is_file():
            shutil.copy2(src, dist / src.name)

    schematic_export.build(model, g_file, dist)
    script_data(dist / "design.js", "FLOORPLAN_DATA", model)

    # Sync revision in existing plan JS files so browser & bridge never hit stale revision errors
    for fname, varname in [
        ("initial-plan.js", "INITIAL_FLOORPLAN"),
        ("reviewed-placement.js", "REVIEWED_PLACEMENT"),
        ("physical-plan.js", "PHYSICAL_PLAN"),
        ("routing-plan.js", "ROUTING_PLAN"),
    ]:
        fpath = dist / fname
        if fpath.exists():
            obj = _load_js_var(fpath)
            obj["revision"] = model["revision"]
            script_data(fpath, varname, obj)

    signoff_cfg = {
        "signoff": prof.get("signoff", {}),
        "metal_rules": prof.get("metal_rules", {}),
        "devices": {
            k: {fk: fv for fk, fv in v.items() if fk in ("abut_pitch_um", "res_margin_um", "seg_sp_um", "size_um", "unit_size_um")}
            for k, v in prof.get("devices", {}).items()
        },
    }
    (dist / "signoff-config.json").write_text(json.dumps(signoff_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    if prof.get("pcell_calibration"):
        (dist / "pcell-calibration.json").write_text(json.dumps(prof["pcell_calibration"], indent=2, ensure_ascii=False), encoding="utf-8")
    cap_dir.mkdir(parents=True, exist_ok=True)
    if h_file.resolve() != (cap_dir / "hierarchy.tsv").resolve():
        shutil.copy2(h_file, cap_dir / "hierarchy.tsv")
    if g_file.resolve() != (cap_dir / "graphics.tsv").resolve():
        shutil.copy2(g_file, cap_dir / "graphics.tsv")
    (cap_dir / "profile.json").write_text(json.dumps(prof, indent=2, ensure_ascii=False), encoding="utf-8")
    (cap_dir / "meta.json").write_text(json.dumps({"lib": lib, "top": top}, indent=2, ensure_ascii=False), encoding="utf-8")

    cal_count = len((prof.get("pcell_calibration") or {}).get("variants", {}))
    out = {
        "workspace": str(work),
        "top": model["top"],
        "revision": model["revision"],
        "calibratedVariants": cal_count,
        "schematicSynced": True,
    }
    print(json.dumps(out, ensure_ascii=False))
    return out


def calibrate_pcells(args):
    work = args.work.resolve()
    dist = work / "dist"
    design = _load_js_var(dist / "design.js")
    prof = profile_at(args.profile) if args.profile else (
        json.loads((work / ".local/capture/profile.json").read_text(encoding="utf-8-sig"))
        if (work / ".local/capture/profile.json").exists() else {}
    )
    if args.from_tsv:
        tsv_text = args.from_tsv.read_text(encoding="utf-8-sig")
    else:
        variants = pcell_calibrate.collect_unique_pcells(design, prof)
        if not variants:
            raise ValueError("No calibratable leaf PCells found in workspace design.js")
        work_lib = args.work_lib or design["top"].split("/")[0]
        remote_dir = PurePosixPath(args.remote_dir)
        if not remote_dir.is_absolute() or ".." in remote_dir.parts:
            raise ValueError("Choose an absolute remote directory on the Virtuoso host")
        remote_tsv = str(remote_dir / f"pcell_cal_{uuid4().hex[:10]}.tsv")
        skill = pcell_calibrate.make_calibration_skill(work_lib, variants, remote_tsv)
        with _open_client(args) as client:
            actual = client.handshake_virtuoso_pid()
            if actual != args.pid:
                raise ValueError(f"Selected CIW PID {actual!r} differs from requested PID {args.pid}")
            res = client.execute_skill(skill, timeout=args.timeout)
            if not res.ok:
                raise RuntimeError("Virtuoso PCell calibration failed: " + str(res.errors))
        if args.mount:
            tsv_text = (args.mount / Path(remote_tsv).name).read_text(encoding="utf-8-sig")
        else:
            if not args.ssh or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", args.ssh):
                raise ValueError("Specify --mount or a valid --ssh host alias to fetch calibration TSV")
            ssh_cmd = ["ssh", "-T", "-o", "BatchMode=yes"]
            if args.ssh_config:
                ssh_cmd.extend(["-F", str(args.ssh_config)])
            proc = subprocess.run([*ssh_cmd, args.ssh, "cat -- " + shlex.quote(remote_tsv)], capture_output=True, text=True, check=True, timeout=60)
            tsv_text = proc.stdout

    cal = pcell_calibrate.parse_calibration_tsv(tsv_text)
    (dist / "pcell-calibration.json").write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.apply:
        rebuild_workspace(work, profile=prof, pcell_cal=cal, hierarchy=args.hierarchy, graphics=args.graphics)
    else:
        print(json.dumps({
            "workspace": str(work),
            "calibrationFile": str(dist / "pcell-calibration.json"),
            "calibratedVariants": len(cal["variants"]),
            "plateBlockages": sum(len(v["internalMetalBlockages"]) for v in cal["variants"].values()),
        }, ensure_ascii=False))


def names(directory):
    if not directory.is_absolute() or ".." in directory.parts:
        raise ValueError("Choose an absolute export directory on the Virtuoso host")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex
    return [directory / (prefix + "_" + stamp + ".tsv") for prefix in ["hierarchy", "schematic"]]


def prepare_replica(args):
    dst_cell = args.dst_cell or oa_workflow.safe_copy_name(args.top, agent_tag=args.agent_tag, version=args.version)
    skill = extract.make_replica_skill(args.lib, args.top, dst_cell, overwrite=args.overwrite)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(skill, encoding="utf-8")
        print(json.dumps({"script": str(args.out.resolve()), "lib": args.lib, "source": args.top, "replica": dst_cell}, ensure_ascii=False))
        return
    with _open_client(args) as client:
        actual = client.handshake_virtuoso_pid()
        if actual != args.pid:
            raise ValueError(f"Selected bridge PID {actual!r} differs from requested PID {args.pid}")
        res = client.execute_skill(skill, timeout=120)
        if not res.ok:
            raise RuntimeError("Virtuoso could not create replica cell: " + str(res.errors))
    print(json.dumps({"lib": args.lib, "source": args.top, "replica": dst_cell, "originalReadOnly": True}, ensure_ascii=False))


def capture(args, profile):
    if args.work.exists():
        raise ValueError("Workspace already exists")
    target_top = args.top
    replica_skill = None
    if args.create_replica:
        target_top = oa_workflow.safe_copy_name(args.top, agent_tag=args.agent_tag, version=args.replica_version)
        replica_skill = extract.make_replica_skill(args.lib, args.top, target_top, overwrite=args.overwrite_replica)
    h, g = names(PurePosixPath(args.remote_dir))
    query = extract.make_query(args.lib, target_top, profile, h, g)
    with _open_client(args) as client:
        actual = client.handshake_virtuoso_pid()
        if actual != args.pid:
            raise ValueError(f"Selected bridge PID {actual!r} differs from requested PID {args.pid}")
        if replica_skill:
            rres = client.execute_skill(replica_skill, timeout=120)
            if not rres.ok:
                raise RuntimeError("Virtuoso could not create working replica: " + str(rres.errors))
        result = client.execute_skill(query, timeout=180)
        if not result.ok:
            raise RuntimeError("Virtuoso could not export the selected TOP: " + str(result.errors))
    if args.mount:
        h, g = [args.mount / f.name for f in [h, g]]
        publish(args.work, h, g, args.lib, target_top, profile)
    else:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", args.ssh):
            raise ValueError("Use a configured OpenSSH host alias")
        cache = args.work.resolve().with_name(args.work.name + "-exports-" + uuid4().hex[:8])
        cache.mkdir(parents=True)
        ssh = ["ssh", "-T", "-o", "BatchMode=yes"]
        if args.ssh_config:
            ssh.extend(["-F", str(args.ssh_config)])
        for f in [h, g]:
            with (cache / f.name).open("xb") as dest:
                subprocess.run([*ssh, args.ssh, "cat -- " + shlex.quote(str(f))], stdout=dest, check=True, timeout=120)
        publish(args.work, cache / h.name, cache / g.name, args.lib, target_top, profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    demo = sub.add_parser("demo", help="create the built-in mixed-signal demo workspace with sample routing")
    demo.add_argument("--work", type=Path, required=True)

    li = sub.add_parser("link-init", help="generate/deploy built-in zero-port CIW mailbox loader (fp_link.il)")
    li.add_argument("--remote-dir", required=True, help="private shared POSIX directory on Virtuoso host (e.g. /home/me/.fp_link)")
    li.add_argument("--out", type=Path, help="optional local file to save fp_link.il")
    li.add_argument("--mount", type=Path, help="optional local mount of --remote-dir")
    li.add_argument("--ssh", help="optional OpenSSH host alias to upload fp_link.il directly")
    li.add_argument("--ssh-config", type=Path, help="optional OpenSSH config file")
    li.add_argument("--poll-sec", default="0.2", help="watcher poll interval in seconds (default 0.2)")

    ls = sub.add_parser("link-status", help="list active built-in CIW mailbox sessions and test live PID handshake")
    ls.add_argument("--mailbox", required=True, help="shared mailbox root directory")
    ls.add_argument("--pid", type=int, help="target CIW PID")
    ls.add_argument("--mailbox-mount", type=Path, help="local mount of --mailbox")
    ls.add_argument("--ssh", help="OpenSSH host alias sharing --mailbox")
    ls.add_argument("--ssh-config", type=Path, help="optional OpenSSH config file")
    ls.add_argument("--timeout", type=float, default=15.0)

    ev = sub.add_parser("eval-skill", help="verify target CIW PID and execute SKILL via built-in mailbox, bridge, or adapter")
    ev.add_argument("--pid", type=int, required=True, help="target CIW PID")
    ev_src = ev.add_mutually_exclusive_group(required=True)
    ev_src.add_argument("--code", help="inline SKILL expression")
    ev_src.add_argument("--file", type=Path, help="local .il file to execute")
    ev.add_argument("--timeout", type=float, default=120.0)
    ev_tr = ev.add_mutually_exclusive_group()
    ev_tr.add_argument("--mailbox", help="built-in zero-port CIW mailbox root directory")
    ev_tr.add_argument("--connection", help="optional virtuoso-bridge-lite profile")
    ev_tr.add_argument("--adapter", help="site-provided Python module:factory")
    ev.add_argument("--mailbox-mount", type=Path, help="local mount of --mailbox")
    ev.add_argument("--ssh", help="OpenSSH host alias sharing --mailbox")
    ev.add_argument("--ssh-config", type=Path, help="optional OpenSSH config file")

    pr = sub.add_parser("prepare-replica", help="create a copy-on-write working replica (<TOP>_<agent>) before editing")
    pr.add_argument("--lib", required=True)
    pr.add_argument("--top", required=True)
    pr.add_argument("--dst-cell", help="explicit replica cell name (defaults to <TOP>_<agent>)")
    pr.add_argument("--agent-tag", default="fp")
    pr.add_argument("--version", type=int, default=1)
    pr.add_argument("--overwrite", action="store_true")
    pr.add_argument("--out", type=Path, help="write SKILL script to file instead of executing online")
    pr.add_argument("--pid", type=int, help="target CIW PID for online execution")
    pr_tr = pr.add_mutually_exclusive_group()
    pr_tr.add_argument("--mailbox", help="built-in zero-port CIW mailbox root directory")
    pr_tr.add_argument("--connection", help="optional virtuoso-bridge-lite profile")
    pr_tr.add_argument("--adapter", help="site-provided Python module:factory")
    pr.add_argument("--mailbox-mount", type=Path, help="local mount of --mailbox")
    pr.add_argument("--ssh", help="OpenSSH host alias sharing --mailbox")
    pr.add_argument("--ssh-config", type=Path, help="optional OpenSSH config file")

    for name in ("capture", "export-script", "import"):
        p = sub.add_parser(name)
        p.add_argument("--lib", required=True)
        p.add_argument("--top", required=True)
        p.add_argument("--profile", type=Path, help="PDK mapping, signoff rulefiles, and metal rules JSON")
        if name != "export-script":
            p.add_argument("--work", type=Path, required=True)
        if name != "import":
            p.add_argument("--remote-dir", required=True, help="existing private output directory in Virtuoso")
        if name == "import":
            p.add_argument("--hierarchy", required=True, type=Path)
            p.add_argument("--graphics", required=True, type=Path)
        if name == "export-script":
            p.add_argument("--out", type=Path, required=True)
        if name == "capture":
            p.add_argument("--pid", required=True, type=int)
            p.add_argument("--create-replica", action="store_true", help="clone TOP to <TOP>_<agent> in same lib first so original stays read-only")
            p.add_argument("--agent-tag", default="fp", help="replica suffix tag when --create-replica is set")
            p.add_argument("--replica-version", type=int, default=1)
            p.add_argument("--overwrite-replica", action="store_true")
            transport = p.add_mutually_exclusive_group()
            transport.add_argument("--mailbox", help="built-in zero-port CIW mailbox root directory (no external bridge needed)")
            transport.add_argument("--connection", help="optional virtuoso-bridge-lite profile")
            transport.add_argument("--adapter", help="site-provided Python module:factory")
            p.add_argument("--mailbox-mount", type=Path, help="optional local mount of --mailbox (when --mount points to export dir)")
            files = p.add_mutually_exclusive_group(required=True)
            files.add_argument("--mount", type=Path, help="local mount of the export directory")
            files.add_argument("--ssh", help="OpenSSH host sharing the remote export directory")
            p.add_argument("--ssh-config", type=Path, help="optional local OpenSSH config for fetching the exports")

    el = sub.add_parser("export-layout-script", help="generate a read-only SKILL layout dump script for reverse-import")
    el.add_argument("--lib", required=True)
    el.add_argument("--cell", required=True)
    el.add_argument("--view", default="layout")
    el.add_argument("--remote-out", required=True)
    el.add_argument("--out", required=True, type=Path)

    ri = sub.add_parser("reverse-import", help="import an OA layout dump into workspace dist/routing-plan.js")
    ri.add_argument("--work", required=True, type=Path)
    ri.add_argument("--dump", required=True, type=Path)
    ri.add_argument("--master", required=True)
    ri.add_argument("--source-cell")
    ri.add_argument("--layer-map", type=Path)
    ri.add_argument("--no-routing", action="store_true")
    ri.add_argument("--moves-out", type=Path)
    ri.add_argument("--apply-placement", action="store_true")
    ri.add_argument("--layer", help="optional target instance path for shared subcell reply moves (e.g. TOP/I4<11>)")

    ve = sub.add_parser("view-export", help="write read-only SKILL to view a finished layout, for loading in your own CIW")
    ve.add_argument("--lib", required=True)
    ve.add_argument("--top", required=True)
    ve.add_argument("--cells", nargs="*", default=[], help="subcells of the same library whose layout to include")
    ve.add_argument("--dir", required=True, type=Path, help="output folder shared with Virtuoso")
    ve.add_argument("--remote-dir", help="the same folder as Virtuoso sees it, if the path differs")
    ve.add_argument("--profile", type=Path)

    vi = sub.add_parser("view-import", help="build a view workspace from a finished view-export folder")
    vi.add_argument("--dir", required=True, type=Path)
    vi.add_argument("--work", required=True, type=Path)
    vi.add_argument("--profile", type=Path)
    vi.add_argument("--layer-map", type=Path)

    ar = sub.add_parser("audit-routing", help="run recursive cross-hierarchy routing & DRC pre-check")
    ar.add_argument("--work", required=True, type=Path)
    ar.add_argument("--rules", type=Path)
    ar.add_argument("--master")

    rn = sub.add_parser("render", help="render a high-resolution module PNG (requires matplotlib)")
    rn.add_argument("--work", required=True, type=Path)
    rn.add_argument("--master", required=True)
    rn.add_argument("--out", required=True, type=Path)
    rn.add_argument("--state", type=Path)
    rn.add_argument("--routing", action="store_true")
    rn.add_argument("--title", default="")

    oa = sub.add_parser("oa-blueprint", help="export copy-on-write OA blueprint with live snapshot truth & abutment calibration")
    oa.add_argument("--work", required=True, type=Path)
    oa.add_argument("--master", required=True)
    oa.add_argument("--out", required=True, type=Path)
    oa.add_argument("--agent-tag", default="ai")
    oa.add_argument("--version", type=int, default=1)
    oa.add_argument("--no-independent-review", action="store_true")
    oa.add_argument("--state", type=Path)
    oa.add_argument("--snapshot", type=Path, help="live browser snapshot JSON (takes priority over workspace state)")
    oa.add_argument("--profile", type=Path, help="optional PDK profile JSON with signoff rulefiles & pitch calibration")

    rb = sub.add_parser("rebuild-profile", help="rebuild design.js + schematic-data.js + plan revisions after profile or calibration changes")
    rb.add_argument("--work", required=True, type=Path)
    rb.add_argument("--profile", type=Path)
    rb.add_argument("--hierarchy", type=Path, help="optional override if workspace predates capture cache")
    rb.add_argument("--graphics", type=Path, help="optional override if workspace predates capture cache")

    cp = sub.add_parser("calibrate-pcells", help="probe real PDK PCell bBox, terminals & internal metal plate blockages (1:1 web/OA sync)")
    cp.add_argument("--work", required=True, type=Path)
    cp.add_argument("--profile", type=Path)
    cp.add_argument("--out", type=Path, help="optional extra path to save pcell-calibration.json")
    cp.add_argument("--apply", action="store_true", help="immediately rebuild workspace dist/ with 1:1 calibrated PCell sizes")
    cp.add_argument("--hierarchy", type=Path)
    cp.add_argument("--graphics", type=Path)
    cp.add_argument("--from-tsv", type=Path, help="parse a pre-exported calibration TSV offline")
    cp.add_argument("--work-lib", help="scratch library for temporary PCell probe (defaults to top library)")
    cp.add_argument("--remote-dir", help="remote POSIX directory for temporary TSV output")
    cp.add_argument("--pid", type=int, help="target CIW PID")
    cp.add_argument("--timeout", type=float, default=120.0)
    cp_tr = cp.add_mutually_exclusive_group()
    cp_tr.add_argument("--mailbox", help="built-in zero-port CIW mailbox root directory")
    cp_tr.add_argument("--connection", help="optional virtuoso-bridge-lite profile")
    cp_tr.add_argument("--adapter", help="site-provided Python module:factory")
    cp.add_argument("--mailbox-mount", type=Path)
    cp.add_argument("--mount", type=Path)
    cp.add_argument("--ssh")
    cp.add_argument("--ssh-config", type=Path)

    sp = sub.add_parser("signoff-prep", help="generate portable Calibre SVRF decks and POSIX runner script")
    sp.add_argument("--out-dir", required=True, type=Path)
    sp.add_argument("--cell", required=True)
    sp.add_argument("--lib")
    sp.add_argument("--gds", required=True)
    sp.add_argument("--cdl")
    sp.add_argument("--work", type=Path)
    sp.add_argument("--profile", type=Path)
    sp.add_argument("--stages", default="drc,antenna,lvs")
    sp.add_argument("--threads", type=int, default=1)
    sp.add_argument("--max-threads", type=int)
    sp.add_argument("--scheduler", choices=("local", "bsub", "slurm"), default="local")
    sp.add_argument("--remote-dir")
    sp.add_argument("--queue")
    sp.add_argument("--drc-rules")
    sp.add_argument("--antenna-rules")
    sp.add_argument("--lvs-rules")
    sp.add_argument("--pex-rules")

    sr = sub.add_parser("signoff-parse", help="parse Calibre DRC/Antenna/LVS/ERC/PEX reports into structured JSON")
    sr.add_argument("--dir", type=Path)
    sr.add_argument("--drc", type=Path)
    sr.add_argument("--antenna", type=Path)
    sr.add_argument("--lvs", type=Path)
    sr.add_argument("--erc", type=Path)
    sr.add_argument("--pex", type=Path)
    sr.add_argument("--out", type=Path)
    sr.add_argument("--strict", action="store_true")

    pp = sub.add_parser("pvs-prep", help="prepare a Cadence PVS DRC/LVS run from a working run's control files")
    for name in ("lib", "cell", "old-cell", "run-dir", "cds-dir", "setup", "drc-rules", "lvs-rules", "layer-map", "tech-lib"):
        pp.add_argument("--" + name, required=True)
    pp.add_argument("--out-dir", type=Path, help="where to write the files (default: --run-dir)")
    for name in ("drc-control", "lvs-control", "si-env"):
        pp.add_argument("--" + name, required=True, type=Path)
    pp.add_argument("--old-dir", action="append", default=[], help="run folder of the old run, repeatable")
    pp.add_argument("--power", action="append", default=[], help="supply net, repeatable; without it ERC skips checks")
    pp.add_argument("--ground", action="append", default=[], help="ground net, repeatable")

    pr = sub.add_parser("pvs-parse", help="summarize PVS DRC and LVS reports as JSON")
    pr.add_argument("--drc", type=Path, help="DRC summary (.sum)")
    pr.add_argument("--lvs", type=Path, help="LVS comparison report (.rep.cls)")
    pr.add_argument("--ignore", action="append", default=[], help="reminder rule that is not an error, repeatable")
    pr.add_argument("--strict", action="store_true")

    args = parser.parse_args()
    if args.mode == "pvs-prep":
        print(json.dumps(pvs_signoff.prepare(
            args.lib, args.cell, args.old_cell, args.out_dir or args.run_dir, args.run_dir, args.cds_dir, args.setup,
            args.drc_rules, args.lvs_rules, args.drc_control, args.lvs_control, args.si_env, args.layer_map,
            args.tech_lib, args.old_dir, args.power, args.ground), indent=2))
        return
    if args.mode == "pvs-parse":
        res = pvs_signoff.parse(args.drc, args.lvs, args.ignore)
        print(json.dumps(res, indent=2))
        if args.strict and not res["overallPass"]:
            sys.exit(1)
        return
    if args.mode == "demo":
        demo_dir = PLUGIN / "examples/demo"
        rt_json = demo_dir / "routing-plan.json"
        rt_seed = json.loads(rt_json.read_text(encoding="utf-8-sig")) if rt_json.exists() else None
        return publish(args.work, demo_dir / "hierarchy.tsv", demo_dir / "graphics.tsv", "demo", "receiver", profile_at(demo_dir / "profile.json"), routing_seed=rt_seed)
    if args.mode == "link-init":
        info = fp_link.deploy_ciw_skill(
            args.remote_dir,
            out=args.out,
            mount=args.mount,
            ssh=args.ssh,
            ssh_config=args.ssh_config,
            poll_sec=args.poll_sec,
        )
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return
    if args.mode == "link-status":
        with fp_link.MailboxClient(
            args.mailbox,
            pid=args.pid,
            mount=args.mailbox_mount,
            ssh=args.ssh,
            ssh_config=args.ssh_config,
            timeout=args.timeout,
        ) as client:
            sessions = client.list_sessions()
            out = {"mailbox": args.mailbox, "sessions": sessions, "live": None}
            if args.pid is not None or len(sessions) == 1:
                try:
                    actual = client.handshake_virtuoso_pid(timeout=args.timeout)
                    out["live"] = {"ok": True, "pid": actual, "matched": (args.pid is None or actual == args.pid)}
                except Exception as exc:
                    out["live"] = {"ok": False, "error": str(exc)}
            print(json.dumps(out, ensure_ascii=False, indent=2))
            if out["live"] is not None and not out["live"].get("ok"):
                sys.exit(1)
        return
    if args.mode == "eval-skill":
        code = args.code if args.code is not None else args.file.read_text(encoding="utf-8-sig")
        with _open_client(args) as client:
            actual = client.handshake_virtuoso_pid()
            if actual != args.pid:
                raise ValueError(f"Selected CIW PID {actual!r} differs from requested PID {args.pid}")
            res = client.execute_skill(code, timeout=args.timeout)
        out = {
            "ok": bool(res.ok),
            "pid": actual,
            "output": getattr(res, "output", ""),
            "errors": list(getattr(res, "errors", []) or []),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        if not out["ok"]:
            sys.exit(1)
        return
    if args.mode == "prepare-replica":
        return prepare_replica(args)
    if args.mode == "export-layout-script":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(reverse_import.make_layout_dump_skill(args.lib, args.cell, args.remote_out, args.view), encoding="utf-8")
        print(json.dumps({"skill": str(args.out.resolve()), "remoteOut": args.remote_out}))
        return
    if args.mode == "reverse-import":
        lmap = json.loads(args.layer_map.read_text(encoding="utf-8-sig")) if args.layer_map else None
        res = reverse_import.import_dump_to_workspace(
            args.work, args.dump, args.master,
            source_cell=args.source_cell,
            layer_map=lmap,
            include_routing=not args.no_routing,
            moves_out=args.moves_out,
            apply_placement=args.apply_placement,
            target_layer=args.layer,
        )
        print(json.dumps(res, ensure_ascii=False))
        return
    if args.mode == "audit-routing":
        cmd = ["node", str(SCRIPTS / "check_routing.js"), str(args.work)]
        if args.rules:
            cmd.extend(["--rules", str(args.rules)])
        if args.master:
            cmd.extend(["--master", args.master])
        proc = subprocess.run(cmd)
        sys.exit(proc.returncode)
    if args.mode == "render":
        rep = render_layout.render_module(args.work, args.master, args.out, state_path=args.state, title_suffix=args.title, show_routing=args.routing)
        print(json.dumps({"out": str(args.out.resolve()), "bbox": rep["bbox"], "overlaps": rep["overlaps"]}))
        return
    if args.mode == "oa-blueprint":
        bp = oa_workflow.export_oa_blueprint(
            args.work,
            args.master,
            args.out,
            agent_tag=args.agent_tag,
            version=args.version,
            independent_review=not args.no_independent_review,
            state_path=args.state,
            snapshot_path=args.snapshot,
            profile_path=args.profile,
        )
        print(json.dumps({
            "out": str(args.out.resolve()),
            "coordinateSource": bp["coordinateSource"],
            "target": bp["copyOnWriteTarget"],
            "mosAbuttedGroups": len(bp["abutment"]["mosGroups"]),
            "resistorAbuttedGroups": len(bp["abutment"]["resistorGroups"]),
            "missingSignoffRules": bp["missingSignoffRules"],
            "independentReview": bp["independentReview"]["enabled"],
        }, ensure_ascii=False))
        return
    if args.mode == "rebuild-profile":
        prof = profile_at(args.profile) if args.profile else None
        rebuild_workspace(args.work, profile=prof, hierarchy=args.hierarchy, graphics=args.graphics)
        return
    if args.mode == "calibrate-pcells":
        calibrate_pcells(args)
        return
    if args.mode == "signoff-prep":
        overrides = {
            "drc_rules": args.drc_rules,
            "antenna_rules": args.antenna_rules,
            "lvs_rules": args.lvs_rules,
            "pex_rules": args.pex_rules,
            "max_threads": args.max_threads,
        }
        mf = calibre_signoff.generate_signoff_bundle(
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
        print(json.dumps(mf, indent=2, ensure_ascii=False))
        return
    if args.mode == "signoff-parse":
        res = calibre_signoff.parse_signoff_results(
            run_dir=args.dir,
            drc=args.drc,
            antenna=args.antenna,
            lvs=args.lvs,
            erc=args.erc,
            pex=args.pex,
        )
        text = json.dumps(res, indent=2, ensure_ascii=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text + "\n", encoding="utf-8")
        print(text)
        if args.strict and not res["overallPass"]:
            sys.exit(1)
        return

    profile = profile_at(args.profile)
    if args.mode == "view-export":
        print(json.dumps(finished_view.write_export(args.lib, args.top, args.cells, args.dir, args.remote_dir, profile), indent=2))
        return
    if args.mode == "view-import":
        if args.work.exists():
            sys.exit(f"{args.work} already exists; choose a new workspace folder")
        lmap = json.loads(args.layer_map.read_text(encoding="utf-8-sig")) if args.layer_map else None
        res = finished_view.import_view(args.dir, args.work, profile, lmap, publish)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if any("failed" in c for c in res["cells"].values()):
            sys.exit(1)
        return
    if args.mode == "import":
        return publish(args.work, args.hierarchy, args.graphics, args.lib, args.top, profile)
    if args.mode == "export-script":
        h, g = names(PurePosixPath(args.remote_dir))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(extract.make_query(args.lib, args.top, profile, h, g), encoding="utf-8")
        print(json.dumps({"script": str(args.out.resolve()), "hierarchy": str(h), "graphics": str(g)}))
        return
    capture(args, profile)


if __name__ == "__main__":
    main()
