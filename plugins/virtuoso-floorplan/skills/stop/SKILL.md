---
name: stop
description: Disconnect this Claude Code session from a Silica workbench.
disable-model-invocation: true
argument-hint: "[workspace-dir]"
---

Stop handling the workspace `$ARGUMENTS`, or the one bound in this session if that is empty.

1. Stop the background `wait` task that this session started.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bridge.py" --work WORK --chat-id "${CLAUDE_SESSION_ID}" release` (use `python` where `python3` is unavailable).
3. Leave the web page running so the user can keep placing by hand, and say so.
