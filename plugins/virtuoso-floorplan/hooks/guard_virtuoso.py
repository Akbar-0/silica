"""PreToolUse hook: ask the user before a Silica command that can write to Virtuoso.

Kept compatible with Python 3.6, because the hook runs with whatever python3 is
on PATH when Claude Code starts (RHEL 8 ships 3.6). It covers Silica's own routes
into Virtuoso. It is a confirmation step, not a sandbox.
"""
import json
import os
import re
import shlex
import sys

MAX_SCRIPT = 300000
SCRIPTS_DIR = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
READERS = {"grep", "egrep", "rg", "cat", "head", "tail", "less", "wc", "ls"}


def _has(text, option):
    return re.search(r"(?<![\w-])" + re.escape(option) + r"(?![\w-])", text) is not None


def _tail(text, start):
    """Arguments of one command: up to the next unquoted separator."""
    quote = None
    i = start
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c in ";|&\n":
            break
        i += 1
    return text[start:i]


def find_write(text):
    """Return a short reason if the text contains a route that can change Virtuoso data."""
    text = re.sub(r"\\\r?\n", " ", text)
    for m in re.finditer(r"(?<![\w-])(eval-skill|prepare-replica|calibrate-pcells|capture)(?![\w-])", text):
        name, args = m.group(1), _tail(text, m.end())
        if _has(args, "--help") or _has(args, "-h"):
            continue
        if name == "eval-skill":
            return "run SKILL code in your live Virtuoso session (eval-skill)"
        if name == "prepare-replica" and not _has(args, "--out"):
            return "create a replica cell in your Virtuoso library (prepare-replica)"
        if name == "calibrate-pcells" and not _has(args, "--from-tsv"):
            return "write and then delete a temporary cell in your Virtuoso library (calibrate-pcells)"
        if name == "capture" and re.search(r"(?<![\w-])--cr[a-z-]*", args):
            return "create a replica cell in your Virtuoso library (capture --create-replica)"
    if re.search(r"fp_link\.py[\"']?\s+exec(?![\w-])", text):
        return "run SKILL code in your live Virtuoso session (fp_link exec)"
    if re.search(r"\bexecute_skill\b|\bMailboxClient\b|\bimport\s+fp_link\b|\bfrom\s+fp_link\b", text):
        return "send SKILL code to your live Virtuoso session from a script"
    if "fp_ciw_" in text:
        return "touch the mailbox folder that feeds SKILL code to Virtuoso"
    return None


def _tokens(command):
    try:
        return shlex.split(command, posix=os.name != "nt")
    except ValueError:
        return command.split()


def check_command(command, cwd):
    tokens = _tokens(command)
    first = os.path.basename(tokens[0]) if tokens else ""
    if first in READERS and not re.search(r"[;&|`>\n]|\$\(", command):
        return None
    reason = find_write(command)
    if reason:
        return reason
    # One level into scripts that the command mentions, such as `bash run.sh`.
    for token in tokens:
        token = token.strip("'\"")
        if not re.search(r"\.(sh|bash|csh|py|js|cjs|mjs|ps1|il|ils)$", token):
            continue
        path = os.path.realpath(os.path.join(cwd or ".", os.path.expanduser(token)))
        if path.startswith(SCRIPTS_DIR + os.sep):
            continue
        try:
            if os.path.getsize(path) > MAX_SCRIPT:
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                reason = find_write(f.read())
        except (OSError, ValueError):
            continue
        if reason:
            return reason + ", through " + os.path.basename(path)
    return None


def decide(event):
    tool = event.get("tool_name")
    data = event.get("tool_input") or {}
    if tool in ("Write", "Edit"):
        if "fp_ciw_" not in str(data.get("file_path") or ""):
            return None
        reason = "write into the mailbox folder that feeds SKILL code to Virtuoso"
    else:
        reason = check_command(str(data.get("command") or ""), event.get("cwd"))
    if not reason:
        return None
    if event.get("permission_mode") == "bypassPermissions":
        return "deny", ("Silica blocked this because it would " + reason + ", and permission prompts are off. "
                        "Ask the user to leave bypass-permissions mode, then try again.")
    return "ask", "Silica: this would " + reason + ". Approve only if you asked for it and the library and cell are right."


def main():
    try:
        result = decide(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as e:  # An unreadable event must not pass silently.
        result = ("ask", "Silica could not check this command for Virtuoso writes (" + type(e).__name__ + "). Review it yourself.")
    if result:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": result[0],
            "permissionDecisionReason": result[1],
        }}))


if __name__ == "__main__":
    main()
