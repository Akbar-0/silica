---
name: virtuoso-floorplan
description: 从用户指定的 Cadence Virtuoso 实例构建受控工作副本与混合信号版图工作台，支持原理图双向联动、多层布线与 Guard Ring 叠加、已有 OA 版图反向导入、递归 DRC 预检，以及带原生节距贴合校准与可选独立 Agent 双审闭环的 Virtuoso 版图生成。
---

# Virtuoso Floorplan `v1.3.2`

工具脚本位于本文件相对路径 `../../scripts/`。内置零依赖、零端口、零调度槽位 CIW 邮箱通道 [fp_link.py](../../scripts/fp_link.py)，无需第三方桥接仓库即可直连 Virtuoso CIW。用户工作区建在项目设计目录或用户指定的本地路径，插件安装目录仅作只读代码来源。完整 CLI 参见 [连接、工艺与全流程手册](../../GUIDE.md)，面向用户的端到端操作说明见 [用户操作手册](../../../../docs/USER_MANUAL.md)。

## 1. 启动引导：连通内置 CIW 通道 + 建受控副本 + 收集签核 Rulefile

1. **核对连接与目标**：优先使用内置 `--mailbox` 通道（若用户尚未加载 `fp_link.il`，先跑 `floorplan.py link-init --remote-dir <dir> --ssh <host>` 给出 `load("...")` 并在用户加载后用 `link-status` 核对实时 PID；也兼容用户已有的 `--connection` 或 `--adapter`）。绝不连接用户的个人窗口。内置 `--mailbox` 模式走共享 NFS 目录、占用 **0 个额外 LSF/Slurm 槽位**；若用户改用 `--adapter` 且遇到集群槽位满，可建议切回内置 `--mailbox` 或离线 `export-script`。
2. **明确告知并默认先建受控工作副本**：新设计在首次接入时，**先向用户说明原件绝对只读不动，默认用 `floorplan.py capture --mailbox <dir> --create-replica --agent-tag <tag>`（或 `prepare-replica`）在同库克隆 `<TOP>_<agent>` 副本**，并以该副本启动网页工作台。后续补 dummy、改原理图、布线、落 OA 与 `eval-skill` 全程在同一副本与同一端口完成。
3. **提前收集签核规则并执行 1:1 PCell 实测标定（`calibrate-pcells`）**：
   - 在建台阶段请用户提供 `drc_rules`、`antenna_rules`、`lvs_rules`、`pex_rules`（及集群并行线程上限 `max_threads`）写入 `profile.json` 的 `signoff` 与 `metal_rules` 段（同步保存在 `dist/signoff-config.json`）。
   - **关键步骤（杜绝网页与实片尺寸脱节及 MIM 电容极板短路）**：`capture` 建台后立即执行 `floorplan.py calibrate-pcells --work WORK --pid PID --remote-dir <dir> --mailbox <dir> --ssh <host> --apply`（在临时 scratch cell 中一次性探查所有真实 PCell 的精确 `bBox`、真实 `terminals` 金属层/端口框以及内部大面积极板阻挡层如 MIM `M5/M6`，随后自动 `dbPurge` 并删除临时 cell 保证 `0` 残留、`0 .cdslck`）。工作台会自动同步至 **1:1 真实 PCell 尺寸**。若中途修改 `profile.json`（如开关 `split_units`），务必用 `floorplan.py rebuild-profile --work WORK --profile profile.json` 原子重建（同时同步原理图与修订号，杜绝原理图消失或 HTTP 400）。
4. **初排核查与打开工作台**：用 `node scripts/engine.js WORK report - --all` 核查各层连接、HPWL、重心、dummy 与碰撞，再用 `bridge.py --work WORK serve --open` 启动本地网页（已启动时核对 `bridge.py --work WORK status`）。

## 2. 绑定队列与监听四类协作请求

- **异步后台模式（Antigravity 等支持后台唤醒的宿主）**：打开网页时直接 `bind` 并在后台启动 `bridge.py --work WORK wait --seconds 600`（或 `--until-request`），用户无需额外喊口令即可直接点击网页按钮。
- **同步轮询模式（Codex 等）**：用户说“开始版图”时执行 `bridge.py --work WORK bind`，循环执行 `bridge.py --work WORK wait --seconds 45`；空结果继续等待。
- 非 Codex 宿主传入 `--chat-id <会话ID> --agent-name <助手名>` 或设置 `FLOORPLAN_CHAT_ID` / `FLOORPLAN_AGENT_NAME`。用户说“结束版图”时停止等待并执行 `release`（保留浏览器服务供继续手摆）。

收到请求后读取 `snapshot.action`、`snapshot.actionOptions`、`snapshot.userGuidance`、`snapshot.selected`、`snapshot.blocks` 及 `snapshot.master`，完成后执行 `bridge.py --work WORK reply ID CLAIM --file answer.json`：

### 动作 A：`action == "floorplan"`（Auto Floorplan）
- 优先保留合理手摆；按源漏、栅、体及负载核实差分对、镜像支路、dummy 角色（`dummyDevices`）与标准单元行折返，核对同型共栅共井 MOS 行零空隙紧贴（异 Vt 注入管保留适当净空）。
- 若用户要求添加原件中不存在的 MOS/电阻 dummy，直接在**当前受控工作副本**原理图补齐、运行 `schCheck` 确认 `(0 0)` 并 `dbPurge` 保证 `0 .cdslck`，同步工作区后再回填对称坐标。
- 回复 JSON：`{"moves":[{"path":"...","x":...,"y":...}],"orientations":{"...":0},"reason":"..."}`。

### 动作 B：`action == "routing"`（Auto Routing）
- **务必基于本次实时 `snapshot.blocks` 的最新坐标**与 `dist/pcell-calibration.json` 中的真实端子层/内部极板阻挡层生成 Guard Ring（按类型区分 `GUARD_NW` / `GUARD_ISO` / `GUARD_PSUB`）、多层金属、Via 与 Port，写入 `dist/routing-plan.js`（或内联 `answer.routing`）。
- **必须运行 `node scripts/check_routing.js WORK` 并确认 `ok: true`**：自动检查最小线宽、异网短路/间距、过孔间距、跨层次短路、**器件内部金属极板短路（`device_plate_short`，如禁止异网 `M5`/`M6` 横穿 MIM 电容极板）**、**并查集断网（`openNet == 0`）**与**悬空端点（`floatingDrop == 0`）**。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 C：`action == "reverse_import"`（反向导入已有版图）
- 严格只读（`"r"`）打开目标已有 OA `layout`，用 `floorplan.py export-layout-script` + `floorplan.py reverse-import`（当 `actionOptions.includeRouting` 为 `false` 时加 `--no-routing`）写回 `dist/routing-plan.js`。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 D：`action == "generate_oa"`（生成 Virtuoso 版图）
- **严格 1:1 实测坐标 + 真实器件端口对接（严禁坐标缩放/硬编码平移贴规划线）**：将本次收到的实时 `snapshot` 存盘，**必须通过 `floorplan.py oa-blueprint --work WORK --master MASTER --snapshot snapshot.json --out oa_blueprint.json` 导出蓝图**，核验 `calibrationAudit.isStrictOneToOne == true`（`maxSizeMismatchUm <= 0.05`）。实例化 PCell 时严格按 1:1 `oaBbox`/`oaAlignedCenter` 摆放，并按蓝图中的 `oaTerminals` 完成真实器件级端口连接（MOS `POLY1`/`DIFF` + `CONT`/`M1`/`VIA`、电阻 `M1` `PLUS`/`MINUS`、MIM 电容 `M6` `PLUS` 与 `M5` `MINUS` 无短路直连、GuardRing 与电源实连）。
- **原件只读保护与真实 Calibre 签核硬门禁**：仅写入受控副本 `<orig>_<agent>`（确保 `0 .cdslck`）。**必须使用 `signoffConfig` 中的真实 rulefile 在服务器运行 Calibre DRC 与 LVS（严格遵守集群线程上限）并如实回报 DRC/LVS 结果**；可通过内置 `floorplan.py signoff-prep` 一键生成便携 SVRF 模板与 POSIX 批处理脚本（自动校验 `threads <= max_threads`），跑完后用 `floorplan.py signoff-parse` 自动解析 `.summary` / `.lvs.report` / `.erc.summary` / `.pex.report` 结构化结果；未跑 Calibre 绝不能宣称通过签核。
- **若 `actionOptions.independentReview == true`（独立 Agent 复核网页与实版）**：
  1. **Round-1 网页预审**：写 OA 前将网页高清图（`render_layout.py --routing`）、`engine.js` 量化报告与 `check_routing.js` 结果交给独立 Agent 审完并闭环全部 P0；
  2. **OA 实片生成与签核**：落片并执行 Calibre Main DRC、Antenna DRC、LVS、显式电源 ERC、xRC PEX，核验 `0 .cdslck` 与原件零改动；
  3. **Round-2 实版终审**：将实版渲染图、OA/GDS 对标结果与全部 Calibre 原始报告再次交给独立 Agent 复核，闭环全部 P0/P1 获 `APPROVE` 后回报完成。
- 回复 JSON：`{"moves":[],"oaResult":{"lib":"...","cell":"...","view":"layout","independentReview":true,"verdict":"APPROVE"},"reason":"..."}`。
