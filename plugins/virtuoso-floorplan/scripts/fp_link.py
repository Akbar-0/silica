"""Zero-dependency, zero-port, zero-scheduler-slot Virtuoso CIW link via private NFS mailbox.

Clean-room implementation built solely on public Cadence SKILL APIs:
  - ipcGetPid()        : verify live CIW process identity
  - ipcBeginProcess()  : run a tiny POSIX /bin/sh watcher on the CIW event loop
  - errsetstring()     : safely evaluate SKILL expressions and return results/errors

Supports local/mounted filesystems (--mount) and plain OpenSSH (--ssh) without
opening TCP ports, SSH tunnels, or extra LSF/Slurm compute slots.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
import time
from uuid import uuid4


REQ_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SSH_HOST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@-]*$")


@dataclass
class SkillResult:
    ok: bool
    output: str = ""
    errors: list[str] = field(default_factory=list)
    pid: int | None = None
    elapsed_ms: float = 0.0

    @property
    def value(self) -> str:
        return self.output

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "pid": self.pid,
            "output": self.output,
            "errors": list(self.errors),
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


def _skill_literal(value: str) -> str:
    if not isinstance(value, str) or not value or any(ord(c) < 32 for c in value):
        raise ValueError("Expected a nonempty single-line string for SKILL literal")
    body = "".join(
        "\\" + c if c in '"\\' else c if ord(c) < 127 else "".join("\\%03o" % b for b in c.encode("utf-8"))
        for c in value
    )
    return '"' + body + '"'


def _validate_remote_dir(remote_dir: str) -> PurePosixPath:
    p = PurePosixPath(remote_dir)
    if not p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Mailbox root must be an absolute POSIX path without '..': {remote_dir!r}")
    if any(ch in remote_dir for ch in ("'", '"', "`", "$", "\n", "\r", ";")):
        raise ValueError(f"Mailbox root contains unsupported shell characters: {remote_dir!r}")
    return p


def _find_ssh_exe() -> str:
    found = shutil.which("ssh")
    if found:
        return found
    win_ssh = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh.exe"
    if win_ssh.exists():
        return str(win_ssh)
    return "ssh"


def _ssh_base(host: str, ssh_config: str | Path | None = None) -> list[str]:
    if not SSH_HOST_RE.fullmatch(host):
        raise ValueError(f"Invalid OpenSSH host alias: {host!r}")
    cmd = [_find_ssh_exe(), "-T", "-o", "BatchMode=yes"]
    if ssh_config:
        cmd.extend(["-F", str(ssh_config)])
    cmd.append(host)
    return cmd


def generate_ciw_skill(remote_dir: str, auto_start: bool = True, poll_sec: str = "0.2") -> str:
    """Generate the self-contained SKILL loader (fp_link.il) to run inside Virtuoso CIW."""
    root = str(_validate_remote_dir(remote_dir))
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", str(poll_sec)):
        raise ValueError(f"Invalid poll_sec: {poll_sec!r}")
    lit_root = _skill_literal(root)
    lit_poll = _skill_literal(str(poll_sec))
    lines = [
        ";;; fp_link.il - Zero-port, zero-slot Virtuoso Floorplan CIW mailbox agent",
        ";;; Load once in your dedicated Virtuoso CIW: load(\"" + root + "/fp_link.il\")",
        "",
        "unless(boundp('fpLinkCid) fpLinkCid = nil)",
        "unless(boundp('fpLinkSessDir) fpLinkSessDir = nil)",
        "unless(boundp('fpLinkBuf) fpLinkBuf = \"\")",
        "unless(boundp('fpLinkVerbose) fpLinkVerbose = nil)",
        "",
        "procedure(fpLinkValidId(reqId)",
        "  and(stringp(reqId) strlen(reqId) >= 8 strlen(reqId) <= 64",
        "      !index(reqId \"/\") !index(reqId \"\\\\\") !index(reqId \"..\") !index(reqId \" \")))",
        "",
        "procedure(fpLinkReadFile(path)",
        "  let((fp ln lines)",
        "    fp = infile(path)",
        "    when(fp",
        "      while(gets(ln fp)",
        "        lines = cons(ln lines))",
        "      close(fp)",
        "      buildString(reverse(lines) \"\"))))",
        "",
        "procedure(fpLinkWriteResp(sessDir reqId okFlag valObj errObj)",
        "  let((tmpPath dstPath fp pid)",
        "    pid = ipcGetPid()",
        "    tmpPath = sprintf(nil \"%s/outbox/%s.tmp\" sessDir reqId)",
        "    dstPath = sprintf(nil \"%s/outbox/%s.res\" sessDir reqId)",
        "    fp = outfile(tmpPath)",
        "    when(fp",
        "      fprintf(fp \"FP_LINK_V1\\n\")",
        "      fprintf(fp \"OK %d\\n\" if(okFlag 1 0))",
        "      fprintf(fp \"PID %d\\n\" pid)",
        "      fprintf(fp \"VAL_BEGIN %s\\n\" reqId)",
        "      when(okFlag fprintf(fp \"%L\\n\" valObj))",
        "      fprintf(fp \"VAL_END %s\\n\" reqId)",
        "      fprintf(fp \"ERR_BEGIN %s\\n\" reqId)",
        "      unless(okFlag fprintf(fp \"%L\\n\" errObj))",
        "      fprintf(fp \"ERR_END %s\\n\" reqId)",
        "      close(fp)",
        "      renameFile(tmpPath dstPath))))",
        "",
        "procedure(fpLinkHandleReq(sessDir reqId)",
        "  let((runPath code wrapped res okFlag valObj errObj)",
        "    when(fpLinkValidId(reqId)",
        "      runPath = sprintf(nil \"%s/inbox/%s.run\" sessDir reqId)",
        "      code = fpLinkReadFile(runPath)",
        "      when(isFile(runPath) deleteFile(runPath))",
        "      if(!stringp(code) then",
        "        fpLinkWriteResp(sessDir reqId nil nil \"Missing request payload\")",
        "      else",
        "        wrapped = strcat(\"progn(\\n\" code \"\\n)\")",
        "        res = errsetstring(wrapped t)",
        "        if(res then",
        "          okFlag = t",
        "          valObj = car(res)",
        "          errObj = nil",
        "        else",
        "          okFlag = nil",
        "          valObj = nil",
        "          errObj = errset.errset)",
        "        fpLinkWriteResp(sessDir reqId okFlag valObj errObj)",
        "        when(fpLinkVerbose",
        "          printf(\"[fp-link] handled %s ok=%L\\n\" reqId okFlag))))))",
        "",
        "procedure(fpLinkOnData(cid data)",
        "  let((pos line reqId)",
        "    when(stringp(data)",
        "      fpLinkBuf = strcat(fpLinkBuf data)",
        "      while(pos = nindex(fpLinkBuf \"\\n\")",
        "        line = if(pos > 1 then substring(fpLinkBuf 1 pos - 1) else \"\")",
        "        fpLinkBuf = if(pos < strlen(fpLinkBuf) then substring(fpLinkBuf pos + 1) else \"\")",
        "        when(and(strlen(line) > 0 equal(substring(line strlen(line) 1) \"\\r\"))",
        "          line = substring(line 1 strlen(line) - 1))",
        "        when(and(strlen(line) > 4 strncmp(line \"REQ \" 4) == 0)",
        "          reqId = substring(line 5)",
        "          fpLinkHandleReq(fpLinkSessDir reqId))))))",
        "",
        "procedure(fpLinkOnErr(cid data)",
        "  when(and(fpLinkVerbose stringp(data))",
        "    printf(\"[fp-link][stderr] %s\" data)))",
        "",
        "procedure(fpLinkOnExit(cid status)",
        "  when(equal(cid fpLinkCid)",
        "    fpLinkCid = nil)",
        "  when(fpLinkVerbose",
        "    printf(\"[fp-link] watcher exited (status=%L)\\n\" status)))",
        "",
        "procedure(fpLinkStop()",
        "  let((sessFile)",
        "    when(fpLinkCid",
        "      errset(ipcKillProcess(fpLinkCid) nil)",
        "      fpLinkCid = nil)",
        "    fpLinkBuf = \"\"",
        "    when(stringp(fpLinkSessDir)",
        "      sessFile = sprintf(nil \"%s/session.json\" fpLinkSessDir)",
        "      when(isFile(sessFile) deleteFile(sessFile)))",
        "    printf(\"[fp-link] Stopped (PID=%d)\\n\" ipcGetPid())",
        "    t))",
        "",
        "procedure(fpLinkStart(@optional (rootDir " + lit_root + ") (pollSec " + lit_poll + "))",
        "  let((pid sessDir watcherPath fp setupCmd host cwd sessTmp sessDst)",
        "    when(fpLinkCid fpLinkStop())",
        "    pid = ipcGetPid()",
        "    sessDir = sprintf(nil \"%s/fp_ciw_%d\" rootDir pid)",
        "    fpLinkSessDir = sessDir",
        "    fpLinkBuf = \"\"",
        "    setupCmd = sprintf(nil \"mkdir -p '%s/inbox' '%s/outbox' && chmod 700 '%s' '%s' '%s/inbox' '%s/outbox'\" sessDir sessDir rootDir sessDir sessDir sessDir)",
        "    sh(setupCmd)",
        "    watcherPath = sprintf(nil \"%s/watcher.sh\" sessDir)",
        "    fp = outfile(watcherPath)",
        "    unless(fp error(\"[fp-link] Cannot write watcher script: %s\" watcherPath))",
        "    fprintf(fp \"#!/bin/sh\\n\")",
        "    fprintf(fp \"SESS=\\\"$1\\\"\\n\")",
        "    fprintf(fp \"VPID=\\\"$2\\\"\\n\")",
        "    fprintf(fp \"INBOX=\\\"$SESS/inbox\\\"\\n\")",
        "    fprintf(fp \"DELAY=\\\"%s\\\"\\n\" pollSec)",
        "    fprintf(fp \"sleep \\\"$DELAY\\\" 2>/dev/null || DELAY=\\\"1\\\"\\n\")",
        "    fprintf(fp \"while [ -d \\\"$INBOX\\\" ]; do\\n\")",
        "    fprintf(fp \"  kill -0 \\\"$VPID\\\" 2>/dev/null || exit 0\\n\")",
        "    fprintf(fp \"  ls \\\"$INBOX\\\" >/dev/null 2>&1\\n\")",
        "    fprintf(fp \"  for f in \\\"$INBOX\\\"/*.req; do\\n\")",
        "    fprintf(fp \"    [ -f \\\"$f\\\" ] || continue\\n\")",
        "    fprintf(fp \"    base=\\\"${f##*/}\\\"\\n\")",
        "    fprintf(fp \"    id=\\\"${base%%.req}\\\"\\n\")",
        "    fprintf(fp \"    case \\\"$id\\\" in *[!A-Za-z0-9_-]*|\\\"\\\") continue ;; esac\\n\")",
        "    fprintf(fp \"    if mv \\\"$f\\\" \\\"$INBOX/$id.run\\\" 2>/dev/null; then\\n\")",
        "    fprintf(fp \"      printf 'REQ %%s\\\\n' \\\"$id\\\"\\n\")",
        "    fprintf(fp \"    fi\\n\")",
        "    fprintf(fp \"  done\\n\")",
        "    fprintf(fp \"  sleep \\\"$DELAY\\\"\\n\")",
        "    fprintf(fp \"done\\n\")",
        "    close(fp)",
        "    sh(sprintf(nil \"chmod 700 '%s'\" watcherPath))",
        "    host = or(getShellEnvVar(\"HOSTNAME\") getShellEnvVar(\"HOST\") \"unknown\")",
        "    cwd = or(getWorkingDir() \"\")",
        "    sessTmp = sprintf(nil \"%s/session.json.tmp\" sessDir)",
        "    sessDst = sprintf(nil \"%s/session.json\" sessDir)",
        "    fp = outfile(sessTmp)",
        "    when(fp",
        "      fprintf(fp \"{\\\"protocol\\\":\\\"fp-mailbox-v1\\\",\\\"pid\\\":%d,\\\"host\\\":%L,\\\"cwd\\\":%L,\\\"dir\\\":%L}\\n\" pid host cwd sessDir)",
        "      close(fp)",
        "      renameFile(sessTmp sessDst))",
        "    fpLinkCid = ipcBeginProcess(sprintf(nil \"/bin/sh '%s' '%s' '%d'\" watcherPath sessDir pid) \"\" 'fpLinkOnData 'fpLinkOnErr 'fpLinkOnExit)",
        "    printf(\"[fp-link] Ready: PID=%d host=%s dir=%s\\n\" pid host sessDir)",
        "    list(\"FP_LINK_READY\" pid host sessDir)))",
        "",
    ]
    if auto_start:
        lines.append(f"fpLinkStart({lit_root} {lit_poll})")
        lines.append("")
    return "\n".join(lines)


def parse_response(text: str, req_id: str) -> SkillResult:
    """Parse sentinel-delimited response file written by fpLinkWriteResp."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "FP_LINK_V1":
        return SkillResult(ok=False, errors=[f"Malformed fp-link response header: {lines[:2]!r}"])
    ok = False
    pid = None
    val_begin = f"VAL_BEGIN {req_id}"
    val_end = f"VAL_END {req_id}"
    err_begin = f"ERR_BEGIN {req_id}"
    err_end = f"ERR_END {req_id}"
    val_lines: list[str] = []
    err_lines: list[str] = []
    mode = None
    for line in lines[1:]:
        if mode is None:
            if line.startswith("OK "):
                ok = line[3:].strip() == "1"
            elif line.startswith("PID "):
                try:
                    pid = int(line[4:].strip())
                except ValueError:
                    pid = None
            elif line == val_begin:
                mode = "val"
            elif line == err_begin:
                mode = "err"
        elif mode == "val":
            if line == val_end:
                mode = None
            else:
                val_lines.append(line)
        elif mode == "err":
            if line == err_end:
                mode = None
            else:
                err_lines.append(line)
    output = "\n".join(val_lines).strip()
    err_text = "\n".join(err_lines).strip()
    errors = [err_text] if (not ok and err_text) else ([] if ok else ["Unknown SKILL execution error"])
    return SkillResult(ok=ok, output=output, errors=errors, pid=pid)


def _remote_session_dir(mailbox_dir: str, pid: int) -> PurePosixPath:
    root = _validate_remote_dir(mailbox_dir)
    if root.name == f"fp_ciw_{pid}":
        return root
    return root / f"fp_ciw_{pid}"


def _local_session_dir(mount: Path, pid: int) -> Path:
    if mount.name == f"fp_ciw_{pid}":
        return mount
    return mount / f"fp_ciw_{pid}"


class MailboxClient:
    """Client for the built-in zero-port NFS mailbox CIW agent.

    Compatible with Virtuoso Floorplan's client contract:
      - context manager (__enter__ / __exit__)
      - handshake_virtuoso_pid() -> int
      - execute_skill(code, timeout=...) -> SkillResult
    """

    def __init__(
        self,
        mailbox_dir: str | Path,
        pid: int | None = None,
        mount: str | Path | None = None,
        ssh: str | None = None,
        ssh_config: str | Path | None = None,
        timeout: float = 120.0,
        poll_interval: float = 0.15,
    ):
        self.mailbox_dir = str(mailbox_dir)
        self.pid = int(pid) if pid is not None else None
        self.mount = Path(mount) if mount is not None else None
        self.ssh = ssh
        self.ssh_config = Path(ssh_config) if ssh_config is not None else None
        self.timeout = float(timeout)
        self.poll_interval = max(0.05, float(poll_interval))
        if self.mount is None and not self.ssh:
            # Local filesystem direct mode (Linux/macOS or mounted Windows path)
            self.mount = Path(self.mailbox_dir)
        if self.ssh:
            _validate_remote_dir(self.mailbox_dir)

    def __enter__(self) -> "MailboxClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        return None

    def list_sessions(self) -> list[dict]:
        """Discover registered fp_ciw_<pid>/session.json descriptors."""
        sessions: list[dict] = []
        if self.mount is not None and not self.ssh:
            base = self.mount
            if not base.exists():
                return []
            candidates = [base / "session.json"] if (base / "session.json").exists() else sorted(base.glob("fp_ciw_*/session.json"))
            for p in candidates:
                try:
                    sessions.append(json.loads(p.read_text(encoding="utf-8")))
                except Exception:
                    continue
            return sessions

        root = str(_validate_remote_dir(self.mailbox_dir))
        script = (
            f"ROOT={shlex.quote(root)}\n"
            "for f in \"$ROOT\"/session.json \"$ROOT\"/fp_ciw_*/session.json; do\n"
            "  [ -f \"$f\" ] && cat \"$f\"\n"
            "done\n"
        )
        proc = subprocess.run(
            [*_ssh_base(self.ssh, self.ssh_config), "/bin/sh", "-s"],
            input=script.encode("utf-8"),
            capture_output=True,
            timeout=30,
        )
        stdout = proc.stdout.decode("utf-8", errors="replace")
        stderr = proc.stderr.decode("utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"SSH session discovery failed: {stderr.strip()}")
        for line in stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                sessions.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return sessions

    def _resolve_pid(self) -> int:
        if self.pid is not None:
            return self.pid
        sessions = self.list_sessions()
        if len(sessions) == 1 and isinstance(sessions[0].get("pid"), int):
            self.pid = int(sessions[0]["pid"])
            return self.pid
        if not sessions:
            raise RuntimeError(
                f"No active fp-link CIW sessions found in {self.mailbox_dir!r}. "
                "Load fp_link.il inside your dedicated Virtuoso CIW first."
            )
        pids = [s.get("pid") for s in sessions]
        raise ValueError(f"Multiple fp-link CIW sessions found ({pids}); specify --pid explicitly.")

    def _execute_local(self, sess_dir: Path, req_id: str, code: str, timeout: float) -> SkillResult:
        inbox = sess_dir / "inbox"
        outbox = sess_dir / "outbox"
        if not inbox.is_dir() or not outbox.is_dir():
            raise RuntimeError(f"Mailbox session directory not ready: {sess_dir}")
        tmp_req = inbox / f"{req_id}.tmp"
        final_req = inbox / f"{req_id}.req"
        res_file = outbox / f"{req_id}.res"
        tmp_req.write_text(code, encoding="utf-8")
        os.replace(tmp_req, final_req)
        t0 = time.monotonic()
        deadline = t0 + timeout
        while time.monotonic() < deadline:
            if res_file.exists():
                raw = res_file.read_text(encoding="utf-8", errors="replace")
                try:
                    res_file.unlink()
                except OSError:
                    pass
                parsed = parse_response(raw, req_id)
                parsed.elapsed_ms = (time.monotonic() - t0) * 1000.0
                return parsed
            time.sleep(self.poll_interval)
        for stale in (final_req, inbox / f"{req_id}.run"):
            try:
                stale.unlink()
            except OSError:
                pass
        return SkillResult(
            ok=False,
            errors=[f"Timed out after {timeout:.1f}s waiting for CIW mailbox response ({sess_dir})"],
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
        )

    def _execute_ssh(self, sess_dir: PurePosixPath, req_id: str, code: str, timeout: float) -> SkillResult:
        """Single-SSH round-trip via /bin/sh -s (immune to csh/tcsh login shells)."""
        t0 = time.monotonic()
        max_ticks = max(1, int(timeout / self.poll_interval))
        eof_marker = f"__FP_SKILL_EOF_{uuid4().hex}__"
        body = code if code.endswith("\n") else code + "\n"
        remote_script = (
            f"SESS={shlex.quote(str(sess_dir))}\n"
            f"ID={shlex.quote(req_id)}\n"
            f"POLL={self.poll_interval:.3f}\n"
            f"MAX={max_ticks}\n"
            "if [ ! -d \"$SESS/inbox\" ] || [ ! -d \"$SESS/outbox\" ]; then\n"
            "  echo \"ERR_NO_SESSION:$SESS\" >&2\n"
            "  exit 2\n"
            "fi\n"
            f"cat <<'{eof_marker}' > \"$SESS/inbox/$ID.tmp\"\n"
            f"{body}"
            f"{eof_marker}\n"
            "mv \"$SESS/inbox/$ID.tmp\" \"$SESS/inbox/$ID.req\"\n"
            "sleep \"$POLL\" 2>/dev/null || POLL=1\n"
            "i=0\n"
            "while [ \"$i\" -lt \"$MAX\" ]; do\n"
            "  ls \"$SESS/outbox\" >/dev/null 2>&1\n"
            "  if [ -f \"$SESS/outbox/$ID.res\" ]; then\n"
            "    cat \"$SESS/outbox/$ID.res\"\n"
            "    rm -f \"$SESS/outbox/$ID.res\"\n"
            "    exit 0\n"
            "  fi\n"
            "  sleep \"$POLL\"\n"
            "  i=$((i + 1))\n"
            "done\n"
            "rm -f \"$SESS/inbox/$ID.req\" \"$SESS/inbox/$ID.run\"\n"
            "echo \"ERR_TIMEOUT\" >&2\n"
            "exit 3\n"
        )
        try:
            proc = subprocess.run(
                [*_ssh_base(self.ssh, self.ssh_config), "/bin/sh", "-s"],
                input=remote_script.encode("utf-8"),
                capture_output=True,
                timeout=timeout + 20.0,
            )
        except subprocess.TimeoutExpired:
            return SkillResult(
                ok=False,
                errors=[f"SSH mailbox call timed out after {timeout:.1f}s"],
                elapsed_ms=(time.monotonic() - t0) * 1000.0,
            )
        elapsed = (time.monotonic() - t0) * 1000.0
        stdout = proc.stdout.decode("utf-8", errors="replace")
        stderr = proc.stderr.decode("utf-8", errors="replace")
        if proc.returncode == 0:
            parsed = parse_response(stdout, req_id)
            parsed.elapsed_ms = elapsed
            return parsed
        if proc.returncode == 2:
            return SkillResult(ok=False, errors=[f"CIW mailbox session not found: {sess_dir}"], elapsed_ms=elapsed)
        if proc.returncode == 3:
            return SkillResult(
                ok=False,
                errors=[f"Timed out after {timeout:.1f}s waiting for Virtuoso CIW (PID={self.pid}) to answer"],
                elapsed_ms=elapsed,
            )
        return SkillResult(
            ok=False,
            errors=[f"SSH mailbox transport error (rc={proc.returncode}): {stderr.strip()}"],
            elapsed_ms=elapsed,
        )

    def execute_skill(self, code: str, timeout: float | None = None) -> SkillResult:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("SKILL payload must be a nonempty string")
        code = code.replace("\r\n", "\n").replace("\r", "\n")
        pid = self._resolve_pid()
        req_id = "req_" + uuid4().hex[:16]
        if not REQ_ID_RE.fullmatch(req_id):
            raise ValueError("Invalid generated req_id")
        eff_timeout = float(timeout) if timeout is not None else self.timeout
        if self.mount is not None and not self.ssh:
            return self._execute_local(_local_session_dir(self.mount, pid), req_id, code, eff_timeout)
        return self._execute_ssh(_remote_session_dir(self.mailbox_dir, pid), req_id, code, eff_timeout)

    def handshake_virtuoso_pid(self, timeout: float = 15.0) -> int:
        res = self.execute_skill("ipcGetPid()", timeout=timeout)
        if not res.ok:
            raise RuntimeError("CIW mailbox handshake failed: " + "; ".join(res.errors))
        try:
            actual = int(res.output.strip())
        except ValueError as exc:
            raise RuntimeError(f"Unexpected ipcGetPid() output: {res.output!r}") from exc
        if res.pid is not None and res.pid != actual:
            raise RuntimeError(f"PID mismatch between header ({res.pid}) and ipcGetPid() ({actual})")
        return actual

    def stop(self, timeout: float = 15.0) -> SkillResult:
        return self.execute_skill("fpLinkStop()", timeout=timeout)


def deploy_ciw_skill(
    remote_dir: str,
    out: Path | None = None,
    mount: Path | None = None,
    ssh: str | None = None,
    ssh_config: Path | None = None,
    poll_sec: str = "0.2",
) -> dict:
    """Generate fp_link.il and optionally write/upload it to the target mailbox directory."""
    root = _validate_remote_dir(remote_dir)
    skill_text = generate_ciw_skill(str(root), auto_start=True, poll_sec=poll_sec)
    remote_script = str(root / "fp_link.il")
    deployed = False
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(skill_text, encoding="utf-8", newline="\n")
    if mount is not None and not ssh:
        mount.mkdir(parents=True, exist_ok=True)
        target = mount / "fp_link.il"
        target.write_text(skill_text, encoding="utf-8", newline="\n")
        deployed = True
    elif ssh:
        eof_marker = f"__FP_INIT_EOF_{uuid4().hex}__"
        body = skill_text if skill_text.endswith("\n") else skill_text + "\n"
        upload_sh = (
            f"ROOT={shlex.quote(str(root))}\n"
            "mkdir -p \"$ROOT\" && chmod 700 \"$ROOT\"\n"
            f"cat <<'{eof_marker}' > \"$ROOT/fp_link.il.tmp\"\n"
            f"{body}"
            f"{eof_marker}\n"
            "chmod 600 \"$ROOT/fp_link.il.tmp\" && mv \"$ROOT/fp_link.il.tmp\" \"$ROOT/fp_link.il\"\n"
        )
        proc = subprocess.run(
            [*_ssh_base(ssh, ssh_config), "/bin/sh", "-s"],
            input=upload_sh.encode("utf-8"),
            capture_output=True,
            timeout=30,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"Failed to upload fp_link.il via SSH: {stderr.strip()}")
        deployed = True
    return {
        "remote_dir": str(root),
        "remote_script": remote_script,
        "local_script": str(out.resolve()) if out else None,
        "deployed": deployed,
        "ciw_load_command": f'load("{remote_script}")',
    }


def _add_transport_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mailbox", required=True, help="shared remote/local mailbox root directory (e.g. /home/me/.fp_link)")
    parser.add_argument("--mount", type=Path, help="local mount path of --mailbox (no SSH needed)")
    parser.add_argument("--ssh", help="OpenSSH host alias sharing the remote mailbox filesystem")
    parser.add_argument("--ssh-config", type=Path, help="optional local OpenSSH config file")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Built-in zero-port, zero-slot Virtuoso CIW mailbox link.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="generate (and optionally deploy) fp_link.il for Virtuoso CIW")
    p_init.add_argument("--remote-dir", required=True, help="private shared POSIX directory on the Virtuoso host (e.g. /home/me/.fp_link)")
    p_init.add_argument("--out", type=Path, help="optional local path to save fp_link.il")
    p_init.add_argument("--mount", type=Path, help="optional local mount path to write fp_link.il directly")
    p_init.add_argument("--ssh", help="optional OpenSSH host alias to upload fp_link.il directly")
    p_init.add_argument("--ssh-config", type=Path, help="optional OpenSSH config file")
    p_init.add_argument("--poll-sec", default="0.2", help="watcher poll interval in seconds (default 0.2)")

    p_stat = sub.add_parser("status", help="discover active CIW mailbox sessions and test live PID handshake")
    _add_transport_args(p_stat)
    p_stat.add_argument("--pid", type=int, help="target CIW PID to handshake")
    p_stat.add_argument("--timeout", type=float, default=15.0)

    p_exec = sub.add_parser("exec", help="execute a SKILL expression or script file via the CIW mailbox")
    _add_transport_args(p_exec)
    p_exec.add_argument("--pid", type=int, required=True, help="target CIW PID")
    src = p_exec.add_mutually_exclusive_group(required=True)
    src.add_argument("--code", help="inline SKILL expression to execute")
    src.add_argument("--file", type=Path, help="path to a local .il file to execute")
    p_exec.add_argument("--timeout", type=float, default=120.0)

    p_stop = sub.add_parser("stop", help="stop the remote CIW mailbox watcher")
    _add_transport_args(p_stop)
    p_stop.add_argument("--pid", type=int, required=True, help="target CIW PID")

    args = parser.parse_args(argv)
    if args.cmd == "init":
        info = deploy_ciw_skill(
            args.remote_dir,
            out=args.out,
            mount=args.mount,
            ssh=args.ssh,
            ssh_config=args.ssh_config,
            poll_sec=args.poll_sec,
        )
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    client = MailboxClient(
        args.mailbox,
        pid=getattr(args, "pid", None),
        mount=args.mount,
        ssh=args.ssh,
        ssh_config=args.ssh_config,
        timeout=getattr(args, "timeout", 120.0),
    )
    if args.cmd == "status":
        sessions = client.list_sessions()
        out = {"mailbox": args.mailbox, "sessions": sessions, "live": None}
        if args.pid is not None or len(sessions) == 1:
            t0 = time.monotonic()
            try:
                actual = client.handshake_virtuoso_pid(timeout=args.timeout)
                out["live"] = {
                    "ok": True,
                    "pid": actual,
                    "matched": (args.pid is None or actual == args.pid),
                    "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 1),
                }
            except Exception as exc:
                out["live"] = {"ok": False, "error": str(exc)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if (out["live"] is None or out["live"].get("ok")) else 1

    if args.cmd == "exec":
        code = args.code if args.code is not None else args.file.read_text(encoding="utf-8")
        res = client.execute_skill(code, timeout=args.timeout)
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
        return 0 if res.ok else 1

    if args.cmd == "stop":
        res = client.stop()
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
        return 0 if res.ok else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
