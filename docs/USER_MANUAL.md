# Virtuoso Floorplan `v1.4.1` User Manual

This manual is written for **analog / mixed-signal IC designers and research group members**, walking step-by-step through what to do in your **AI chat window** and in the **browser floorplanning workbench**.

---

## End-to-End Workflow Overview

```text
[Setup]    Launch a dedicated Virtuoso session, paste one-line load(".../.fp_link/fp_link.il")
           in its CIW (note the printed PID, prepare your DRC/LVS rulefile paths)
    ↓
[Step 1 · Chat]    Tell your AI: connection details / PID / library / TOP cell / DRC & LVS rulefiles
                   → AI confirms original cells are read-only, clones controlled replica <TOP>_<agent>,
                     calibrates 1:1 PCell sizes, captures schematics, and opens the local web workbench
    ↓
[Step 2 · Chat]    Start queue listener (Claude Code: run /silica:start; Codex: say "start floorplan";
                   Antigravity can listen automatically in background)
    ↓
[Step 3 · Browser] Drag/rotate/mirror blocks + cross-probe schematic + type intent in the unified box
                   and trigger any of the four buttons (same replica & port throughout):
    ├─ Auto Floorplan              → AI audits symmetry/centroid/overlaps & returns coordinates;
    │                                adds any requested dummies directly to the replica schematic
    ├─ Auto Routing                → AI plans guard rings & multi-layer metals + local recursive pre-DRC
    │                                → hot-reloads routing overlay in browser
    ├─ Reverse Import              → AI read-only extracts existing OA layout geometries → overlays 1:1
    └─ Generate Virtuoso Layout    → AI uses live browser snapshot as coordinate ground truth + native
                                     abutment/pitch calibration → writes replica OA & runs Calibre signoff
         └─ If "Independent Dual-Agent Review" is checked:
            Round-1 pre-OA web audit + Round-2 post-OA & raw Calibre report audit
    ↓
[Step 4 · Chat]    Say "stop floorplan" → AI releases the queue listener
                   (browser workbench stays open for offline browsing and manual edits)
```

> **Four Core Safety & Engineering Principles**:
> 1. **No Premature Virtuoso OA Sync**: During `Auto Floorplan`, `Auto Routing`, `Reverse Import`, and interactive layout planning, all iterations happen strictly inside the local web workbench—the agent must **never** prematurely write or roughly place devices in Virtuoso OA `layout` until you explicitly click **Generate Virtuoso Layout**.
> 2. **Controlled Replica from Step 1 (Originals Strictly Read-Only)**: Never edit user-created cells directly; clone `<TOP>_<agent>` in the same library upfront so dummy additions, schematic edits, and OA write-back stay on one clean replica without switching ports.
> 3. **Specify DRC / LVS / Antenna / PEX Rulefiles Early**: Saved once in `profile.json` and `dist/signoff-config.json` for both local pre-DRC checks and automated Calibre signoff.
> 4. **Editable Agent General Rules**: Click **Agent Rules** in the header anytime to view, customize, or reset the general rules (saved to `<work>/agent-rules.en.md`) automatically attached to every request.

---

## 0. Prerequisites

### 0.1 Local Environment
- **Host machine**: Python 3.10+, Node.js 18+, and a modern browser (Chrome / Edge). Optional: `matplotlib` if you want headless high-resolution PNG review exports.
- **AI Agent Host** (pick any):
  - **Claude Code (primary)**: run these inside Claude Code:
    ```text
    /plugin marketplace add Akbar-0/silica
    /plugin install silica@silica
    ```
  - **Codex**: run from the repository root:
    ```sh
    codex plugin marketplace add .
    codex plugin add virtuoso-floorplan@analog-layout-tools
    ```
  - **Antigravity (Gemini) / other CLI agents**: load [SKILL.md](../plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md) in your project to access all scripts and the collaboration queue.

### 0.2 Connect to a Dedicated Virtuoso Instance in One Line (Built-in `fp_link`)
To let your agent read schematics, reverse-import existing layouts, or write back controlled OA replicas, use the built-in zero-port, zero-scheduler-slot mailbox link:

1. **Launch a dedicated Virtuoso session for AI collaboration** (keep it strictly separate from your personal interactive Virtuoso window to prevent accidental edits or `.cdslck` conflicts).
2. **Generate and deploy `fp_link.il`** (in your local terminal or via your AI agent):
   ```sh
   python scripts/floorplan.py link-init --remote-dir /home/<user>/.fp_link --ssh <your-eda-host>
   ```
   *(If the remote directory is locally mounted, replace `--ssh` with `--mount <local-path>`, or pass `--out fp_link.il` to copy it manually.)*
3. **Load it once inside the dedicated Virtuoso CIW**:
   ```lisp
   load("/home/<user>/.fp_link/fp_link.il")
   ```
   The CIW immediately prints:
   ```text
   [fp-link] Ready: PID=12345 host=nodeX dir=/home/<user>/.fp_link/fp_ciw_12345
   ```
   Note the `PID` (e.g., `12345`). Every command verifies `ipcGetPid()` before execution, ensuring it can never touch the wrong Virtuoso window—using **0 TCP ports** and **0 extra LSF/Slurm slots**. Type `fpLinkStop()` in the CIW to stop listening.
4. **Prepare a writable export directory** on the server (e.g., `/project/me/fp_exports`, or reuse `/home/<user>/.fp_link`) for temporary read-only TSV/dump exports.

> **Alternative modes**:
> - **Already using `virtuoso-bridge-lite` or a custom cluster adapter?** `--connection <profile>` and `--adapter <module:factory>` remain fully supported (see [GUIDE.md](../plugins/virtuoso-floorplan/GUIDE.md)).
> - **Fully offline mode**: run `floorplan.py export-script` to generate a read-only SKILL file, load it manually in CIW, import the TSVs locally with `floorplan.py import`, or explore the built-in `demo`.

---

## 1. Step 1: Connect Virtuoso & Launch the Workbench from Chat

Start a chat session and provide your **connection info, CIW PID, library, TOP cell, and signoff rulefiles**. You can copy and customize this template:

### Template A: Online Connection via Built-in `fp_link` (Recommended)
> Please use the `virtuoso-floorplan` plugin:
> - Connection: built-in mailbox `--mailbox /home/me/.fp_link`, SSH host `eda-login` (or local mount `Z:\me\.fp_link`)
> - Dedicated CIW PID: `12345` (`load("/home/me/.fp_link/fp_link.il")` is already running in CIW)
> - Target schematic: `my_work_lib / my_top_cell / schematic` (keep the original strictly read-only; create a controlled replica `my_top_cell_fp` in the same library)
> - Signoff rulefiles (optional, strongly recommended upfront):
>   - DRC rulefile: `/pdk/calibre/drc.rules`
>   - Antenna rulefile: `/pdk/calibre/ant.rules`
>   - LVS rulefile: `/pdk/calibre/lvs.rules`
>   - PEX rulefile: `/pdk/calibre/xrc.rules`
> - Remote export directory: `/project/me/fp_exports` (or reuse `eda-login`)
> - Local workspace path: `./workspaces/my_top`
>
> Please verify the PID, clone the controlled replica, capture the schematic hierarchy, run 1:1 PCell calibration, save signoff rules to `profile.json`, and open the browser workbench.

### Template B: Resume an Existing Workspace on Another Day / Chat
> Please resume the existing workspace `./workspaces/my_top`, check the top-level revision, and start the local server if it isn't running.

### What the Agent Does Automatically
1. Verifies live CIW handshake (`ipcGetPid() == 12345`);
2. Clones controlled replica `<TOP>_<agent>` in the same library (`0 .cdslck`), keeping originals untouched, and traverses its schematic hierarchy read-only;
3. Runs `calibrate-pcells --apply` in a temporary scratch cell (auto-purged and deleted afterward) to lock 1:1 PDK device dimensions, terminal metal layers, and MIM cap plate blockages, and persists signoff rules to `dist/signoff-config.json`;
4. Starts the local HTTP workbench server and opens it in your browser.

---

## 2. Step 2: Start the Queue Listener

Once the browser opens, inspect the hierarchy tree and schematic cross-probing or drag blocks freely. **Before clicking the four AI collaboration buttons on the top right**, make sure your chat is listening:

> In **Claude Code**, run **`/silica:start ./workspaces/my_top`**.  
> In **Codex**, say **"start floorplan"**.  
> In **Antigravity**, background listening can start automatically when the workbench launches, or say *"bind `./workspaces/my_top` and start listening"*.

Every button click in the browser is queued in SQLite and automatically picked up by your active chat session.

> **Tip**:
> - You can freely drag, zoom, and switch hierarchy levels while the agent is waiting;
> - If a button stays on **"Queued · Waiting for active chat"**, simply tell your chat *"resume listening to the floorplan queue"*—queued requests are persisted and never lost.

---

## 3. Step 3: Workbench Controls & Four Collaborative Actions

### 3.1 Interactive Canvas & Schematic Controls

| Action | Behavior |
|---|---|
| Click tree / double-click subcell / double-click arrayed symbol in Schematic | Drill down into a subcell; double-clicking an arrayed subcell symbol (e.g. `A<8:0>`) in Schematic opens a member picker showing each bit's path, parent nets, and shared usage count |
| `Ctrl+E` / top breadcrumbs | Return up one hierarchy level (Virtuoso-style shortcut) |
| Drag block / `Ctrl`+click or box-select / repeated click on stacked blocks | Move single block or group (hold `Alt` to disable snapping); hold `Ctrl`+left-drag to draw a marquee box and batch-select intersecting blocks (`Ctrl+Shift`+drag appends to selection, `Esc` cancels); repeated clicks on stacked blocks cycle selection deterministically |
| `R` / `Shift+R` / `Ctrl+R` / `U` | Rotate 90° CW / flip horizontal (MY) / flip vertical (MX) / undo last placement edit (suppressed while typing or when modals are open) |
| `L` / toolbar **Lock** | Hard-lock or unlock selected blocks (gold padlock badge; blocks manual drag/rotate, sends `snapshot.locked` to the AI, and hard-rejects any AI move attempt in the workbench) |
| `K` / `Shift+K` / toolbar **Ruler** | Toggle Virtuoso-style interactive ruler (orthogonal horizontal/vertical by default; auto-snaps to block & metal wire outer edges; hold `Shift` for free-angle diagonal, `Alt` to disable snapping, `Shift+K` to clear all rulers) |
| Click schematic symbol / wire | Bidirectionally highlight all corresponding fingers, array units, or connected devices on the layout |
| Toolbar **Show Routing** | Toggle Guard Rings (with body-tie lines), multi-layer metals, vias, and ports |
| Bottom-right layer legend (`M1`, `M2`, `Via`…) | Toggle individual metal/via/guard-ring layers on and off |
| Click any wire / guard ring / port | Cross-probe the full net across layout and schematic (with bus expansion) |

> **Shared Master Sync**: If a subcell is instantiated multiple times at the top level (e.g., `I19` and `I20` sharing `Chopper_NMOS`), editing inside either instance updates **all instances of that master** immediately, while moving/mirroring `I19` at the parent level only moves `I19`.

---

### 3.2 Four Collaborative Buttons (Sharing the Top Instruction Box)

Select the target hierarchy level, enter your specific intent in the top-right instruction box (**Guidance / Requirements**), and click one of the four actions:

#### 1. `Auto Floorplan`
- **When to use**: Refine an initial placement, enforce symmetry/common-centroid matching, insert/place flanking dummies, or eliminate overlaps while respecting your manual anchors.
- **Example prompts**:
  - `Keep my M1/M2 interdigitated core fixed, place matching dummies symmetrically on both sides, and resolve all overlaps.`
  - `Arrange standard cells into 4 rows along dataflow with alternating mirrored power rails and clock buffers in the center.`
- **What happens**: The agent reads per-finger coordinates, manual moves, match candidates, dummy roles, and cross-hierarchy collision leaves, then applies zero-overlap coordinates (reversible anytime with **Undo** or hotkey `U`).

#### 2. `Auto Routing`
- **When to use**: Once placement looks right, plan guard rings, shielding, matched differential routes, clock spacing, and multi-layer interconnects in the browser before entering Virtuoso.
- **Example prompts**:
  - `Add N+/P+ guard rings tied to bulk; route differential VIP/VIN length-matched on M3 with an M2 GND shield underneath; keep clock spacing >= 2 um.`
- **What happens**: The agent generates guard rings, wires, vias, and ports, runs the local recursive cross-hierarchy pre-DRC checker (`check_routing.js`—checking min width, same-layer shorts/spacing, via spacing, cap plate shorts, opens, and floating drops), and hot-reloads the routing overlay at 0 violations.

#### 3. `Reverse Import` (Toggle: `☑ Include guard rings & routing`)
- **When to use**: Import existing silicon-proven or pre-drawn OA subcells/top layouts into the workbench at 1:1 scale so you can reuse IP blocks or iterate on an existing layout.
- **Toggle options**:
  - **Checked (default)**: Extracts 1:1 device placements, `rect`, `path`, `pathSeg`, orthogonal `polygon` (exact scanline decomposition), named `via`, `port`, and 4-bar `M1_NACTIVE`/`M1_PACTIVE` guard rings;
  - **Unchecked**: Imports port locations only without dense internal metal overlay.
- **Example prompts**:
  - `Reverse-import from read-only library old_ip_lib / Vout_Buffer_v1 / layout into the current module.`
  - `Reverse-import the layout view this module already has in the work library.`
- **What happens**: The agent exports the layout geometry read-only, converts it to workbench coordinates in `routing-plan.js`, and hot-reloads the page.

#### 4. `Generate Virtuoso Layout` (Toggle: `☑ Independent dual-agent review`)
- **When to use**: Write your verified browser floorplan and routing back to a real Cadence Virtuoso OA `layout` and run Calibre signoff.
- **Safety guarantee**: Exports Web→OA blueprints (handling Y-axis flip and native MOS/resistor abutment pitch) strictly into your controlled replica (`<TOP>_<agent>`); original cells are never modified.
- **Toggle options**:
  - **Checked (recommended)**: Enables strict **two-stage independent review**:
    1. **Round-1 (Pre-OA)**: Exports high-res web PNGs, metrics, and recursive pre-DRC results to an independent reviewer agent; OA write-back only proceeds after all P0 items pass;
    2. **OA Generation + Calibre Signoff**: Generates the real OA layout in the replica, runs Main DRC, Antenna DRC, LVS, explicit-supply ERC, and xRC PEX (honoring `max_threads`), and verifies `0 .cdslck` and untouched originals;
    3. **Round-2 (Post-OA)**: Hands real OA/GDS captures and raw Calibre reports back to the independent reviewer agent; delivers final `lib/cell/view` and signoff summary only upon `APPROVE`.
  - **Unchecked**: Skips the separate reviewer agent for rapid early prototyping. The current agent generates the controlled OA replica and runs basic signoff directly.
- **Example prompts**:
  - `Generate into work library my_work_lib with replica suffix _v2; run DRC/Antenna/LVS/ERC and xRC extraction with our 6M rules, keeping parallel threads <= 5.`

---

## 4. Step 4: Stop Collaboration

When you finish a layout session, use:

> **`/silica:stop`** in Claude Code, or **"stop floorplan"** in other agents

The agent runs `bridge.py release` to unbind the queue. **The local web server stays alive**, so you can keep browsing hierarchy, toggling metal layers, and dragging drafts offline (saved automatically in browser `localStorage`).

---

## 5. Troubleshooting (FAQ)

1. **Clicked a button, but status stays on "Queued · Waiting for active chat"?**
   - Cause: No chat is currently running `bridge.py wait` (or the previous wait timed out).
   - Fix: Tell your chat *"resume listening to the floorplan queue"*; the queued request will be picked up automatically.
2. **Error: `This project is bound to another chat`?**
   - Cause: Another chat bound this workspace without releasing it.
   - Fix: Release it in the previous chat, or confirm the old chat has ended and ask the new chat to take over the workspace.
3. **Error: `Selected bridge PID differs from requested PID`?**
   - Cause: Your dedicated Virtuoso restarted or the mailbox points to a different CIW.
   - Fix: Run `ipcGetPid()` in the target CIW and provide the updated PID to your agent.
4. **Can multiple projects / engineers run on the same workstation without conflict?**
   - Yes. Each workspace uses its own `--work` directory, isolated `.local/floorplan.sqlite3` queue, and auto-assigned localhost port (stored in `.local/port`).
5. **Will refreshing the browser lose my manual edits?**
   - No. Every drag, rotation, mirror, or accepted AI move is persisted in `localStorage` keyed by revision and `planHash`; unsent prompt text is preserved per hierarchy level in `sessionStorage`.
6. **LSF cluster online capture times out or relay jobs stay `PEND`?**
   - Cause: Your account's per-user LSF slot quota is likely full (`busers <user>` shows `RUN == MAX`), rather than a lack of nodes or licenses.
   - Fix: Free an idle job and retry the online `capture`, use the built-in zero-slot `fp_link` mailbox (0 extra LSF slots), or use the offline fallback: `floorplan.py export-script` → `load("export.il")` in CIW → `floorplan.py import`.
