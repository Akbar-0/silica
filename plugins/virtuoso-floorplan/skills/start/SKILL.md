---
name: start
description: Connect this Claude Code session to a Silica workbench and handle its button clicks.
disable-model-invocation: true
argument-hint: "[workspace-dir] [port]"
---

Bind this session to a workspace. Arguments: `$ARGUMENTS`. They can give a workspace and a port. If no workspace is given, use the only directory under `./workspaces/`, and ask if there are several.

First load the `silica:virtuoso-floorplan` skill. Its rules govern every request, above all the hard rule against writing to the Virtuoso OA `layout` early.

Use `python3`, or `python` where `python3` is unavailable (common on Windows). Requires Python 3.10+ and Node.js.

1. Check `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK status`. If the web page is not running, start `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK serve --open` as a background task, adding `--port PORT` if the user gave one, and give the user the address. `status` shows the last port used, not whether the page is running, so request the address to find out.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK --chat-id "${CLAUDE_SESSION_ID}" --agent-name Claude bind`. If another chat owns the workspace, stop and tell the user; do not take it over without their agreement.
3. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK --chat-id "${CLAUDE_SESSION_ID}" wait --until-request` as a background task, and tell the user the buttons are live.
4. When it returns a request, handle it as the floorplan skill describes, answer with `reply` using the same `--chat-id`, then start the wait again.
5. Claude Code asks the user before any Silica command that can write to Virtuoso. Never try to avoid that prompt.
6. Continue until the user runs `/silica:stop` or asks to stop.
