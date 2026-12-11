"""Create a portable browser workspace from a live Virtuoso session or two OA exports."""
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
import schematic_export

PLUGIN = Path(__file__).resolve().parents[1]


def script_data(path, name, value):
    path.write_text("globalThis."+name+" = "+json.dumps(value,ensure_ascii=False,separators=(",",":"))+";\n",encoding="utf-8")


def profile_at(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path else {}


def publish(work, hierarchy, graphics, lib, top, profile):
    work=work.resolve()
    if work.exists():raise ValueError(f"Choose a new workspace directory. Already exists: {work}")
    model=build_model.build(hierarchy,lib,top,profile)
    sha=hashlib.sha256()
    for content in [hierarchy.read_bytes(),graphics.read_bytes(),json.dumps(profile,sort_keys=True).encode()]:
        sha.update(len(content).to_bytes(8,"big"));sha.update(content)
    model["revision"]=sha.hexdigest()[:24]
    stage=work.with_name("."+work.name+"-"+uuid4().hex)
    stage.mkdir(parents=True)
    try:
        dist=stage/"dist"
        shutil.copytree(PLUGIN/"web",dist)
        schematic_export.build(model,graphics,dist)
        script_data(dist/"design.js","FLOORPLAN_DATA",model)
        script_data(dist/"initial-plan.js","INITIAL_FLOORPLAN",dict(revision=model["revision"],masters={}))
        script_data(dist/"reviewed-placement.js","REVIEWED_PLACEMENT",dict(revision=model["revision"],edition="1",positions={},notes={}))
        stage.rename(work)
    finally:
        if stage.exists():shutil.rmtree(stage)
    unknown=sorted({i["master"] for cell in model["cells"].values() for i in cell["items"] if i.get("kind")=="unknown"})
    print(json.dumps(dict(workspace=str(work),top=model["top"],masters=len(model["cells"]),uncalibrated=unknown),ensure_ascii=False))


def names(directory):
    if not directory.is_absolute() or ".." in directory.parts:
        raise ValueError("Choose an absolute export directory on the Virtuoso host")
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+uuid4().hex
    return [directory/(prefix+"_"+stamp+".tsv") for prefix in ["hierarchy","schematic"]]


def capture(args,profile):
    if args.work.exists():raise ValueError("Workspace already exists")
    h,g=names(PurePosixPath(args.remote_dir))
    query=extract.make_query(args.lib,args.top,profile,h,g)
    if args.adapter:
        module,sep,name=args.adapter.partition(":")
        if not sep:raise ValueError("Expected module:factory for the local adapter")
        client=getattr(importlib.import_module(module),name)()
    else:
        from virtuoso_bridge import VirtuosoClient
        client=VirtuosoClient.from_env(profile=args.connection,log_to_ciw=False)
    with client:
        actual=client.handshake_virtuoso_pid()
        if actual!=args.pid:raise ValueError(f"Selected bridge PID {actual!r} differs from requested PID {args.pid}")
        result=client.execute_skill(query,timeout=180)
        if not result.ok:raise RuntimeError("Virtuoso could not export the selected TOP: "+str(result.errors))
    if args.mount:
        h,g=[args.mount/f.name for f in [h,g]]
        publish(args.work,h,g,args.lib,args.top,profile)
    else:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*",args.ssh):
            raise ValueError("Use a configured OpenSSH host alias")
        cache=args.work.resolve().with_name(args.work.name+"-exports-"+uuid4().hex[:8])
        cache.mkdir(parents=True)
        ssh=["ssh","-T","-o","BatchMode=yes"]
        if args.ssh_config:ssh.extend(["-F",str(args.ssh_config)])
        for f in [h,g]:
            with (cache/f.name).open("xb") as dest:
                subprocess.run([*ssh,args.ssh,"cat -- "+shlex.quote(str(f))],stdout=dest,check=True,timeout=120)
        publish(args.work,cache/h.name,cache/g.name,args.lib,args.top,profile)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    demo=sub.add_parser("demo");demo.add_argument("--work",type=Path,required=True)
    for name in ("capture","export-script","import"):
        p=sub.add_parser(name)
        p.add_argument("--lib",required=True);p.add_argument("--top",required=True)
        p.add_argument("--profile",type=Path,help="PDK mapping JSON")
        if name!="export-script":p.add_argument("--work",type=Path,required=True)
        if name!="import":p.add_argument("--remote-dir",required=True,help="existing private output directory in Virtuoso")
        if name=="import":
            p.add_argument("--hierarchy",required=True,type=Path);p.add_argument("--graphics",required=True,type=Path)
        if name=="export-script":p.add_argument("--out",type=Path,required=True)
        if name=="capture":
            p.add_argument("--pid",required=True,type=int)
            transport=p.add_mutually_exclusive_group()
            transport.add_argument("--connection",help="configured virtuoso-bridge-lite profile")
            transport.add_argument("--adapter",help="site-provided Python module:factory")
            files=p.add_mutually_exclusive_group(required=True)
            files.add_argument("--mount",type=Path,help="local mount of the export directory")
            files.add_argument("--ssh",help="OpenSSH host sharing the remote export directory")
            p.add_argument("--ssh-config",type=Path,help="optional local OpenSSH config for fetching the exports")
    args=parser.parse_args()
    if args.mode=="demo":
        demo=PLUGIN/"examples/demo"
        return publish(args.work,demo/"hierarchy.tsv",demo/"graphics.tsv","demo","receiver",profile_at(demo/"profile.json"))
    profile=profile_at(args.profile)
    if args.mode=="import":return publish(args.work,args.hierarchy,args.graphics,args.lib,args.top,profile)
    if args.mode=="capture":return capture(args,profile)
    h,g=names(PurePosixPath(args.remote_dir))
    with args.out.open("x",encoding="utf-8") as f:f.write(extract.make_query(args.lib,args.top,profile,h,g))
    print(json.dumps(dict(script=str(args.out),hierarchy=str(h),graphics=str(g)),ensure_ascii=False))


if __name__=="__main__":
    try:main()
    except (ValueError, OSError, RuntimeError, ImportError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
