# 连接、工艺与全流程手册（v1.4.1）

> 想看面向工程师的端到端操作步骤与对话框话术模板（含内置零依赖 `fp_link` 接入、开局建受控副本、提前指定 DRC/LVS rulefile、四大网页按钮与独立 Agent 双审闭环），请先阅读 [完整用户操作手册](../../docs/USER_MANUAL.md)。

以下命令在 `plugins/virtuoso-floorplan` 目录执行。Python 3.10+ 运行内置 CIW 邮箱通道、采集、建模、队列与反向导入；Node.js 18+ 运行无头量化引擎、初排检查与递归跨层次 DRC 预检；PNG 渲染器额外使用可选依赖 `matplotlib`。

## 1. 内置零端口 / 零槽位 CIW 通道（`fp_link`）与原理图采集

本插件内置零依赖邮箱通道 [fp_link.py](scripts/fp_link.py)（基于公开 Cadence SKILL API `ipcGetPid` / `ipcBeginProcess` / `errsetstring` 与 POSIX `/bin/sh`，权限 `0700`，**无需第三方桥接、无需 TCP 端口、在 LSF/Slurm 集群占 0 个额外计算槽位**）：

```sh
# 1) 生成并上传 fp_link.il 到服务器私有目录（也可用 --mount 或 --out）
python scripts/floorplan.py link-init --remote-dir /home/me/.fp_link --ssh eda-login
#    在专用 Virtuoso CIW 粘贴并运行：load("/home/me/.fp_link/fp_link.il")

# 2) 核验实时 PID 握手
python scripts/floorplan.py link-status --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login

# 3) 执行任意经 PID 核验的 SKILL（如补 dummy、写 OA、回读 bBox）
python scripts/floorplan.py eval-skill --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login --code 'list(ipcGetPid() getWorkingDir())'
```

选定原件 `lib/top` 时推荐直接使用 `--create-replica`（先在同库安全克隆 `<top>_<agent>`，原件严格只读不动），后续加 dummy、改原理图与落 OA 均在同一副本内完成：

```sh
python scripts/floorplan.py capture --mailbox /home/me/.fp_link --pid 12345 --lib mylib --top my_top --create-replica --agent-tag codex --profile my-pdk.json --remote-dir /project/me/exports --ssh eda-login --work workspaces/my_top
```

也可单独用 `prepare-replica` 先创建副本（支持 `--out replica.il` 离线模式）：

```sh
python scripts/floorplan.py prepare-replica --mailbox /home/me/.fp_link --pid 12345 --ssh eda-login --lib mylib --top my_top --agent-tag codex
```

- 服务器目录已挂载到本机时，用 `--mount /mnt/project/me/exports` 与 `--mailbox-mount /mnt/home/me/.fp_link` 替代 `--ssh`（无需 SSH）。
- 如需复用已有的 `virtuoso-bridge-lite` 或自有集群适配器，可用 `--connection lab` 或 `--adapter module:factory` 替代 `--mailbox`。
- 只有 CIW 时，用 `export-script` 生成只读 SKILL，在 CIW 执行 `load(...)` 后将两份 TSV 传给 `import`：

```sh
python scripts/floorplan.py export-script --lib mylib --top my_top --remote-dir /project/me/exports --out export.il
python scripts/floorplan.py import --lib mylib --top my_top --hierarchy hierarchy.tsv --graphics schematic.tsv --work workspaces/my_top
```

## 2. 工艺配置（`profile.json`）

参考 [示例配置](examples/demo/profile.json)：
- `standard_libraries`：硬标准单元库，外框取 `layout` 的 `prBoundary` 或 `bBox`。
- `primitive_libraries` / `devices`：映射工艺原语类型（`nmos`、`pmos`、`res`、`cap`、`idealR`、`idealC`、`probe`、`unknown`）、端子别名（`pins`）及 CDF 参数名（`parameters`、`variables`、`length_scale_um`、`unit_size_um`、`size_um`）。
- **多单元无源阵列拆分**：在无源器件规则上设置 `"split_units": true`，当 `m > 1`（或并联电阻段数 `> 1`）时自动生成 `unitArray`，在网页中按单元独立排布并支持贴边吸附。
- **实测节距与电阻边沿校准**：在器件规则中可选配 `"abut_pitch_um"`（同型 MOS 共扩散贴合节距）、`"res_margin_um": [长度外延, 宽度外延]` 与 `"seg_sp_um"`（原生电阻段距），供 `build_model.py` 与 `oa_workflow.py` 精确贴合。
- **提前绑定签核规则与金属规则**：在 `profile.json` 中配置 `"signoff"`（`drc_rules`、`antenna_rules`、`lvs_rules`、`pex_rules`、`gds_map`、`max_threads`）及 `"metal_rules"`，导入时自动写入工作区 `dist/signoff-config.json`，`audit-routing` 与 `oa-blueprint` 自动读取。
- `match_pairs`：已确认的差分/匹配实例对，用于自动生成 ABBA / BAAB 共质心初排与重心审计。

## 3. 无头布局引擎、PNG 渲染与递归布线预检

```sh
# 1) 导出基准状态 & 查看全层次或单模块量化指标（外框、AR、HPWL、重心、重叠）
node scripts/engine.js workspaces/my_top dump-baseline state.json
node scripts/engine.js workspaces/my_top report state.json --all
node scripts/engine.js workspaces/my_top report state.json mylib/my_block

# 2) 全层次 0 重叠门禁导出 physical-plan.js
node scripts/engine.js workspaces/my_top export state.json workspaces/my_top/dist/physical-plan.js notes.json v1

# 3) 递归跨层次布线 & DRC 预检（支持自定义工艺规则 JSON）
python scripts/floorplan.py audit-routing --work workspaces/my_top --rules my-metal-rules.json

# 4) 无头输出高分辨率 PNG（可选 --routing 叠加护环与金属走线）
python scripts/floorplan.py render --work workspaces/my_top --master mylib/my_block --out preview.png --routing
```

## 4. 已有版图只读反向导入（Reverse Import）

对于已有成熟版图的复用模块，可只读导出 OA `layout` 并自动转换成工作台布线叠加层（支持矩形、路径、过孔、标签及正交多边形水平扫描线精确拆矩形）：

```sh
# 生成只读 SKILL 脚本（dbOpenCellViewByType ... "r"）
python scripts/floorplan.py export-layout-script --lib mylib --cell my_ip --remote-out /project/me/my_ip.dump --out dump_ip.il

# 将导出的文本转入工作区 dist/routing-plan.js
python scripts/floorplan.py reverse-import --work workspaces/my_top --dump my_ip.dump --master mylib/my_ip --layer-map layer_map.json
```

也可直接在网页中点击 **反向导入版图**（勾选「含护环与金属连线」），由当前绑定的 AI 助手自动完成采集、导入并热刷新画布。

## 5. 多 AI 助手协作队列与四项动作开关

启动本地工作台并绑定当前聊天：

```sh
python scripts/bridge.py --work workspaces/my_top serve --open
python scripts/bridge.py --work workspaces/my_top --chat-id my-session --agent-name Antigravity bind
python scripts/bridge.py --work workspaces/my_top --chat-id my-session wait --seconds 45
```

若环境中已存在 `FLOORPLAN_CHAT_ID`、`CODEX_THREAD_ID`、`ANTIGRAVITY_CONVERSATION_ID` 或 `CLAUDE_SESSION_ID`，可省略 `--chat-id`。

网页顶部的「本轮建议 / 要求」输入框同时服务于四个按钮，提交快照中的 `action` 与 `actionOptions` 如下：

| 按钮 | `action` | `actionOptions` | 典型回复字段 |
|---|---|---|---|
| **Auto Floorplan** | `floorplan` | `{}` | `moves`, `orientations`, `reason` |
| **Auto Routing** | `routing` | `{showRouting}` | `routing`（内联）或 `reloadRouting: true`, `reason` |
| **反向导入版图** | `reverse_import` | `{includeRouting}` | `reloadRouting: true`（或内联 `routing`）, `moves`（可选）, `reason` |
| **生成 Virtuoso 版图** | `generate_oa` | `{independentReview}` | `oaResult`, `reason` |

## 6. Virtuoso OA 生成、原生节距校准、Calibre 签核与独立双审闭环

通过 `oa-blueprint` 命令可将**浏览器实时快照**（`--snapshot`，优先级高于磁盘静态文件，确保用户在网页里的最新手摆与 `Auto Floorplan` 坐标 100% 不丢失）转换为 OA 坐标蓝图（Y 向上），自动识别紧贴 MOS 行与电阻/Dummy 叠层并计算 `oaAlignedCenter`（按原件原生 `w + segSp` 对齐），同时携带预填的 DRC/LVS/Antenna/PEX rulefile 清单：

```sh
python scripts/floorplan.py oa-blueprint --work workspaces/my_top --master mylib/my_block_codex --snapshot request_snapshot.json --out oa_blueprint.json --agent-tag codex

# 生成通用 Calibre SVRF 模板与 POSIX 批处理脚本（自动校验 threads <= max_threads）
python scripts/floorplan.py signoff-prep --work workspaces/my_top --cell my_block_codex --gds /project/me/my_block_codex.gds --cdl /project/me/my_block_codex.cdl --out-dir signoff_run --stages drc,antenna,lvs --threads 2 --scheduler bsub --remote-dir /project/me/signoff_run

# 自动解析 Calibre DRC / Antenna / LVS / ERC / PEX 报告为结构化 JSON（--strict 在未全过时返回非 0）
python scripts/floorplan.py signoff-parse --dir signoff_run --out signoff_report.json
```

当网页中勾选 **「独立 Agent 复核网页与实版」**（`independentReview: true`）时，建议严格执行两轮独立复核：
- **Round-1（写 OA 前）**：由独立 Agent 复核网页 Floorplan 对称性、重心、Guard Ring、金属宽度/间距及 `check_routing.js` 零违例后再落片；
- **Round-2（写 OA 后）**：由独立 Agent 核对真实 OA/GDS 与网页蓝图的一致性、Calibre Main DRC / Antenna DRC / LVS / 显式电源 ERC / xRC PEX 报告及 `0 .cdslck`、原件零改动状态。
