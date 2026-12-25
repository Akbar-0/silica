---
name: demo
description: Build and open the offline Silica demo workbench. No Cadence needed.
disable-model-invocation: true
argument-hint: "[workspace-dir]"
---

Set up the offline demo. Workspace: `$ARGUMENTS`, or `./workspaces/demo` if that is empty. Never create a workspace inside the plugin directory, because plugin updates replace it.

Use `python3`, or `python` where `python3` is unavailable (common on Windows). Requires Python 3.10+ and Node.js.

1. If the workspace does not exist yet, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/floorplan.py" demo --work WORK`. If it exists, reuse it so saved placements are kept.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/floorplan.py" audit-routing --work WORK` and summarize the result honestly, including any violations it lists. The command can exit non-zero when it finds violations; that is a result, not a crash.
3. Start `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK serve --open` as a background task. Omit `--open` on a machine without a display. Give the user the `http://127.0.0.1:PORT/` address it prints.
4. Tell the user to run `/silica:start WORK` when they want the workbench buttons to reach this session.
