# Connection, PDK & Workflow Guide (v1.4.1)

> For end-to-end steps and chat prompt templates written for engineers (built-in zero-dependency `fp_link` setup, creating a controlled replica at the start, specifying DRC/LVS rulefiles early, the four web buttons, and the closed-loop independent dual-agent review), read the full [User Manual](https://github.com/Akbar-0/silica/blob/main/docs/USER_MANUAL.md) first.

Run the commands below from the `plugins/virtuoso-floorplan` directory. Python 3.10+ runs the built-in CIW mailbox link, capture, modeling, queue and reverse import. Node.js 18+ runs the headless quantization engine, initial-placement checks and recursive cross-hierarchy DRC pre-check. The PNG renderer additionally uses the optional dependency `matplotlib`.

## 1. Built-in zero-port / zero-slot CIW link (`fp_link`) and schematic capture

This plugin includes the zero-dependency mailbox link [fp_link.py](scripts/fp_link.py). It is based on the public Cadence SKILL APIs `ipcGetPid` / `ipcBeginProcess` / `errsetstring` and POSIX `/bin/sh`, with permissions `0700`. It **needs no third-party bridge and no TCP port, and uses 0 extra compute slots on an LSF/Slurm cluster**:

```sh
# 1) Generate fp_link.il and upload it to a private server directory (--mount or --out also work)
python scripts/floorplan.py link-init --remote-dir /home/me/.fp_link --ssh eda-login
#    Paste and run in the dedicated Virtuoso CIW: load("/home/me/.fp_link/fp_link.il")

# 2) Verify the live PID handshake
python scripts/floorplan.py link-status --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login

# 3) Run any PID-verified SKILL (e.g. add dummies, write OA, read back bBox)
python scripts/floorplan.py eval-skill --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login --code 'list(ipcGetPid() getWorkingDir())'
```

After choosing the original `lib/top`, using `--create-replica` directly is recommended. It first safely clones `<top>_<agent>` in the same library and keeps the original strictly read-only. Later dummy additions, schematic edits and OA write-back all happen in that same replica:

```sh
python scripts/floorplan.py capture --mailbox /home/me/.fp_link --pid 12345 --lib mylib --top my_top --create-replica --agent-tag claude --profile my-pdk.json --remote-dir /project/me/exports --ssh eda-login --work workspaces/my_top
```

You can also create the replica on its own first with `prepare-replica` (supports the offline mode `--out replica.il`):

```sh
python scripts/floorplan.py prepare-replica --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login --lib mylib --top my_top --agent-tag claude
```

- If the server directory is already mounted locally, use `--mount /mnt/project/me/exports` and `--mailbox-mount /mnt/home/me/.fp_link` instead of `--ssh` (no SSH needed).
- To reuse an existing `virtuoso-bridge-lite` or your own cluster adapter, use `--connection lab` or `--adapter module:factory` instead of `--mailbox`.
- If you only have the CIW, generate read-only SKILL with `export-script`, run `load(...)` in the CIW, then pass the two TSV files to `import`:

```sh
python scripts/floorplan.py export-script --lib mylib --top my_top --remote-dir /project/me/exports --out export.il
python scripts/floorplan.py import --lib mylib --top my_top --hierarchy hierarchy.tsv --graphics schematic.tsv --work workspaces/my_top
```

## 2. Process configuration (`profile.json`)

See the [example configuration](examples/demo/profile.json):
- `standard_libraries`: hard standard-cell libraries; the bounding box comes from `prBoundary` or `bBox` of the `layout`.
- `primitive_libraries` / `devices`: map process primitive types (`nmos`, `pmos`, `res`, `cap`, `idealR`, `idealC`, `probe`, `unknown`), terminal aliases (`pins`) and CDF parameter names (`parameters`, `variables`, `length_scale_um`, `unit_size_um`, `size_um`).
- **Splitting multi-unit passive arrays**: set `"split_units": true` on a passive device rule. When `m > 1` (or the number of parallel resistor segments is `> 1`), a `unitArray` is generated automatically, and the units can be placed independently in the web page with edge snapping.
- **Measured pitch and resistor edge calibration**: device rules can optionally include `"abut_pitch_um"` (shared-diffusion abutment pitch for MOS devices of the same type), `"res_margin_um": [length extension, width extension]` and `"seg_sp_um"` (native resistor segment spacing). `build_model.py` and `oa_workflow.py` use these for accurate abutment.
- **Binding signoff and metal rules early**: configure `"signoff"` (`drc_rules`, `antenna_rules`, `lvs_rules`, `pex_rules`, `gds_map`, `max_threads`) and `"metal_rules"` in `profile.json`. They are written to the workspace's `dist/signoff-config.json` automatically on import and read automatically by `audit-routing` and `oa-blueprint`.
- `match_pairs`: confirmed differential/matched instance pairs, used to generate the initial ABBA / BAAB common-centroid placement and the centroid audit automatically.

## 3. Headless layout engine, PNG rendering and recursive routing pre-check

```sh
# 1) Export the baseline state & view metrics for the full hierarchy or one module (box, AR, HPWL, centroid, overlaps)
node scripts/engine.js workspaces/my_top dump-baseline state.json
node scripts/engine.js workspaces/my_top report state.json --all
node scripts/engine.js workspaces/my_top report state.json mylib/my_block

# 2) Export physical-plan.js, gated on 0 overlaps across the full hierarchy
node scripts/engine.js workspaces/my_top export state.json workspaces/my_top/dist/physical-plan.js notes.json v1

# 3) Recursive cross-hierarchy routing & DRC pre-check (supports a custom process rules JSON)
python scripts/floorplan.py audit-routing --work workspaces/my_top --rules my-metal-rules.json

# 4) Headless high-resolution PNG output (optional --routing overlays guard rings and metal routing)
python scripts/floorplan.py render --work workspaces/my_top --master mylib/my_block --out preview.png --routing
```

The audit also compares guard rings across the hierarchy:

| Result | Level | Meaning |
|---|---|---|
| `guard_ring_short` | violation | Rings on different nets overlap |
| `guard_ring_block` | violation | A ring runs over a device or hard cell in another part of the hierarchy |
| `guard_ring_overlap` | advisory | Rings on the same net overlap; check whether the PDK allows it |
| `guard_ring_device` | advisory | A ring touches a device box in its own cell, which can include well or implant |

Four more checks run only when `metal_rules` supplies them. Anything left out is listed in `notChecked`:

| Key | Example | Check |
|---|---|---|
| `grid` | `0.005` | Every edge and cut is on the manufacturing grid (violation) |
| `minArea` | `{"M1": 0.05}` | Each connected metal patch is large enough; advisory where it touches a device |
| `minJog` | `{"M1": 0.1}` | No two short edges meet at a corner (advisory) |
| `gateContacts` | `true` | Every routed MOS gate has an `M1_PO` contact nearby on its net (advisory) |

The numbers above are made up. Keep real process values out of public repositories.

Ring spacing and well rules are not checked. Unconnected supply names such as `VSS` are treated as one net across the hierarchy.

## 4. Read-only reverse import of an existing layout (Reverse Import)

For reused modules that already have a mature layout, you can export the OA `layout` read-only and convert it automatically into a workbench routing overlay. Rectangles, paths, vias, labels and orthogonal polygons (split exactly into rectangles with a horizontal scanline) are supported:

```sh
# Generate the read-only SKILL script (dbOpenCellViewByType ... "r")
python scripts/floorplan.py export-layout-script --lib mylib --cell my_ip --remote-out /project/me/my_ip.dump --out dump_ip.il

# Convert the exported text into dist/routing-plan.js in the workspace
python scripts/floorplan.py reverse-import --work workspaces/my_top --dump my_ip.dump --master mylib/my_ip --layer-map layer_map.json
```

You can also click **Reverse Import** in the web page (with **Include guard rings & routing** checked). The currently bound AI agent then captures, imports and hot-reloads the canvas automatically.

### View a finished layout without a live link

`view-export` writes read-only SKILL for a schematic and layout hierarchy. Load it in your own CIW, then `view-import` builds a workspace with the schematic, placement and metal:

```sh
python scripts/floorplan.py view-export --lib mylib --top my_top --cells block_a block_b --dir /project/me/view --profile profile.json
# In the CIW: run the load("...") line it prints
python scripts/floorplan.py view-import --dir /project/me/view --work workspaces/my_top_view --profile profile.json --layer-map layer_map.json
```

The result is for viewing only. Devices whose layout names or sizes do not match the schematic are parked to the left of the block and counted as `blocksNotFoundInLayout`. Boxes may overlap where a size is estimated. Do not generate a layout from this workspace.

## 5. Multi-agent collaboration queue and the four action buttons

In Claude Code, `/silica:start` does all of this for you. To start the local workbench and bind a chat by hand:

```sh
python scripts/bridge.py --work workspaces/my_top serve --open
python scripts/bridge.py --work workspaces/my_top --chat-id my-session --agent-name Claude bind
python scripts/bridge.py --work workspaces/my_top --chat-id my-session wait --seconds 45
```

You can omit `--chat-id` when the environment already contains a session variable. They are checked in this order: `FLOORPLAN_CHAT_ID`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_SESSION_ID`, `CODEX_THREAD_ID`, `ANTIGRAVITY_CONVERSATION_ID`. If you launch another agent from inside Claude Code, set `FLOORPLAN_CHAT_ID` and `FLOORPLAN_AGENT_NAME` so it is not mistaken for Claude.

The **Guidance / Requirements** box at the top of the web page serves all four buttons. The submitted snapshot contains `action` and `actionOptions` as follows:

| Button | `action` | `actionOptions` | Typical reply fields |
|---|---|---|---|
| **Auto Floorplan** | `floorplan` | `{}` | `moves`, `orientations`, `reason` |
| **Auto Routing** | `routing` | `{showRouting}` | `routing` (inline) or `reloadRouting: true`, `reason` |
| **Reverse Import** | `reverse_import` | `{includeRouting}` | `reloadRouting: true` (or inline `routing`), `moves` (optional), `reason` |
| **Generate Virtuoso Layout** | `generate_oa` | `{independentReview}` | `oaResult`, `reason` |

## 6. Virtuoso OA generation, native pitch calibration, Calibre signoff and closed-loop independent dual-agent review

The `oa-blueprint` command converts the **live browser snapshot** into an OA coordinate blueprint (Y up). The snapshot (`--snapshot`) takes priority over static files on disk, so the user's latest manual placement and the `Auto Floorplan` coordinates in the web page are never lost. The command automatically recognizes tightly abutted MOS rows and resistor/dummy stacks, computes `oaAlignedCenter` (aligned to the original's native `w + segSp`), and carries the prefilled DRC/LVS/Antenna/PEX rulefile list:

```sh
python scripts/floorplan.py oa-blueprint --work workspaces/my_top --master mylib/my_block_claude --snapshot request_snapshot.json --out oa_blueprint.json --agent-tag claude

# Generate generic Calibre SVRF templates and a POSIX batch script (checks threads <= max_threads automatically)
python scripts/floorplan.py signoff-prep --work workspaces/my_top --cell my_block_claude --gds /project/me/my_block_claude.gds --cdl /project/me/my_block_claude.cdl --out-dir signoff_run --stages drc,antenna,lvs --threads 2 --scheduler bsub --remote-dir /project/me/signoff_run

# Parse Calibre DRC / Antenna / LVS / ERC / PEX reports into structured JSON (--strict returns non-zero unless everything passes)
python scripts/floorplan.py signoff-parse --dir signoff_run --out signoff_report.json
```

### Cadence PVS

`pvs-prep` copies the control files and `si.env` of a run that already works at your site and changes the cell name and paths. It writes one script with `export`, `drc` and `lvs` stages:

```sh
python scripts/floorplan.py pvs-prep --lib mylib --cell my_block_claude --old-cell old_block --run-dir /work/pvs/my_block \
  --cds-dir /work --setup /work/cshrc --tech-lib myTech --layer-map /pdk/tech.layermap \
  --drc-rules /pdk/PVS/drc.pvl --lvs-rules /pdk/PVS/lvs.pvl \
  --drc-control /work/drc_old/pvsdrcctl --lvs-control /work/lvs_old/pvslvsctl --si-env /work/lvs_old/si.env \
  --old-dir /work/drc_old --old-dir /work/lvs_old --power VDD --ground VSS
csh -f /work/pvs/my_block/run_pvs.csh all
python scripts/floorplan.py pvs-parse --drc my_block_claude.drc.sum --lvs my_block_claude.lvs.rep.cls --ignore DRM.R.1
```

Check `pathsStillOutsideRunDir` in the output before running. A report that `pvs-parse` does not recognize is never counted as a pass.

When **Independent dual-agent review** is checked in the web page (`independentReview: true`), strictly performing two independent review rounds is recommended:
- **Round-1 (before writing OA)**: an independent agent reviews the web floorplan's symmetry, centroids, Guard Rings and metal width/spacing, and confirms zero violations from `check_routing.js`, before the layout is written.
- **Round-2 (after writing OA)**: an independent agent checks that the real OA/GDS matches the web blueprint, reviews the Calibre Main DRC / Antenna DRC / LVS / explicit-supply ERC / xRC PEX reports, and confirms `0 .cdslck` and that the originals are unchanged.
