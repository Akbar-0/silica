"""Create and operate a portable Virtuoso Floorplan v1.0.0 workspace:
capture/import schematics, reverse-import OA layouts, audit routing/DRC, render PNGs, and build OA blueprints.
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
import extract
import oa_workflow
import render_layout
import reverse_import
import schematic_export

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent


def script_data(path, name, value):
    path.write_text("globalThis." + name + " = " + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


def profile_at(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path else {}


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
        stage.rename(work)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    unknown = sorted({i["master"] for cell in model["cells"].values() for i in cell["items"] if i.get("kind") == "unknown"})
    print(json.dumps(dict(workspace=str(work), top=model["top"], masters=len(model["cells"]), uncalibrated=unknown), ensure_ascii=False))


def names(directory):
    if not directory.is_absolute() or ".." in directory.parts:
        raise ValueError("Choose an absolute export directory on the Virtuoso host")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex
    return [directory / (prefix + "_" + stamp + ".tsv") for prefix in ["hierarchy", "schematic"]]


def capture(args, profile):
    if args.work.exists():
        raise ValueError("Workspace already exists")
    h, g = names(PurePosixPath(args.remote_dir))
    query = extract.make_query(args.lib, args.top, profile, h, g)
    if args.adapter:
        module, sep, name = args.adapter.partition(":")
        if not sep:
            raise ValueError("Expected module:factory for the local adapter")
        client = getattr(importlib.import_module(module), name)()
    else:
        from virtuoso_bridge import VirtuosoClient
        client = VirtuosoClient.from_env(profile=args.connection, log_to_ciw=False)
    with client:
        actual = client.handshake_virtuoso_pid()
        if actual != args.pid:
            raise ValueError(f"Selected bridge PID {actual!r} differs from requested PID {args.pid}")
        result = client.execute_skill(query, timeout=180)
        if not result.ok:
            raise RuntimeError("Virtuoso could not export the selected TOP: " + str(result.errors))
    if args.mount:
        h, g = [args.mount / f.name for f in [h, g]]
        publish(args.work, h, g, args.lib, args.top, profile)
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
        publish(args.work, cache / h.name, cache / g.name, args.lib, args.top, profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    demo = sub.add_parser("demo", help="create the built-in mixed-signal demo workspace with sample routing")
    demo.add_argument("--work", type=Path, required=True)

    for name in ("capture", "export-script", "import"):
        p = sub.add_parser(name)
        p.add_argument("--lib", required=True)
        p.add_argument("--top", required=True)
        p.add_argument("--profile", type=Path, help="PDK mapping JSON")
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
            transport = p.add_mutually_exclusive_group()
            transport.add_argument("--connection", help="configured virtuoso-bridge-lite profile")
            transport.add_argument("--adapter", help="site-provided Python module:factory")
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

    oa = sub.add_parser("oa-blueprint", help="export copy-on-write OA layout blueprint, signoff checklist, and review packet")
    oa.add_argument("--work", required=True, type=Path)
    oa.add_argument("--master", required=True)
    oa.add_argument("--out", required=True, type=Path)
    oa.add_argument("--agent-tag", default="ai")
    oa.add_argument("--version", type=int, default=1)
    oa.add_argument("--no-independent-review", action="store_true")
    oa.add_argument("--state", type=Path)

    args = parser.parse_args()
    if args.mode == "demo":
        demo_dir = PLUGIN / "examples/demo"
        rt_json = demo_dir / "routing-plan.json"
        rt_seed = json.loads(rt_json.read_text(encoding="utf-8-sig")) if rt_json.exists() else None
        return publish(args.work, demo_dir / "hierarchy.tsv", demo_dir / "graphics.tsv", "demo", "receiver", profile_at(demo_dir / "profile.json"), routing_seed=rt_seed)
    if args.mode == "export-layout-script":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(reverse_import.make_layout_dump_skill(args.lib, args.cell, args.remote_out, args.view), encoding="utf-8")
        print(json.dumps({"skill": str(args.out.resolve()), "remoteOut": args.remote_out}))
        return
    if args.mode == "reverse-import":
        lmap = json.loads(args.layer_map.read_text(encoding="utf-8-sig")) if args.layer_map else None
        res = reverse_import.import_dump_to_workspace(args.work, args.dump, args.master, source_cell=args.source_cell, layer_map=lmap, include_routing=not args.no_routing)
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
        bp = oa_workflow.export_oa_blueprint(args.work, args.master, args.out, agent_tag=args.agent_tag, version=args.version, independent_review=not args.no_independent_review, state_path=args.state)
        print(json.dumps({"out": str(args.out.resolve()), "target": bp["copyOnWriteTarget"], "independentReview": bp["independentReview"]["enabled"]}, ensure_ascii=False))
        return

    profile = profile_at(args.profile)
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
