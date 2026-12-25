---
name: start
description: Connect this Claude Code session to a Silica workbench and handle its button clicks.
disable-model-invocation: true
argument-hint: "[workspace-dir]"
---

Bind this session to the workspace `$ARGUMENTS`. If that is empty, use the only directory under `./workspaces/`, and ask if there are several.

First load the `silica:virtuoso-floorplan` skill. Its rules govern every request, above all the hard rule against writing to the Virtuoso OA `layout` early.

Use `python3`, or `python` where `python3` is unavailable (common on Windows). Requires Python 3.10+ and Node.js.

1. Check `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK status`. If the web page is not running, start `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK serve --open` as a background task and give the user the address.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK --chat-id "${CLAUDE_SESSION_ID}" --agent-name Claude bind`. If another chat owns the workspace, stop and tell the user; do not take it over without their agreement.
3. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK --chat-id "${CLAUDE_SESSION_ID}" wait --until-request` as a background task, and tell the user the buttons are live.
4. When it returns a request, handle it as the floorplan skill describes, answer with `reply` using the same `--chat-id`, then start the wait again.
5. Continue until the user runs `/silica:stop` or asks to stop.
