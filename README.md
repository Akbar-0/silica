# Silica `v0.5.0`

> Built on [**virtuoso-floorplan**](https://github.com/BlackieOnly/virtuoso-floorplan) `v1.4.1` by the **Sining Pan Group, Tsinghua University (THU PSN Group)**. The workbench and its core are their work. Silica is an independent, English-only fork that adds the features listed below.

An **out-of-the-box, zero-external-bridge** **AI-collaborative analog & mixed-signal IC floorplanning workbench plugin** for Cadence Virtuoso, built primarily for **Claude Code** (also works with **Codex**, **Antigravity / Gemini**, and other CLI coding agents). It ships with a built-in **zero-port, zero-LSF/Slurm-slot** Virtuoso CIW mailbox link (`fp_link`)—just paste a single `load(...)` line in your target CIW to connect.

Rather than letting an agent blindly burn tokens and wait minutes per Virtuoso OA rebuild from rough sketches, Silica **measures true 1:1 PCell dimensions directly from your PDK**, clones a **controlled working replica** in the same library (keeping all original cells strictly read-only), and launches a fast local hierarchical browser workbench: navigate hierarchy on the left, interactively drag/mirror/rotate single-finger MOS and multi-unit passive arrays with live multi-layer routing overlay in the center, and cross-probe the synchronized schematic on the right.

Enter your natural-language intent in the unified top instruction box (**Guidance / Requirements**) and trigger four one-click workflows:
1. **Auto Floorplan** — Automated placement refinement, common-centroid/symmetry alignment, dummy insertion/placement, and overlap auditing;
2. **Auto Routing** — Guard rings, multi-layer metal routing, vias, and local recursive DRC pre-checking rendered live on the canvas;
3. **Reverse Import** — Read-only extraction of existing OA `layout` geometries (devices, `pathSeg`/paths/rects/polygons, vias with net names, ports, and 4-bar guard rings) back into the workbench at 1:1 scale;
4. **Generate Virtuoso Layout** — Exports Web→OA blueprints with real pitch/abutment calibration into the controlled replica and chains Calibre signoff; optionally toggle **Independent dual-agent review** to invoke a separate reviewer agent both before OA write-back (Round-1 web review) and after signoff (Round-2 real OA + Calibre report review).

![Workbench: hierarchy, layout canvas with M1–M3 routing and guard ring, schematic, and the four action buttons](docs/en/04_auto_routing.png)

> **New here? Start with the [Full User Manual (docs/USER_MANUAL.md)](docs/USER_MANUAL.md)** — step-by-step instructions from one-line `fp_link` CIW setup, PID handshake verification, chat prompt templates, and the four workbench actions to dual-agent signoff and FAQ troubleshooting.

## What's New in Silica

- **`0.5.0` View a finished layout without a live link**: `view-export` and `view-import` open an existing schematic and layout hierarchy in the workbench, read-only. See [the guide](plugins/virtuoso-floorplan/GUIDE.md#view-a-finished-layout-without-a-live-link).
- **`0.4.0` Cadence PVS support and stricter process checks**: `pvs-prep` and `pvs-parse` build DRC/LVS runs from a setup that already works at your site, the routing pre-check covers more process rules, and device multipliers are read correctly.
- **`0.3.0` Safer writes and phone layout**: Claude Code asks before any Silica command that can write to Virtuoso, the audit covers guard rings, and the workbench fits a phone screen.
- **Before that**: a Claude Code plugin (`/silica:demo`, `/silica:start`, `/silica:stop`) and a full English translation.

## Included from virtuoso-floorplan

<details>
<summary>Highlights of the original project's <code>v1.4.1</code> and <code>v1.4.0</code></summary>

### `v1.4.1`

- **Deterministic Block Hard Lock (`L` key / Toolbar Lock)**: Lock any selected block or group in place with a gold padlock badge (persisted per master). Locked blocks cannot be dragged or rotated manually, are sent explicitly to the AI in `snapshot.locked` and `block.locked`, and are **hard-rejected** at the workbench write-back layer if an AI response ever attempts to move or rotate them.
- **Virtuoso-Style Interactive Ruler (`K` / `Shift+K`)**: Press `K` to measure distances directly on the layout canvas—**strictly orthogonal (horizontal/vertical) by default**, with automatic magnetic snapping to visible block edges, metal wire outer edges, guard rings, and ports; hold `Shift` for free-angle diagonal measurements (with `ΔX / ΔY` projections), hold `Alt` to disable snapping for free open-space placement, press `Esc` to exit, and `Shift+K` to clear all rulers in the current layer.
- **Marquee Box Selection (`Ctrl + Left-Drag`)**: Hold `Ctrl` and left-drag anywhere on the canvas (including over devices or metal overlays) to draw a live selection box with real-time block preview highlighting and match count; hold `Ctrl + Shift + Left-Drag` to append to the current selection, `Ctrl + Click` to toggle individual blocks, and `Esc` to cancel mid-drag.
- **Shortcut Label Consistency**: Unified undo hotkey labels across UI hints, tooltips, and documentation to uppercase `U` (`R` / `L` / `K` / `U` / `Ctrl+E`).

### `v1.4.0`

- **Editable Agent Rules**: An editable **Agent Rules** modal backed by a workspace file (`agent-rules.en.md`), shipping 7 refined analog/mixed-signal layout rules sent automatically with every request.
- **Hard Guardrail Against Premature OA Sync**: Solidified in both built-in rules and `SKILL.md`—no premature Virtuoso OA `layout` writing/syncing during Auto Floorplan, Auto Routing, or discussions before clicking **Generate Virtuoso Layout** (read-only Reverse Import excepted).
- **Linux Firefox / Firefox ESR Compatibility**: Eliminated Firefox Bug #874811 (`svg.clientWidth/Height === 0`), removed Firefox ESR 68–99 breaking JS/DOM APIs, locked explicit `.js`/`.css`/`.svg` MIME types in `bridge.py`, and allowed IPv4/IPv6 loopback on any local port for SSH forwarding.
- **Virtuoso Ergonomics & Hierarchy Upgrades**: Added `Ctrl+E` (return up one level), `U` (undo), deterministic click-cycling through overlapping/stacked blocks, schematic double-click **Array Member Picker** (for arrayed subcells like `A<8:0>`), cross-library view-stop diagnostics, and stepped/complex bus expression validation.
- **Stricter Pre-DRC, Via/Elbow Checks & Native Auto Via Blueprint**: `check_routing.js` now fails on empty routing and via-enclosure protrusion (`viaEnclosure`), plus emits structured advisories for crosswise straight-line dual vias (`viaOrientation`), coaxial/width mismatches (`transitionAlignment`), un-flushed L-corner stubs (`lCornerStub`), and underfilled wide overlaps (`underfilledViaOverlap`). `oa_workflow.py` enforces full leaf-device calibration coverage for `isStrictOneToOne` and adds native Virtuoso Auto Via (`viaGenerateViasAtPoint` + `useEntireOverlap`) blueprint sites and SKILL helpers.

</details>

## End-to-End Walkthrough

These pictures come from the bundled demo, a small made-up receiver with two copies of one input pair. No Virtuoso or PDK is needed to open it: run `/silica:demo`. Its placement and routing are included with the demo, and the instructions in the box are examples of what you would type.

![Demo top level: two input_pair blocks and an enable buffer, with the matching schematic](docs/en/01_hierarchy.png)

### 1. Reverse-Import Existing Subcells
Already have a proven subcell? Click **Reverse Import** to read its transistors, guard rings, metal, vias and ports at 1:1 scale, without changing the original, and reuse it in your floorplan.

**Finished layout, no live link (new in 0.5.0):** `view-export` writes a read-only script that you load in your own Virtuoso window, and `view-import` turns the result into a workspace with the schematic, placement and metal of a whole block hierarchy. It is for viewing only, and so far it has been tested on made-up data. See [View a finished layout without a live link](plugins/virtuoso-floorplan/GUIDE.md#view-a-finished-layout-without-a-live-link).

### 2. Auto Floorplan
Describe the placement you want in plain language and click **Auto Floorplan**. Here `QA` and `QB` are interdigitated as `A B B A / B A A B` with dummies at the edge. Select a device on the canvas and it is highlighted in the schematic too:

![Input pair placed as A B B A over B A A B, with QA selected in both the layout and the schematic](docs/en/02_auto_floorplan.png)

### 3. Fine-Tune by Hand
The dummy resistor `RD` sits on top of a `QB` finger and sticks out of the block. Drag it into the empty corner: the overlap is gone, and the area drops from `50.8 µm²` to **`46.5 µm²`**.

![Before: RD overlaps a QB finger, 50.8 µm²](docs/en/03a_manual_before.png)

![After: RD moved to the empty corner, 46.5 µm²](docs/en/03b_manual_after.png)

### 4. Auto Routing and Net Highlighting
Say what matters (wider supplies, double vias, symmetric pairs) and click **Auto Routing**. The guard ring, wires, vias and ports are drawn on the canvas, and the legend turns each layer on or off:

![Routing overlay: 1 guard ring, 21 wires and 14 vias with 0 shorts](docs/en/04_auto_routing.png)

Click a wire, such as net `P`, to highlight the whole net and the devices it connects to in the schematic:

![Net P highlighted in the layout, with QA highlighted in the schematic](docs/en/05_routing_highlight.png)

### 5. Generate Real Virtuoso OA Layout (with Optional Independent Dual-Agent Review)
Backed by 1:1 PDK PCell calibration, clicking **Generate Virtuoso Layout** writes the real OA `layout` directly into your controlled replica (original cells remain untouched) and chains Calibre DRC / LVS / Antenna / PEX signoff.

Checking **Independent dual-agent review** automatically invokes a separate reviewer subagent for two-stage verification: **Round-1 (pre-OA)** audits symmetry, common-centroid alignment, abutment, and local pre-DRC; **Round-2 (post-OA)** audits the generated OA layout and raw Calibre signoff reports so the same agent never grades its own homework:

<img src="docs/en/06a_independent_review_toggle.png" alt="Independent dual-agent review toggle" width="420" />

A larger layout generated in Virtuoso, from the original project by THU PSN Group:

<img src="docs/06_virtuoso_layout_v2.png" alt="Real 1:1 Cadence Virtuoso OA layout generated from the workbench" width="680" />

## Installation & Quick Setup (Single-Repo, Zero Extra Bridges)

### Prerequisites & Platform Support

- **Operating Systems**: **Windows**, **Linux** (desktop or EDA server/workstation), and **macOS**.
- **Runtime**: **Python `>= 3.10`** and **Node.js `>= 16.9`** (Node.js 18 / 20 LTS recommended); zero third-party Python or npm packages required for the core workbench.
- **Browser**: **Chrome**, **Edge**, or **Firefox / Linux Firefox ESR (68+)**.
- **Linux tips**:
  - When the agent runs on a Linux host sharing the same local/NFS filesystem as Virtuoso, pass `--mount /home/<user>/.fp_link` to `fp_link` commands—no SSH needed;
  - On headless Linux SSH sessions without `$DISPLAY`, run `bridge.py ... serve` **without `--open`** and forward the printed `127.0.0.1:<port>` via `ssh -L` to your local browser.

### 1. Install the Plugin

#### Claude Code (primary)

Run these inside Claude Code:

```text
/plugin marketplace add Akbar-0/silica
/plugin install silica@silica
```

| Command | What it does |
|---|---|
| `/silica:demo` | Builds and opens the offline demo workbench |
| `/silica:start [workspace]` | Connects the workbench buttons to your session |
| `/silica:stop [workspace]` | Disconnects the session and leaves the workbench open |

The plugin also includes the `silica:layout-reviewer` agent, used for the independent two-round review.

**Safety prompt:** Claude Code asks you before any Silica command that can write to Virtuoso, including in auto mode. If permission prompts are bypassed, those commands are blocked instead. This needs `python3` on your PATH and covers Silica's own commands, not other tools or scripts that reach Virtuoso another way.

**Signoff:** Silica prepares Calibre runs and, from 0.4.0, Cadence PVS runs based on a setup that already works at your site.

**On a phone:** the workbench switches to a single-column layout. Tap to select, drag a selected block to move it, pinch to zoom, and double-tap to enter a block.

<img src="docs/en/07_phone.png" alt="Workbench on a phone" width="300" />

#### Other CLI agents

**Codex**: clone this repository and register it from the repo root:

```sh
git clone https://github.com/Akbar-0/silica.git
cd silica
codex plugin marketplace add .
codex plugin add virtuoso-floorplan@analog-layout-tools
```

**Antigravity (Gemini) and others**: clone the repo and load [SKILL.md](plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md) alongside `plugins/virtuoso-floorplan/scripts/`. If the host is not detected automatically, pass `--chat-id <session-id> --agent-name <name>` when binding the queue (or set `FLOORPLAN_CHAT_ID` and `FLOORPLAN_AGENT_NAME`).

### 2. Connect to Cadence Virtuoso in 3 Steps (Built-in `fp_link`)

Requires only standard `ssh` access to your EDA login node (or a mounted shared NFS drive) where `$HOME` / project storage is shared with the Virtuoso compute node:

```sh
cd plugins/virtuoso-floorplan
# Step 1: Generate and deploy fp_link.il to your private remote directory (mode 0700)
python scripts/floorplan.py link-init --remote-dir /home/<user>/.fp_link --ssh <your-eda-host>

# Step 2: Paste the printed one-liner into your dedicated Virtuoso CIW:
#   load("/home/<user>/.fp_link/fp_link.il")
# CIW prints: [fp-link] Ready: PID=<PID> host=<node> dir=...

# Step 3: Verify live PID handshake (0 TCP ports, 0 extra LSF/Slurm slots)
python scripts/floorplan.py link-status --mailbox /home/<user>/.fp_link --pid <PID> --ssh <your-eda-host>
```

> **Alternative connection modes**:
> - **Offline mode**: run the built-in offline `demo` below without Cadence, or use `floorplan.py export-script` to generate a read-only SKILL exporter and import TSVs offline;
> - **Third-party bridge compatibility**: if you already use [Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) or a custom cluster adapter, continue using `--connection <profile>` or `--adapter <module:factory>` seamlessly (see [GUIDE.md](plugins/virtuoso-floorplan/GUIDE.md)).

## 2-Minute Offline Demo

No Cadence license, PDK, or third-party Python packages required (just **Python 3.10+** and **Node.js 16.9+**):

```sh
cd plugins/virtuoso-floorplan
python scripts/floorplan.py demo --work workspaces/demo
python scripts/floorplan.py audit-routing --work workspaces/demo
python scripts/bridge.py --work workspaces/demo serve --open
```

1. Navigate into `receiver → A` and toggle **Show Routing** in the canvas toolbar to inspect the `GR_PSUB_PAIR` guard ring, body-tie lines, and `M1/M2/M3` differential routes;
2. Click `M1` / `M2` / `M3` / `Via` / `GuardRing` in the bottom-right legend to filter individual layers;
3. Click any metal trace (e.g., `P` or `OUT`) or schematic symbol `QA` to cross-probe nets and fingers across both views;
4. Enter an instruction in the top input box to try **Auto Floorplan**, **Auto Routing**, **Reverse Import Layout**, and **Generate Virtuoso Layout** (with the independent review toggle).

## Documentation

- **User Manual (prompts, CIW connection, workbench controls, 4 workflow buttons & FAQ)**: [docs/USER_MANUAL.md](docs/USER_MANUAL.md)
- **CLI Reference, PDK `profile.json` & Scripting Guide**: [plugins/virtuoso-floorplan/GUIDE.md](plugins/virtuoso-floorplan/GUIDE.md)
- **AI Agent Execution Specification**: [plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md](plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md)

## Architecture & Testing

- `plugins/virtuoso-floorplan/web/`: Hierarchical interactive canvas (Linux Firefox / Firefox ESR compatible), editable **Agent General Rules** modal (`agent-rules.en.md`), multi-finger/unit-array splitting, guard-ring & multi-layer routing overlay, layer filtering, schematic cross-probing, and collaborative action panel.
- `plugins/virtuoso-floorplan/scripts/`: Read-only OA capture, 1:1 PCell calibration, headless quantization engine, programmatic layout primitives, recursive cross-hierarchy DRC pre-checker, OA layout reverse-importer, headless PNG renderer, Calibre signoff generator/parser, built-in `fp_link`, and local SQLite collaboration queue.
- `plugins/virtuoso-floorplan/examples/demo/`: Self-contained synthetic mixed-signal demo workspace; the repository contains zero proprietary PDKs, designs, or credentials.

Run the full Python unit test suite (16 tests) and Playwright end-to-end browser regression:

```sh
python -B -m unittest discover -s tests -v
node tests/browser.cjs
```

## Acknowledgements

- **[virtuoso-floorplan](https://github.com/BlackieOnly/virtuoso-floorplan)** by the Sining Pan Group, Tsinghua University (THU PSN Group), MIT License: the project Silica is forked from.
- **[virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)** (`Arcadia-1/virtuoso-bridge-lite`, MIT License): Early versions of this plugin used `virtuoso-bridge-lite` as the default Virtuoso bridge. While the project now bundles its own zero-dependency `fp_link` mailbox channel for single-repo setup, we retain `--connection` backward compatibility for `virtuoso-bridge-lite` users. Many thanks to the author for pioneering open-source Virtuoso agent bridges!

## License & Disclaimer

- The original [virtuoso-floorplan](https://github.com/BlackieOnly/virtuoso-floorplan) was open-sourced by the **Sining Pan Group, Tsinghua University (THU PSN Group)** under the **[MIT License](LICENSE)**. Silica uses the same license.
- This project is an independent open-source community tool and is not affiliated with or endorsed by Cadence Design Systems (Virtuoso) or Siemens EDA (Calibre). No commercial EDA binaries, PDK files, or proprietary circuit designs are included in this repository.
